import sqlite3
import time
from dataclasses import dataclass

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
            "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
        )
        return [Message(*r) for r in rows]

    def add(self, session_id: int, role: str, content: str) -> None:
        now = time.time()
        self.db.execute(
            "INSERT INTO messages (session_id, role, content, ts) VALUES (?, ?, ?, ?)",
            (session_id, role, content, now),
        )
        self.db.execute("UPDATE sessions SET updated = ? WHERE id = ?", (now, session_id))
        self.db.commit()

    def set_title(self, session_id: int, title: str) -> None:
        self.db.execute("UPDATE sessions SET title = ? WHERE id = ?", (title, session_id))
        self.db.commit()

    def delete(self, session_id: int) -> None:
        self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.db.commit()
