import pytest

from src.event_roulette import DEFAULT_REGULATIONS, MAX_REGULATIONS, EventError, new_event
from src.event_store import EventStore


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
    store.toggle_draft(1, 5, "メガ縛り")
    assert store.load_regulations(1)[5].draft
    store.toggle_draft(1, 5, "メガ縛り")
    assert not store.load_regulations(1)[5].draft
    # 一覧が変わって番号と名前が食い違ったら、別の項目を触らずに断ること
    with pytest.raises(EventError):
        store.delete_regulation(1, 0, "メガ縛り")
    store.delete_regulation(1, 5, "メガ縛り")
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
