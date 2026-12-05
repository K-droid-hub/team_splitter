from src.event_roulette import new_event
from src.event_store import EventStore
from src.regulation_pokemon import load_regulations


def test_event_round_trip():
    store = EventStore(db_path=":memory:")
    teams = [[(1, "アリス")], [(2, "ボブ")]]
    state = new_event(teams, {1, 2}, load_regulations())
    state.pick(state.current_picker().user_id, 4)
    store.save_event(1, 100, 555, state)
    assert store.load_event(100) == (555, state)
    # ボードを置き直したら message_id を上書きすること
    store.save_event(1, 100, 556, state)
    assert store.load_event(100)[0] == 556
    store.delete_event(100)
    assert store.load_event(100) is None


def test_old_database_with_regulation_tables_still_opens(tmp_path):
    # 以前の版が作った表が残っていても、そのまま開けること
    import sqlite3

    path = str(tmp_path / "event.db")
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE regulations (id INTEGER PRIMARY KEY, name TEXT)")
    connection.commit()
    connection.close()
    store = EventStore(db_path=path)
    assert store.load_event(1) is None
