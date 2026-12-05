import asyncio
import random

import discord
from discord.ext import commands

from src.event_roulette import (
    MAP_NAME,
    MAX_REGULATIONS,
    TOTAL_MATCHES,
    EventError,
    new_event,
)
from src.event_store import EventStore
from src.pokemons import get_pokemon_data
from src.regulation_pokemon import BANNED_LABEL, load_regulations, pokemon_groups

SPIN_FRAMES = 4  # ルーレットの演出でメッセージを書き換える回数
SPIN_INTERVAL = 0.8  # 書き換えの間隔(秒)。Discord の編集レート制限(5 回 / 5 秒)に収める
NUMBERS_PER_ROW = 5
EMBED_FIELD_LIMIT = 1024  # Discord の埋め込みフィールド 1 つあたりの文字数上限


# ---- ボードの表示 ----

def describe_rules():
    return (
        f"・各チームから代表者を 1 名(bot が抽選)\n"
        f"・勝敗に関わらず全 {TOTAL_MATCHES} 戦\n"
        f"・マップは基本「{MAP_NAME}」\n"
        f"・基本はブラインド(ドラフト指定のルールのみドラフトピック)"
    )


def describe_status(state):
    if state.phase == "pick":
        picker = state.current_picker()
        return (
            f"🔢 番号選び({len(state.picked)}/{state.pick_target})\n"
            f"チーム{picker.team_index + 1}代表 **{picker.name}** さんの番です。"
            "中身は伏せてあります。下の番号を押してください。"
        )
    if state.phase == "spin":
        return (
            f"🎰 第{len(state.results) + 1}戦のルーレットを回してください"
            "(誰が押しても OK)。"
        )
    return f"🏁 全 {TOTAL_MATCHES} 戦の抽選が終わりました。お疲れさまでした!"


def describe_results(state):
    lines = []
    for match in range(TOTAL_MATCHES):
        if match < len(state.results):
            regulation = state.regulation(state.results[match])
            lines.append(
                f"第{match + 1}戦: **{regulation.name}**({regulation.pick_style})"
            )
        else:
            lines.append(f"第{match + 1}戦: -")
    return "\n".join(lines)


def describe_roulette(state):
    lines = []
    for order, number in enumerate(state.picked, start=1):
        regulation = state.regulation(number)
        mark = "【ドラフト】" if regulation.draft else ""
        lines.append(f"{order}. {number}番 {regulation.name}{mark}")
    return "\n".join(lines) or "まだありません"


# 使えるポケモンの一覧を 1 フィールドに収める。溢れたら末尾を省いて件数を添える
def join_within_limit(names):
    text = "、".join(names)
    if len(text) <= EMBED_FIELD_LIMIT:
        return text or "該当なし"
    shown = []
    for index, name in enumerate(names):
        rest = f"…ほか {len(names) - index} 体"
        if len("、".join(shown + [name])) + len(rest) > EMBED_FIELD_LIMIT:
            return "、".join(shown) + rest
        shown.append(name)
    return "、".join(shown)


def make_board_embed(state, highlight=None, groups=()):
    embed = discord.Embed(
        title="🎲 レギュレーションルーレット",
        description=describe_rules(),
        color=discord.Color.gold(),
    )
    embed.add_field(
        name="代表者",
        value="\n".join(
            f"チーム{r.team_index + 1}: {r.name}" for r in state.representatives
        ),
        inline=False,
    )
    if highlight is not None:
        regulation = state.regulation(highlight)
        embed.add_field(
            name=f"🎯 第{len(state.results)}戦のレギュレーション",
            value=f"# {regulation.name}\n{regulation.pick_style}・マップ {MAP_NAME}",
            inline=False,
        )
        # 名前で分かるルールには説明を書かないので、説明があるときだけ出す
        if regulation.note:
            embed.add_field(
                name="🧭 ナビ", value=regulation.note[:EMBED_FIELD_LIMIT], inline=False
            )
        for label, names in groups:
            embed.add_field(
                name=f"{group_icon(label)} {label}({len(names)} 体)",
                value=join_within_limit(names),
                inline=False,
            )
    embed.add_field(name="進行", value=describe_status(state), inline=False)
    embed.add_field(
        name=f"ルーレットの中身({len(state.picked)}/{state.pick_target})",
        value=describe_roulette(state),
        inline=False,
    )
    embed.add_field(name="試合結果", value=describe_results(state), inline=False)
    return embed


def make_spinning_embed(state, name):
    return discord.Embed(
        title=f"🎰 第{len(state.results)}戦 ルーレット中…",
        description=f"# {name}",
        color=discord.Color.orange(),
    )


# ---- ボードの View ----
# custom_id を固定し、再起動後も同じボタンを受け付けられるようにする。
# 押されたボタンがどのイベントのものかは、チャンネルに保存した状態から引く

