import sqlite3

import pytest

from src.event_roulette import (
    DEFAULT_NOTES,
    DEFAULT_REGULATIONS,
    FIRST_DEFAULTS,
    MAX_REGULATIONS,
    EventError,
    new_event,
)
from src.event_store import EventStore
from src.regulation_pokemon import DEFAULT_POKEMON_LISTS


def make_store():
    return EventStore(db_path=":memory:")


def names(store, guild_id=1):
    return [r.name for r in store.load_regulations(guild_id)]


def test_new_guild_starts_with_default_regulations_as_blind():
    store = make_store()
    regulations = store.load_regulations(1)
    assert [r.name for r in regulations] == DEFAULT_REGULATIONS
    assert not any(r.draft for r in regulations)


def test_guilds_are_independent():
    store = make_store()
    store.add_regulation(1, "新ルール")
    assert "新ルール" in names(store, 1)
    assert "新ルール" not in names(store, 2)


def test_add_validates_and_normalizes():
    store = make_store()
    store.add_regulation(1, "  空白\n  入り  ")
    assert names(store)[-1] == "空白 入り"
    with pytest.raises(EventError):
        store.add_regulation(1, "   ")
    with pytest.raises(EventError):
        store.add_regulation(1, "空白 入り")  # 重複
    with pytest.raises(EventError):
        store.add_regulation(1, "あ" * 41)


def test_add_refuses_over_limit():
    store = make_store()
    for i in range(MAX_REGULATIONS - len(DEFAULT_REGULATIONS)):
        store.add_regulation(1, f"追加{i}")
    with pytest.raises(EventError):
        store.add_regulation(1, "もう一つ")


def test_toggle_and_delete_check_name():
    store = make_store()
    mega = DEFAULT_REGULATIONS.index("メガ縛り")
    store.toggle_draft(1, mega, "メガ縛り")
    assert store.load_regulations(1)[mega].draft
    store.toggle_draft(1, mega, "メガ縛り")
    assert not store.load_regulations(1)[mega].draft
    # 一覧が変わって番号と名前が食い違ったら、別の項目を触らずに断ること
    with pytest.raises(EventError):
        store.delete_regulation(1, 0, "メガ縛り")
    store.delete_regulation(1, mega, "メガ縛り")
    assert "メガ縛り" not in names(store)


def test_deleting_everything_does_not_restore_defaults():
    store = make_store()
    for name in list(DEFAULT_REGULATIONS):
        store.delete_regulation(1, 0, name)
    assert names(store) == []


def test_reset_restores_defaults():
    store = make_store()
    store.add_regulation(1, "新ルール")
    store.toggle_draft(1, 0, DEFAULT_REGULATIONS[0])
    store.reset_regulations(1)
    regulations = store.load_regulations(1)
    assert [r.name for r in regulations] == DEFAULT_REGULATIONS
    assert not any(r.draft for r in regulations)


def test_event_round_trip():
    store = make_store()
    teams = [[(1, "アリス")], [(2, "ボブ")]]
    state = new_event(teams, {1, 2}, store.load_regulations(1))
    state.pick(state.current_picker().user_id, 4)
    store.save_event(1, 100, 555, state)
    assert store.load_event(100) == (555, state)
    # ボードを置き直したら message_id を上書きすること
    store.save_event(1, 100, 556, state)
    assert store.load_event(100)[0] == 556
    store.delete_event(100)
    assert store.load_event(100) is None


def test_pink_is_seeded_with_pokemon_list():
    store = make_store()
    by_name = {r.name: r for r in store.load_regulations(1)}
    assert by_name["ピンク縛り"].pokemon == DEFAULT_POKEMON_LISTS["ピンク縛り"]
    assert by_name["メガ縛り"].pokemon is None


def test_set_pokemon_and_clear():
    store = make_store()
    index = DEFAULT_REGULATIONS.index("ピンク縛り")
    store.set_pokemon(1, index, "ピンク縛り", ["Mew"])
    assert store.load_regulations(1)[index].pokemon == ["Mew"]
    store.set_pokemon(1, index, "ピンク縛り", [])
    assert store.load_regulations(1)[index].pokemon is None
    store.reset_regulations(1)
    assert store.load_regulations(1)[index].pokemon == DEFAULT_POKEMON_LISTS["ピンク縛り"]


