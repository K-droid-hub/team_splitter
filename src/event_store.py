import json
import os
import sqlite3

from src.event_roulette import EventState

# DB ファイルの既定パス。WORKDIR /app 前提で volume マウント先に載る相対パス
DEFAULT_DB_PATH = "data/event.db"


class EventStore:
    """進行中のイベントを SQLite に永続化するストア。

    イベントの途中で bot が再起動しても、選んだ番号や試合結果を失わないようにする。
    レギュレーションの一覧はコードで持つ(Discord からは編集しない)ので、ここには置かない。
    以前の版が作った regulations などの表が残っていても使わない
    """

    def __init__(self, db_path=None):
        self.db_path = db_path or os.getenv("EVENT_DB_PATH", DEFAULT_DB_PATH)
        self.connection = self._connect_db()
        self._create_tables()

    def _connect_db(self):
        # :memory: 以外は親ディレクトリを用意してから接続する
        if self.db_path != ":memory:":
            directory = os.path.dirname(self.db_path)
            if directory:
                os.makedirs(directory, exist_ok=True)
        return sqlite3.connect(self.db_path, check_same_thread=False)

    def _create_tables(self):
        # 進行中のイベントは、ボードを置いたテキストチャンネルに 1 つ
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            "channel_id INTEGER PRIMARY KEY, "
            "guild_id INTEGER NOT NULL, "
            "message_id INTEGER, "
            "state TEXT NOT NULL)"
        )
        self.connection.commit()

    def save_event(self, guild_id, channel_id, message_id, state):
        self.connection.execute(
            "INSERT INTO events (channel_id, guild_id, message_id, state) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(channel_id) DO UPDATE SET "
            "guild_id = excluded.guild_id, "
            "message_id = excluded.message_id, "
            "state = excluded.state",
            (channel_id, guild_id, message_id, json.dumps(state.to_dict(), ensure_ascii=False)),
        )
        self.connection.commit()

    # (message_id, EventState) を返す。無ければ None
    def load_event(self, channel_id):
        row = self.connection.execute(
            "SELECT message_id, state FROM events WHERE channel_id = ?", (channel_id,)
        ).fetchone()
        if row is None:
            return None
        return row[0], EventState.from_dict(json.loads(row[1]))

    def delete_event(self, channel_id):
        self.connection.execute("DELETE FROM events WHERE channel_id = ?", (channel_id,))
        self.connection.commit()
