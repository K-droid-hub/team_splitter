import json
import os
import sqlite3

from src.regulation_pokemon import DEFAULT_POKEMON_LISTS
from src.event_roulette import (
    DEFAULT_NOTES,
    DEFAULT_REGULATIONS,
    FIRST_DEFAULTS,
    MAX_NOTE_LENGTH,
    MAX_REGULATION_NAME,
    MAX_REGULATIONS,
    RETIRED_DEFAULTS,
    EventError,
    EventState,
    Regulation,
)

def dump_pokemon(pokemon):
    return json.dumps(pokemon) if pokemon else None


def load_pokemon(text):
    return json.loads(text) if text else None


# DB ファイルの既定パス。WORKDIR /app 前提で volume マウント先に載る相対パス
DEFAULT_DB_PATH = "data/event.db"


class EventStore:
    """レギュレーション一覧(サーバーごと)と進行中のイベントを SQLite に永続化するストア。

    イベントの途中で bot が再起動しても、選んだ番号や試合結果を失わないようにする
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
        # 初期案を入れたサーバーを覚えておく。全部消したあとに初期案が復活しないように
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS regulation_guilds (guild_id INTEGER PRIMARY KEY)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS regulations ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "guild_id INTEGER NOT NULL, "
            "name TEXT NOT NULL, "
            "draft INTEGER NOT NULL DEFAULT 0, "
            "pokemon TEXT, "
            "banned TEXT, "
            "note TEXT)"
        )
        self._migrate_pokemon_column()
        self._migrate_banned_column()
        self._migrate_note_column()
        # サーバーごとに、どの初期案をもう入れたか。後から足した初期案を既存のサーバーにも
        # 1 度だけ入れ、消した案が復活しないようにする
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS regulation_defaults ("
            "guild_id INTEGER NOT NULL, "
            "name TEXT NOT NULL, "
            "PRIMARY KEY (guild_id, name))"
        )
        self._migrate_offered_defaults()
        # 進行中のイベントは、ボードを置いたテキストチャンネルに 1 つ
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            "channel_id INTEGER PRIMARY KEY, "
            "guild_id INTEGER NOT NULL, "
            "message_id INTEGER, "
            "state TEXT NOT NULL)"
        )
        self.connection.commit()

    # ポケモン指定の列が無い DB(この列を足す前に作ったもの)に列を足し、初期案の一覧も入れる
    def _migrate_pokemon_column(self):
        columns = [row[1] for row in self.connection.execute("PRAGMA table_info(regulations)")]
        if "pokemon" in columns:
            return
        self.connection.execute("ALTER TABLE regulations ADD COLUMN pokemon TEXT")
        for name, pokemon in DEFAULT_POKEMON_LISTS.items():
            self.connection.execute(
                "UPDATE regulations SET pokemon = ? WHERE name = ?",
                (json.dumps(pokemon), name),
            )

    def _migrate_banned_column(self):
        columns = [row[1] for row in self.connection.execute("PRAGMA table_info(regulations)")]
        if "banned" not in columns:
            self.connection.execute("ALTER TABLE regulations ADD COLUMN banned TEXT")

    # 説明の列が無い DB に列を足し、初期案の説明を入れる
    def _migrate_note_column(self):
        columns = [row[1] for row in self.connection.execute("PRAGMA table_info(regulations)")]
        if "note" in columns:
            return
        self.connection.execute("ALTER TABLE regulations ADD COLUMN note TEXT")
        for name, note in DEFAULT_NOTES.items():
            self.connection.execute(
                "UPDATE regulations SET note = ? WHERE name = ?", (note, name)
            )

    # この表を作る前に初期案を入れたサーバーは、最初の版の初期案を入れ済みとして記録する
    def _migrate_offered_defaults(self):
        self.connection.execute(
            "INSERT OR IGNORE INTO regulation_defaults (guild_id, name) "
            "SELECT g.guild_id, d.name FROM regulation_guilds g, "
            "(SELECT ? AS name" + " UNION ALL SELECT ?" * (len(FIRST_DEFAULTS) - 1) + ") d "
            "WHERE NOT EXISTS (SELECT 1 FROM regulation_defaults r WHERE r.guild_id = g.guild_id)",
            FIRST_DEFAULTS,
        )

    # ---- レギュレーション一覧 ----

    # まだ入れていない初期案を入れる。新しいサーバーなら全部、既存のサーバーなら後から足した案だけ
    def _seed_if_new(self, guild_id):
        offered = {
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM regulation_defaults WHERE guild_id = ?", (guild_id,)
            )
        }
        self._retire_defaults(guild_id, offered)
        pending = [name for name in DEFAULT_REGULATIONS if name not in offered]
        if not pending:
            return
        existing = {
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM regulations WHERE guild_id = ?", (guild_id,)
            )
        }
        self.connection.execute(
            "INSERT OR IGNORE INTO regulation_guilds (guild_id) VALUES (?)", (guild_id,)
        )
        self.connection.executemany(
            "INSERT INTO regulations (guild_id, name, draft, pokemon, note) "
            "VALUES (?, ?, 0, ?, ?)",
            [
                (
                    guild_id,
                    name,
                    dump_pokemon(DEFAULT_POKEMON_LISTS.get(name)),
                    DEFAULT_NOTES.get(name),
                )
                for name in pending
                if name not in existing  # 手で同じ名前を足していたら二重にしない
            ],
        )
        self.connection.executemany(
            "INSERT INTO regulation_defaults (guild_id, name) VALUES (?, ?)",
            [(guild_id, name) for name in pending],
        )
        self.connection.commit()

    # 初期案から外した案を消す。初期案として入れたもの(記録が残っているもの)だけが対象で、
    # 記録も消すので 1 度きり。後から手で足し直した同名の案は残る
    def _retire_defaults(self, guild_id, offered):
        retired = [name for name in RETIRED_DEFAULTS if name in offered]
        if not retired:
            return
        for name in retired:
            self.connection.execute(
                "DELETE FROM regulations WHERE guild_id = ? AND name = ?", (guild_id, name)
            )
            self.connection.execute(
                "DELETE FROM regulation_defaults WHERE guild_id = ? AND name = ?",
                (guild_id, name),
            )
            offered.discard(name)
        self.connection.commit()

    def _rows(self, guild_id):
        self._seed_if_new(guild_id)
        return self.connection.execute(
            "SELECT id, name, draft, pokemon, banned, note FROM regulations "
            "WHERE guild_id = ? ORDER BY id",
            (guild_id,),
        ).fetchall()

    def load_regulations(self, guild_id):
        return [
            Regulation(
                name, bool(draft), load_pokemon(pokemon), load_pokemon(banned), note or ""
            )
            for _, name, draft, pokemon, banned, note in self._rows(guild_id)
        ]

    def add_regulation(self, guild_id, name):
        name = " ".join(name.split())
        if not name:
            raise EventError("名前を入力してください。")
        if len(name) > MAX_REGULATION_NAME:
            raise EventError(f"名前は {MAX_REGULATION_NAME} 文字までにしてください。")
        rows = self._rows(guild_id)
        if len(rows) >= MAX_REGULATIONS:
            raise EventError(f"レギュレーションは {MAX_REGULATIONS} 個までです。")
        if any(row[1] == name for row in rows):
            raise EventError(f"「{name}」は登録済みです。")
        self.connection.execute(
            "INSERT INTO regulations (guild_id, name, draft) VALUES (?, ?, 0)",
            (guild_id, name),
        )
        self.connection.commit()

    # index は load_regulations の並び(0 始まり)。編集画面が古くても取り違えないよう名前でも照合する
    def _row_id(self, guild_id, index, name):
        rows = self._rows(guild_id)
        if not 0 <= index < len(rows) or rows[index][1] != name:
            raise EventError("一覧が変わっています。編集画面を開き直してください。")
        return rows[index][0]

    def delete_regulation(self, guild_id, index, name):
        row_id = self._row_id(guild_id, index, name)
        self.connection.execute("DELETE FROM regulations WHERE id = ?", (row_id,))
        self.connection.commit()

    def toggle_draft(self, guild_id, index, name):
        row_id = self._row_id(guild_id, index, name)
        self.connection.execute(
            "UPDATE regulations SET draft = 1 - draft WHERE id = ?", (row_id,)
        )
        self.connection.commit()

    # 使えるポケモンを英語名の並びで指定する。空なら指定を外す
    def set_pokemon(self, guild_id, index, name, pokemon):
        row_id = self._row_id(guild_id, index, name)
        self.connection.execute(
            "UPDATE regulations SET pokemon = ? WHERE id = ?", (dump_pokemon(pokemon), row_id)
        )
        self.connection.commit()

    # 使えないポケモンを英語名の並びで指定する。空なら禁止を外す
    def set_banned(self, guild_id, index, name, banned):
        row_id = self._row_id(guild_id, index, name)
        self.connection.execute(
            "UPDATE regulations SET banned = ? WHERE id = ?", (dump_pokemon(banned), row_id)
        )
        self.connection.commit()

    # 結果に出す説明を書き換える。改行は残し、行ごとの余分な空白は詰める
    def set_note(self, guild_id, index, name, note):
        note = "\n".join(" ".join(line.split()) for line in note.strip().splitlines()).strip()
        if len(note) > MAX_NOTE_LENGTH:
            raise EventError(f"説明は {MAX_NOTE_LENGTH} 文字までにしてください。")
        row_id = self._row_id(guild_id, index, name)
        self.connection.execute(
            "UPDATE regulations SET note = ? WHERE id = ?", (note or None, row_id)
        )
        self.connection.commit()

    def reset_regulations(self, guild_id):
        self.connection.execute("DELETE FROM regulations WHERE guild_id = ?", (guild_id,))
        self.connection.execute(
            "DELETE FROM regulation_guilds WHERE guild_id = ?", (guild_id,)
        )
        self.connection.execute(
            "DELETE FROM regulation_defaults WHERE guild_id = ?", (guild_id,)
        )
        self.connection.commit()
        self._seed_if_new(guild_id)

    # ---- 進行中のイベント ----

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
