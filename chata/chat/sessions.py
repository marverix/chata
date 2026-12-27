import json
import sqlite3
import time
from dataclasses import dataclass, field

from chata.chat import attachments
from chata.chat.tools import ChatTools
from chata.core.paths import data_dir


@dataclass(frozen=True)
class Session:
    id: int
    title: str
    updated: float


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    images: tuple[str, ...] = ()  # paths of attached images (user messages)
    meta: dict = field(default_factory=dict)  # replies: "model" that answered, "tools" it used


class SessionStore:
    def __init__(self, path=None):
        self.db = sqlite3.connect(path or data_dir() / "sessions.db")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, created REAL, updated REAL);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL, content TEXT NOT NULL, ts REAL);
            """
        )
        if "tools" not in {row[1] for row in self.db.execute("PRAGMA table_info(sessions)")}:  # older databases
            self.db.execute("ALTER TABLE sessions ADD COLUMN tools TEXT NOT NULL DEFAULT ''")
            self.db.commit()
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(messages)")}
        if "images" not in columns:  # databases from before images could be attached
            self.db.execute("ALTER TABLE messages ADD COLUMN images TEXT NOT NULL DEFAULT ''")
            self.db.commit()
        if "meta" not in columns:  # databases from before replies remembered their model and tools
            self.db.execute("ALTER TABLE messages ADD COLUMN meta TEXT NOT NULL DEFAULT ''")
            self.db.commit()

    def create(self, title: str = "") -> int:
        now = time.time()
        cur = self.db.execute(
            "INSERT INTO sessions (title, created, updated) VALUES (?, ?, ?)", (title, now, now)
        )
        self.db.commit()
        return cur.lastrowid

    def sessions(self) -> list[Session]:
        rows = self.db.execute("SELECT id, title, updated FROM sessions ORDER BY updated DESC")
        return [Session(*r) for r in rows]

    def messages(self, session_id: int) -> list[Message]:
        rows = self.db.execute(
            "SELECT role, content, images, meta FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
        )
        return [Message(role, content, tuple(json.loads(images)) if images else (), json.loads(meta) if meta else {})
                for role, content, images, meta in rows]

    def add(self, session_id: int, role: str, content: str, images: tuple[str, ...] | list[str] = (),
            meta: dict | None = None) -> None:
        now = time.time()
        self.db.execute(
            "INSERT INTO messages (session_id, role, content, ts, images, meta) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, role, content, now, json.dumps(list(images)) if images else "",
             json.dumps(meta) if meta else ""),
        )
        self.db.execute("UPDATE sessions SET updated = ? WHERE id = ?", (now, session_id))
        self.db.commit()

    def set_title(self, session_id: int, title: str) -> None:
        self.db.execute("UPDATE sessions SET title = ? WHERE id = ?", (title, session_id))
        self.db.commit()

    def tools(self, session_id: int) -> ChatTools | None:
        """What the model may use in this chat; None if nothing was stored (a chat from an older version)."""
        row = self.db.execute("SELECT tools FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return ChatTools.from_dict(json.loads(row[0])) if row and row[0] else None

    def set_tools(self, session_id: int, chosen: ChatTools) -> None:
        # Not a use of the chat: `updated`, and with it the order of the list, stays.
        self.db.execute("UPDATE sessions SET tools = ? WHERE id = ?", (json.dumps(chosen.to_dict()), session_id))
        self.db.commit()

    def delete(self, session_id: int) -> None:
        for message in self.messages(session_id):
            attachments.forget(list(message.images))
        self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.db.commit()