class NumberButton(discord.ui.Button):
    def __init__(self, number, label, style, disabled):
        super().__init__(
            label=label,
            style=style,
            disabled=disabled,
            custom_id=f"event:num:{number}",
            row=(number - 1) // NUMBERS_PER_ROW,
        )
        self.number = number

    async def callback(self, interaction):
        await self.view.cog.handle_pick(interaction, self.number)


class SpinButton(discord.ui.Button):
    def __init__(self, label, disabled):
        super().__init__(
            label=label,
            style=discord.ButtonStyle.success,
            disabled=disabled,
            custom_id="event:spin",
            row=4,
        )

    async def callback(self, interaction):
        await self.view.cog.handle_spin(interaction)


class BoardView(discord.ui.View):
    def __init__(self, cog, state=None):
        super().__init__(timeout=None)
        self.cog = cog
        if state is None:
            # 再起動後のボタン受け付け用。押せる可能性のある custom_id を全部並べる
            for number in range(1, MAX_REGULATIONS + 1):
                self.add_item(
                    NumberButton(number, str(number), discord.ButtonStyle.secondary, False)
                )
            self.add_item(SpinButton("ルーレットを回す", False))
            return
        picking = state.phase == "pick"
        for number in range(1, len(state.regulations) + 1):
            regulation = state.regulation(number)
            if number in state.picked:
                # 選ばれた番号は中身を明かす
                label = f"{number} {regulation.name}"
                style = discord.ButtonStyle.success
            elif picking:
                label = str(number)
                style = discord.ButtonStyle.primary
            else:
                # 番号選びが終わったら、外れた番号の中身も明かす
                label = f"{number} {regulation.name}(外れ)"
                style = discord.ButtonStyle.secondary
            self.add_item(NumberButton(number, label, style, disabled=not picking))
        if state.phase == "done":
            self.add_item(SpinButton("全試合の抽選が終わりました", True))
        else:
            self.add_item(
                SpinButton(f"第{len(state.results) + 1}戦のルーレットを回す", picking)
            )


# ---- イベントメニュー(パネルの「イベント」から開く、本人にだけ見える画面) ----

class EventMenuView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=120)
        self.cog = cog

    @discord.ui.button(label="イベント開始(代表者抽選)", style=discord.ButtonStyle.success)
    async def start(self, interaction, button):
        await self.cog.start_event(interaction)

    @discord.ui.button(label="レギュレーション一覧", style=discord.ButtonStyle.primary)
    async def rules(self, interaction, button):
        await self.cog.show_rules(interaction)

    @discord.ui.button(label="イベント終了", style=discord.ButtonStyle.danger)
    async def end(self, interaction, button):
        await self.cog.end_event(interaction)


def group_icon(label):
    return "🚫" if label.startswith(BANNED_LABEL) else "🧩"


# 1 つのレギュレーションの中身。ナビ・使えるポケモン・禁止ポケモンを並べる
def describe_regulation(regulation, pokemons):
    lines = []
    if regulation.note:
        lines.append(f"🧭 {regulation.note}")
    for label, names in pokemon_groups(regulation, pokemons):
        lines.append(f"{group_icon(label)} **{label}**({len(names)} 体): {'、'.join(names)}")
    text = "\n".join(lines) or "名前のとおり"
    if len(text) > EMBED_FIELD_LIMIT:
        text = text[: EMBED_FIELD_LIMIT - 1] + "…"
    return text


def make_rules_embed(regulations, pokemons):
    embed = discord.Embed(
        title=f"📜 レギュレーション一覧({len(regulations)} 個)",
        description=describe_rules(),
        color=discord.Color.blurple(),
    )
    for i, regulation in enumerate(regulations, start=1):
        draft = "【ドラフト】" if regulation.draft else ""
        embed.add_field(
            name=f"{i}. {regulation.name}{draft}",
            value=describe_regulation(regulation, pokemons),
            inline=False,
        )
    embed.set_footer(
        text="ここでの番号は表示用です。イベントでは番号と中身の対応を毎回シャッフルします。"
    )
    return embed


