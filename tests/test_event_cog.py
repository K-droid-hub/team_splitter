import asyncio
from unittest.mock import AsyncMock, Mock

import src.modules.event as event_module
from src.event_roulette import DEFAULT_REGULATIONS, TOTAL_MATCHES, Regulation, new_event
from src.pokemons import FALLBACK_POKEMON_DATA, PokemonInfo
from src.event_store import EventStore
from src.modules.event import BoardView, EventCog

TEAMS = [[(1, "アリス"), (2, "ボブ")], [(3, "キャロル"), (4, "デイブ")]]


def make_cog():
    bot = Mock()
    return EventCog(bot, store=EventStore(db_path=":memory:"))


async def fallback_pokemon_data():
    return [PokemonInfo(*row) for row in FALLBACK_POKEMON_DATA]


def make_interaction(user_id, channel_id=100, guild_id=1, message_id=555):
    interaction = Mock()
    interaction.user.id = user_id
    interaction.channel_id = channel_id
    interaction.guild_id = guild_id
    interaction.channel.id = channel_id
    interaction.channel.guild.id = guild_id
    interaction.message.id = message_id
    interaction.message.delete = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.delete_original_response = AsyncMock()
    return interaction


def start(cog, message_id=555):
    state = new_event(TEAMS, {1, 2, 3, 4}, cog.store.load_regulations(1))
    cog.store.save_event(1, 100, message_id, state)
    return state


def rows_fit(view):
    per_row = {}
    for item in view.children:
        per_row[item.row] = per_row.get(item.row, 0) + 1
    return max(per_row) <= 4 and all(count <= 5 for count in per_row.values())


def test_routing_view_covers_all_custom_ids():
    async def scenario():
        view = BoardView(make_cog())
        ids = [item.custom_id for item in view.children]
        assert len(ids) == len(set(ids))
        assert "event:spin" in ids and "event:num:20" in ids
        assert rows_fit(view)

    asyncio.run(scenario())


def test_board_view_hides_unpicked_numbers():
    async def scenario():
        cog = make_cog()
        state = start(cog)
        state.pick(state.current_picker().user_id, 2)
        view = BoardView(cog, state)
        labels = {item.custom_id: item.label for item in view.children}
        # 選ばれた番号だけ中身を明かし、他は番号だけ
        assert labels["event:num:2"] == f"2 {state.regulation(2).name}"
        assert labels["event:num:1"] == "1"
        # 番号選びの間はルーレットを回せない
        spin = next(i for i in view.children if i.custom_id == "event:spin")
        assert spin.disabled
        assert rows_fit(view)

    asyncio.run(scenario())


def test_start_requires_team_split():
    async def scenario():
        cog = make_cog()
        cog.bot.split_team.last_teams = Mock(return_value=None)
        interaction = make_interaction(1)
        await cog.start_event(interaction)
        message = interaction.response.send_message.call_args
        assert "チーム数で分ける" in message.args[0]
        assert message.kwargs["ephemeral"] is True

    asyncio.run(scenario())


def test_start_posts_board_and_saves_state():
    async def scenario():
        cog = make_cog()
        cog.bot.split_team.last_teams = Mock(return_value=TEAMS)
        interaction = make_interaction(1)
        interaction.user.voice.channel.members = [
            Mock(id=i, bot=False) for i in (1, 2, 3, 4)
        ]
        interaction.channel.send = AsyncMock(return_value=Mock(id=777))
        await cog.start_event(interaction)
        message_id, state = cog.store.load_event(100)
        assert message_id == 777
        assert len(state.representatives) == 2
        assert isinstance(interaction.channel.send.call_args.kwargs["view"], BoardView)

    asyncio.run(scenario())