def test_old_database_gets_pokemon_column(tmp_path):
    # ポケモン指定の列を足す前に作った DB でも、列を足して初期案の一覧を入れること
    path = str(tmp_path / "event.db")
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE regulation_guilds (guild_id INTEGER PRIMARY KEY)")
    connection.execute(
        "CREATE TABLE regulations (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "guild_id INTEGER NOT NULL, name TEXT NOT NULL, draft INTEGER NOT NULL DEFAULT 0)"
    )
    connection.execute("INSERT INTO regulation_guilds VALUES (1)")
    connection.execute("INSERT INTO regulations (guild_id, name) VALUES (1, 'ピンク縛り')")
    connection.execute("INSERT INTO regulations (guild_id, name) VALUES (1, 'メガ縛り')")
    connection.commit()
    connection.close()

    regulations = EventStore(db_path=path).load_regulations(1)
    assert regulations[0].pokemon == DEFAULT_POKEMON_LISTS["ピンク縛り"]
    assert regulations[1].pokemon is None
    # 2 回目の起動で二重に足そうとしないこと
    assert EventStore(db_path=path).load_regulations(1) == regulations


def make_first_version_db(path, names):
    # 初期案の記録表やポケモン指定の列を足す前の DB を作る
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE regulation_guilds (guild_id INTEGER PRIMARY KEY)")
    connection.execute(
        "CREATE TABLE regulations (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "guild_id INTEGER NOT NULL, name TEXT NOT NULL, draft INTEGER NOT NULL DEFAULT 0)"
    )
    connection.execute("INSERT INTO regulation_guilds VALUES (1)")
    connection.executemany(
        "INSERT INTO regulations (guild_id, name) VALUES (1, ?)", [(n,) for n in names]
    )
    connection.commit()
    connection.close()


def test_existing_guild_gets_only_new_defaults_once(tmp_path):
    path = str(tmp_path / "event.db")
    # 最初の版で「メガ縛り」を消していたサーバー
    make_first_version_db(path, [n for n in FIRST_DEFAULTS if n != "メガ縛り"])

    store = EventStore(db_path=path)
    loaded = names(store)
    # 後から足した初期案だけが末尾に入り、消した案は復活せず、外した案は消えること
    assert loaded == [
        n for n in FIRST_DEFAULTS if n not in ("メガ縛り", "移動速度アップ持ち物縛り")
    ] + [n for n in DEFAULT_REGULATIONS if n not in FIRST_DEFAULTS]

    # 新しい案を消しても、次の起動で復活しないこと
    store.delete_regulation(1, len(loaded) - 1, loaded[-1])
    assert names(EventStore(db_path=path)) == loaded[:-1]


def test_manually_added_default_is_not_duplicated(tmp_path):
    path = str(tmp_path / "event.db")
    make_first_version_db(path, FIRST_DEFAULTS + ["バランス統一"])
    loaded = names(EventStore(db_path=path))
    assert loaded.count("バランス統一") == 1


def test_set_banned_and_clear():
    store = make_store()
    name = "ブリンク持ちかつユナイト技以外必中禁止縛り(ADCも含む)"
    index = DEFAULT_REGULATIONS.index(name)
    assert store.load_regulations(1)[index].banned is None
    store.set_banned(1, index, name, ["Absol", "Urshifu"])
    assert store.load_regulations(1)[index].banned == ["Absol", "Urshifu"]
    store.set_banned(1, index, name, [])
    assert store.load_regulations(1)[index].banned is None


def test_defaults_have_notes_and_set_note():
    store = make_store()
    by_name = {r.name: r for r in store.load_regulations(1)}
    assert by_name["絶対アカン技縛り"].note == DEFAULT_NOTES["絶対アカン技縛り"]
    assert "こだわりスカーフ" in by_name["3速度縛り"].note
    assert "移動速度アップ持ち物縛り" not in by_name
    assert by_name["メガ縛り"].note == ""
    index = DEFAULT_REGULATIONS.index("メガ縛り")
    store.set_note(1, index, "メガ縛り", "  1 行目   です \n\n 2 行目 ")
    assert store.load_regulations(1)[index].note == "1 行目 です\n\n2 行目"
    store.set_note(1, index, "メガ縛り", "   ")
    assert store.load_regulations(1)[index].note == ""
    with pytest.raises(EventError):
        store.set_note(1, index, "メガ縛り", "あ" * 301)


def test_old_database_gets_default_notes(tmp_path):
    path = str(tmp_path / "event.db")
    make_first_version_db(path, FIRST_DEFAULTS)
    by_name = {r.name: r for r in EventStore(db_path=path).load_regulations(1)}
    assert by_name["絶対アカン技縛り"].note == DEFAULT_NOTES["絶対アカン技縛り"]
    assert by_name["サポ4編成"].note == ""


def test_retired_default_is_removed_once(tmp_path):
    path = str(tmp_path / "event.db")
    make_first_version_db(path, FIRST_DEFAULTS)
    store = EventStore(db_path=path)
    assert "移動速度アップ持ち物縛り" not in names(store)
    # 手で足し直したものは、次の起動でも消さないこと
    store.add_regulation(1, "移動速度アップ持ち物縛り")
    assert "移動速度アップ持ち物縛り" in names(EventStore(db_path=path))