class EventCog(commands.Cog):
    def __init__(self, bot, store=None, rng=None):
        self.bot = bot
        self.store = store or EventStore()
        self.rng = rng or random.SystemRandom()
        # ボタンの連打で同じ番号・同じ試合を二重に処理しないよう、チャンネル単位で直列化する
        self.locks = {}

    def lock(self, channel_id):
        return self.locks.setdefault(channel_id, asyncio.Lock())

    # ---- メニュー ----

    async def open_menu(self, interaction):
        await interaction.response.send_message(
            "イベント用のメニューです。", view=EventMenuView(self), ephemeral=True
        )

    async def start_event(self, interaction):
        voice = interaction.user.voice
        if voice is None or voice.channel is None:
            await interaction.response.send_message(
                "ボイスチャンネルに入ってから押してください。", ephemeral=True
            )
            return
        teams = self.bot.split_team.last_teams(interaction.guild_id, voice.channel.id)
        if teams is None:
            await interaction.response.send_message(
                "このボイスチャンネルではまだチーム分けをしていません。"
                "先にパネルの「チーム数で分ける」でチームを作ってください。",
                ephemeral=True,
            )
            return
        present = {m.id for m in voice.channel.members if not m.bot}
        regulations = load_regulations()
        try:
            state = new_event(teams, present, regulations, self.rng)
        except EventError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        await interaction.response.defer()
        await interaction.delete_original_response()
        channel = interaction.channel
        async with self.lock(channel.id):
            # やり直しで開始し直したときは、前のボードを片付けてから置く
            await self.delete_board(channel)
            mentions = " ".join(f"<@{r.user_id}>" for r in state.representatives)
            message = await channel.send(
                content=f"代表者が決まりました: {mentions}",
                embed=make_board_embed(state),
                view=BoardView(self, state),
                # 代表者にだけ通知を届ける
                allowed_mentions=discord.AllowedMentions(users=True),
            )
            self.store.save_event(channel.guild.id, channel.id, message.id, state)

    async def end_event(self, interaction):
        channel = interaction.channel
        if self.store.load_event(channel.id) is None:
            await interaction.response.edit_message(
                content="このチャンネルで進行中のイベントはありません。", view=None
            )
            return
        async with self.lock(channel.id):
            await self.delete_board(channel)
            self.store.delete_event(channel.id)
        await interaction.response.edit_message(
            content="イベントを終了し、ボードを片付けました。", view=None
        )

    async def delete_board(self, channel):
        loaded = self.store.load_event(channel.id)
        if loaded is None or loaded[0] is None:
            return
        try:
            message = await channel.fetch_message(loaded[0])
            await message.delete()
        except discord.HTTPException:
            pass

    # ---- ボードの操作 ----

    # 押されたボードが今のイベントのものか確かめて状態を返す。違えば本人に知らせて None
    async def load_for_board(self, interaction):
        loaded = self.store.load_event(interaction.channel_id)
        if loaded is None or loaded[0] != interaction.message.id:
            await interaction.response.send_message(
                "このボードは終了したイベントのものです。", ephemeral=True
            )
            return None
        return loaded[1]

    async def handle_pick(self, interaction, number):
        async with self.lock(interaction.channel_id):
            state = await self.load_for_board(interaction)
            if state is None:
                return
            try:
                state.pick(interaction.user.id, number)
            except EventError as e:
                await interaction.response.send_message(str(e), ephemeral=True)
                return
            self.store.save_event(
                interaction.guild_id, interaction.channel_id, interaction.message.id, state
            )
            await interaction.response.edit_message(
                content=None, embed=make_board_embed(state), view=BoardView(self, state)
            )

    async def handle_spin(self, interaction):
        channel = interaction.channel
        async with self.lock(channel.id):
            state = await self.load_for_board(interaction)
            if state is None:
                return
            try:
                number = state.spin(self.rng)
            except EventError as e:
                await interaction.response.send_message(str(e), ephemeral=True)
                return
            await interaction.response.defer()
            # 使えるポケモンの一覧は初回だけ取得に時間がかかるので、演出と並行して読む
            pokemon_task = asyncio.create_task(get_pokemon_data())
            # ボードを最下部へ置き直し、その上でルーレットを回して見せる
            try:
                await interaction.message.delete()
            except discord.HTTPException:
                pass
            names = [state.regulation(n).name for n in state.picked]
            message = await channel.send(
                embed=make_spinning_embed(state, self.rng.choice(names)), silent=True
            )
            # 演出の前に結果と新しいボードの位置を保存する。途中で落ちても抽選結果は変わらない
            self.store.save_event(interaction.guild_id, channel.id, message.id, state)
        # 演出中のメッセージにはボタンが無く誰も押せないので、ロックは手放してよい。
        # 握ったままだと、待たされた操作が Discord の 3 秒制限に引っかかる
        for _ in range(SPIN_FRAMES - 1):
            await asyncio.sleep(SPIN_INTERVAL)
            await message.edit(embed=make_spinning_embed(state, self.rng.choice(names)))
        await asyncio.sleep(SPIN_INTERVAL)
        groups = pokemon_groups(state.regulation(number), await pokemon_task)
        await message.edit(
            embed=make_board_embed(state, highlight=number, groups=groups),
            view=BoardView(self, state),
        )

    # ---- レギュレーション一覧(見るだけ) ----

    async def show_rules(self, interaction):
        # 初回はポケモン一覧の取得に時間がかかり得るので、3 秒制限の前に応答を保留する
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = make_rules_embed(load_regulations(), await get_pokemon_data())
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    cog = EventCog(bot)
    await bot.add_cog(cog)
    bot.add_view(BoardView(cog))  # 再起動後も既存ボードのボタンを有効化