def test_pick_rejects_other_users_and_accepts_picker():
    async def scenario():
        cog = make_cog()
        state = start(cog)
        picker = state.current_picker()
        other = state.representatives[1]

        wrong = make_interaction(other.user_id)
        await cog.handle_pick(wrong, 1)
        assert wrong.response.send_message.call_args.kwargs["ephemeral"] is True

        right = make_interaction(picker.user_id)
        await cog.handle_pick(right, 1)
        right.response.edit_message.assert_awaited_once()
        assert cog.store.load_event(100)[1].picked == [1]

    asyncio.run(scenario())


def test_stale_board_is_rejected():
    async def scenario():
        cog = make_cog()
        state = start(cog, message_id=555)
        interaction = make_interaction(state.current_picker().user_id, message_id=111)
        await cog.handle_pick(interaction, 1)
        assert "終了したイベント" in interaction.response.send_message.call_args.args[0]
        assert cog.store.load_event(100)[1].picked == []

    asyncio.run(scenario())


def test_spin_reposts_board_and_records_result(monkeypatch):
    async def scenario():
        monkeypatch.setattr(event_module, "SPIN_INTERVAL", 0)
        monkeypatch.setattr(event_module, "get_pokemon_data", fallback_pokemon_data)
        cog = make_cog()
        state = start(cog)
        while state.phase == "pick":
            state.pick(state.current_picker().user_id, len(state.picked) + 1)
        cog.store.save_event(1, 100, 555, state)

        interaction = make_interaction(1)
        spinning = Mock(id=888)
        spinning.edit = AsyncMock()
        interaction.channel.send = AsyncMock(return_value=spinning)
        await cog.handle_spin(interaction)

        # 古いボードを消し、新しいボードの位置で保存すること
        interaction.message.delete.assert_awaited_once()
        message_id, saved = cog.store.load_event(100)
        assert message_id == 888
        assert len(saved.results) == 1 and saved.results[0] in saved.picked
        # 最後の書き換えでボタンを戻すこと
        assert isinstance(spinning.edit.call_args.kwargs["view"], BoardView)

    asyncio.run(scenario())


def test_spin_after_all_matches_is_refused():
    async def scenario():
        cog = make_cog()
        state = start(cog)
        while state.phase == "pick":
            state.pick(state.current_picker().user_id, len(state.picked) + 1)
        for _ in range(TOTAL_MATCHES):
            state.spin()
        cog.store.save_event(1, 100, 555, state)
        interaction = make_interaction(1)
        await cog.handle_spin(interaction)
        assert interaction.response.send_message.call_args.kwargs["ephemeral"] is True

    asyncio.run(scenario())


def test_spin_result_shows_usable_pokemon(monkeypatch):
    async def scenario():
        monkeypatch.setattr(event_module, "SPIN_INTERVAL", 0)
        monkeypatch.setattr(event_module, "get_pokemon_data", fallback_pokemon_data)
        cog = make_cog()
        state = new_event(TEAMS, {1, 2, 3, 4}, [Regulation("2タンク3メイジ")])
        state.pick(state.current_picker().user_id, 1)
        cog.store.save_event(1, 100, 555, state)

        interaction = make_interaction(1)
        spinning = Mock(id=888)
        spinning.edit = AsyncMock()
        interaction.channel.send = AsyncMock(return_value=spinning)
        await cog.handle_spin(interaction)

        embed = spinning.edit.call_args.kwargs["embed"]
        fields = {f.name: f.value for f in embed.fields}
        tank = next(v for k, v in fields.items() if "ディフェンス型" in k)
        mage = next(v for k, v in fields.items() if "特殊のアタック型" in k)
        assert "カビゴン" in tank and "ピカチュウ" in mage

    asyncio.run(scenario())


def test_join_within_limit_truncates_with_count():
    names = [f"ポケモン{i:03d}" for i in range(200)]
    text = event_module.join_within_limit(names)
    assert len(text) <= event_module.EMBED_FIELD_LIMIT
    assert text.endswith("体")
    assert event_module.join_within_limit([]) == "該当なし"


