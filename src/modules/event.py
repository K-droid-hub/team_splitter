import asyncio
import random

import discord
from discord.ext import commands

from src.event_roulette import (
    MAP_NAME,
    MAX_NOTE_LENGTH,
    MAX_REGULATION_NAME,
    MAX_REGULATIONS,
    TOTAL_MATCHES,
    EventError,
    new_event,
)
from src.event_store import EventStore
from src.pokemons import get_pokemon_data
from src.regulation_pokemon import (
    BANNED_LABEL,
    describe_pokemon_rule,
    format_pokemon_names,
    parse_pokemon_names,
    pokemon_groups,
)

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


def describe_navi(regulation, groups):
    lines = []
    if regulation.note:
        lines.append(regulation.note)
    else:
        lines.append("説明はまだありません(レギュレーション編集の「説明」で書けます)。")
    if not groups:
        lines.append("ポケモンの制限はありません。")
    return "\n".join(lines)[:EMBED_FIELD_LIMIT]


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
        # ポケモンの一覧が無いルールでも、何をすればいいか分かるよう必ず出す
        embed.add_field(name="🧭 ナビ", value=describe_navi(regulation, groups), inline=False)
        for label, names in groups:
            icon = "🚫" if label.startswith(BANNED_LABEL) else "🧩"
            embed.add_field(
                name=f"{icon} {label}({len(names)} 体)",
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

    @discord.ui.button(label="レギュレーション編集", style=discord.ButtonStyle.primary)
    async def edit(self, interaction, button):
        await self.cog.open_regulation_editor(interaction)

    @discord.ui.button(label="イベント終了", style=discord.ButtonStyle.danger)
    async def end(self, interaction, button):
        await self.cog.end_event(interaction)


def make_regulation_embed(regulations):
    lines = []
    for i, r in enumerate(regulations, start=1):
        line = f"{i}. {r.name}{'【ドラフト】' if r.draft else ''}"
        rule = describe_pokemon_rule(r)
        if rule:
            line += f"({rule})"
        if not r.note:
            line += " ※説明なし"
        lines.append(line)
    embed = discord.Embed(
        title="📝 レギュレーション一覧",
        description="\n".join(lines) or "1 つもありません。「追加」から登録してください。",
        color=discord.Color.blurple(),
    )
    embed.set_footer(
        text=(
            f"{len(regulations)}/{MAX_REGULATIONS} 個。"
            "ここでの番号は表示用で、イベントでは毎回シャッフルされます。"
            "進行中のイベントには、開始時点の一覧が使われます。"
        )
    )
    return embed


class RegulationSelect(discord.ui.Select):
    def __init__(self, regulations, selected):
        options = [
            discord.SelectOption(
                label=f"{i + 1}. {r.name}"[:100],
                value=str(i),
                description="ドラフトピック" if r.draft else "ブラインド",
                default=i == selected,
            )
            for i, r in enumerate(regulations)
        ]
        super().__init__(placeholder="編集する項目を選択", options=options, row=0)

    async def callback(self, interaction):
        self.view.selected = int(self.values[0])
        await interaction.response.defer()


class RegulationAddModal(discord.ui.Modal, title="レギュレーションを追加"):
    def __init__(self, cog):
        super().__init__()
        self.cog = cog
        self.name_input = discord.ui.TextInput(label="名前", max_length=MAX_REGULATION_NAME)
        self.add_item(self.name_input)

    async def on_submit(self, interaction):
        await self.cog.add_regulation(interaction, self.name_input.value)


class PokemonListModal(discord.ui.Modal, title="使えるポケモンを指定"):
    # banned が真なら、使えないポケモン(禁止)の一覧を編集する
    def __init__(self, cog, index, name, current, banned=False):
        super().__init__(title="禁止ポケモンを指定" if banned else "使えるポケモンを指定")
        self.cog = cog
        self.index = index
        self.regulation_name = name
        self.banned = banned
        self.names_input = discord.ui.TextInput(
            label="ポケモン名(「、」区切り。空にすると指定なし)",
            style=discord.TextStyle.paragraph,
            default=current,
            required=False,
            max_length=2000,
        )
        self.add_item(self.names_input)

    async def on_submit(self, interaction):
        await self.cog.set_regulation_pokemon(
            interaction, self.index, self.regulation_name, self.names_input.value, self.banned
        )


class NoteModal(discord.ui.Modal, title="ルールの説明(ナビ)"):
    def __init__(self, cog, index, name, current):
        super().__init__()
        self.cog = cog
        self.index = index
        self.regulation_name = name
        self.note_input = discord.ui.TextInput(
            label="結果に出す説明(空にすると説明なし)",
            style=discord.TextStyle.paragraph,
            default=current,
            required=False,
            max_length=MAX_NOTE_LENGTH,
        )
        self.add_item(self.note_input)

    async def on_submit(self, interaction):
        await self.cog.set_regulation_note(
            interaction, self.index, self.regulation_name, self.note_input.value
        )


class RegulationEditView(discord.ui.View):
    def __init__(self, cog, regulations):
        super().__init__(timeout=300)
        self.cog = cog
        self.regulations = regulations
        self.selected = None
        if regulations:
            self.add_item(RegulationSelect(regulations, None))

    def selected_regulation(self):
        if self.selected is None:
            return None
        return self.selected, self.regulations[self.selected].name

    @discord.ui.button(label="追加", style=discord.ButtonStyle.success, row=1)
    async def add(self, interaction, button):
        await interaction.response.send_modal(RegulationAddModal(self.cog))

    @discord.ui.button(label="ドラフト切替", style=discord.ButtonStyle.primary, row=1)
    async def toggle_draft(self, interaction, button):
        await self.cog.edit_regulation(interaction, self, "toggle")

    @discord.ui.button(label="削除", style=discord.ButtonStyle.danger, row=1)
    async def delete(self, interaction, button):
        await self.cog.edit_regulation(interaction, self, "delete")

    @discord.ui.button(label="ポケモン指定", style=discord.ButtonStyle.primary, row=1)
    async def pokemon(self, interaction, button):
        await self.cog.open_pokemon_editor(interaction, self)

    @discord.ui.button(label="説明", style=discord.ButtonStyle.primary, row=2)
    async def note(self, interaction, button):
        await self.cog.open_note_editor(interaction, self)

    @discord.ui.button(label="禁止ポケモン指定", style=discord.ButtonStyle.danger, row=2)
    async def banned(self, interaction, button):
        await self.cog.open_pokemon_editor(interaction, self, banned=True)

    @discord.ui.button(label="初期の案に戻す", style=discord.ButtonStyle.secondary, row=2)
    async def reset(self, interaction, button):
        await self.cog.edit_regulation(interaction, self, "reset")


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
        regulations = self.store.load_regulations(interaction.guild_id)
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

    # ---- レギュレーション編集 ----

    def regulation_message(self, guild_id):
        regulations = self.store.load_regulations(guild_id)
        return make_regulation_embed(regulations), RegulationEditView(self, regulations)

    async def open_regulation_editor(self, interaction):
        embed, view = self.regulation_message(interaction.guild_id)
        await interaction.response.edit_message(content=None, embed=embed, view=view)

    async def add_regulation(self, interaction, name):
        try:
            self.store.add_regulation(interaction.guild_id, name)
        except EventError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        embed, view = self.regulation_message(interaction.guild_id)
        # モーダルは編集画面のボタンから開くので、元の編集画面をそのまま差し替えられる
        await interaction.response.edit_message(
            content=f"「{' '.join(name.split())}」を追加しました。", embed=embed, view=view
        )

    async def open_pokemon_editor(self, interaction, view, banned=False):
        target = view.selected_regulation()
        if target is None:
            await interaction.response.send_message(
                "先に上のメニューで項目を選んでください。", ephemeral=True
            )
            return
        index, name = target
        regulation = view.regulations[index]
        current = format_pokemon_names((regulation.banned if banned else regulation.pokemon) or [])
        await interaction.response.send_modal(
            PokemonListModal(self, index, name, current, banned)
        )

    async def open_note_editor(self, interaction, view):
        target = view.selected_regulation()
        if target is None:
            await interaction.response.send_message(
                "先に上のメニューで項目を選んでください。", ephemeral=True
            )
            return
        index, name = target
        current = view.regulations[index].note
        await interaction.response.send_modal(NoteModal(self, index, name, current))

    async def set_regulation_note(self, interaction, index, name, text):
        guild_id = interaction.guild_id
        try:
            self.store.set_note(guild_id, index, name, text)
        except EventError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        content = (
            f"「{name}」の説明を書き換えました。" if text.strip() else f"「{name}」の説明を外しました。"
        )
        embed, new_view = self.regulation_message(guild_id)
        await interaction.response.edit_message(content=content, embed=embed, view=new_view)

    async def set_regulation_pokemon(self, interaction, index, name, text, banned=False):
        guild_id = interaction.guild_id
        # 初回はポケモン一覧の取得に時間がかかり得るので、3 秒制限の前に応答を保留する
        await interaction.response.defer()
        try:
            # 新しく参戦したポケモンも英語名なら受け付けられるよう、取得済みの一覧も渡す
            known = [p.name for p in await get_pokemon_data()]
            pokemon = parse_pokemon_names(text, known)
            if banned:
                self.store.set_banned(guild_id, index, name, pokemon)
            else:
                self.store.set_pokemon(guild_id, index, name, pokemon)
        except EventError as e:
            await interaction.followup.send(str(e), ephemeral=True)
            return
        kind = "禁止ポケモン" if banned else "使えるポケモン"
        if pokemon:
            content = f"「{name}」の{kind}を {len(pokemon)} 体にしました。"
        else:
            content = f"「{name}」の{kind}の指定を外しました。"
        embed, new_view = self.regulation_message(guild_id)
        await interaction.edit_original_response(content=content, embed=embed, view=new_view)

    async def edit_regulation(self, interaction, view, action):
        guild_id = interaction.guild_id
        try:
            if action == "reset":
                self.store.reset_regulations(guild_id)
                content = "初期の案に戻しました。"
            else:
                target = view.selected_regulation()
                if target is None:
                    raise EventError("先に上のメニューで項目を選んでください。")
                index, name = target
                if action == "toggle":
                    self.store.toggle_draft(guild_id, index, name)
                    content = f"「{name}」のドラフト指定を切り替えました。"
                else:
                    self.store.delete_regulation(guild_id, index, name)
                    content = f"「{name}」を削除しました。"
        except EventError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        embed, new_view = self.regulation_message(guild_id)
        await interaction.response.edit_message(content=content, embed=embed, view=new_view)


async def setup(bot: commands.Bot):
    cog = EventCog(bot)
    await bot.add_cog(cog)
    bot.add_view(BoardView(cog))  # 再起動後も既存ボードのボタンを有効化