def test_set_regulation_pokemon_saves_and_refreshes(monkeypatch):
    async def scenario():
        monkeypatch.setattr(event_module, "get_pokemon_data", fallback_pokemon_data)
        cog = make_cog()
        interaction = make_interaction(1)
        interaction.edit_original_response = AsyncMock()
        interaction.followup.send = AsyncMock()
        index = DEFAULT_REGULATIONS.index("ピンク縛り")
        await cog.set_regulation_pokemon(interaction, index, "ピンク縛り", "ハピナス、ミュウ")
        assert cog.store.load_regulations(1)[index].pokemon == ["Blissey", "Mew"]
        interaction.edit_original_response.assert_awaited_once()

        bad = make_interaction(1)
        bad.followup.send = AsyncMock()
        await cog.set_regulation_pokemon(bad, index, "ピンク縛り", "ナゾノクサ")
        assert bad.followup.send.call_args.kwargs["ephemeral"] is True
        assert cog.store.load_regulations(1)[index].pokemon == ["Blissey", "Mew"]

    asyncio.run(scenario())


def test_set_banned_pokemon_saves_separately(monkeypatch):
    async def scenario():
        monkeypatch.setattr(event_module, "get_pokemon_data", fallback_pokemon_data)
        cog = make_cog()
        interaction = make_interaction(1)
        interaction.edit_original_response = AsyncMock()
        name = "ブリンク持ちかつユナイト技以外必中禁止縛り(ADCも含む)"
        index = [r.name for r in cog.store.load_regulations(1)].index(name)
        await cog.set_regulation_pokemon(interaction, index, name, "アブソル、ウーラオス", banned=True)
        regulation = cog.store.load_regulations(1)[index]
        assert regulation.banned == ["Absol", "Urshifu"]
        assert regulation.pokemon is None
        assert "禁止ポケモン" in interaction.edit_original_response.call_args.kwargs["content"]

    asyncio.run(scenario())


def test_board_marks_banned_group():
    async def scenario():
        state = new_event(TEAMS, {1, 2, 3, 4}, [Regulation("x", banned=["Absol"])])
        state.pick(state.current_picker().user_id, 1)
        state.spin()
        embed = event_module.make_board_embed(
            state, highlight=1, groups=[("禁止ポケモン", ["アブソル"])]
        )
        assert any(f.name.startswith("🚫 禁止ポケモン") for f in embed.fields)

    asyncio.run(scenario())


def test_editor_fits_discord_rows():
    async def scenario():
        cog = make_cog()
        embed, view = cog.regulation_message(1)
        assert rows_fit(view)
        assert len(embed.description) <= 4096

    asyncio.run(scenario())


def test_board_shows_navi_only_with_note():
    async def scenario():
        state = new_event(TEAMS, {1, 2, 3, 4}, [Regulation("3速度縛り")])
        state.pick(state.current_picker().user_id, 1)
        state.spin()
        fields = {f.name: f.value for f in event_module.make_board_embed(state, highlight=1).fields}
        # 説明が無いルールにはナビを出さない
        assert "🧭 ナビ" not in fields

        noted = new_event(TEAMS, {1, 2, 3, 4}, [Regulation("サポ4編成", note="4 人サポ")])
        noted.pick(noted.current_picker().user_id, 1)
        noted.spin()
        embed = event_module.make_board_embed(
            noted, highlight=1, groups=[("サポート型(4体)", ["ハピナス"])]
        )
        navi = next(f.value for f in embed.fields if f.name == "🧭 ナビ")
        assert navi == "4 人サポ"

    asyncio.run(scenario())


def test_set_regulation_note_saves_and_refreshes():
    async def scenario():
        cog = make_cog()
        interaction = make_interaction(1)
        index = DEFAULT_REGULATIONS.index("3速度縛り")
        await cog.set_regulation_note(interaction, index, "3速度縛り", "速度を 3 段階に")
        assert cog.store.load_regulations(1)[index].note == "速度を 3 段階に"
        interaction.response.edit_message.assert_awaited_once()

    asyncio.run(scenario())
