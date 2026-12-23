import sqlite3

from chata.chat.sessions import SessionStore


def test_roundtrip(tmp_path):
    s = SessionStore(tmp_path / "s.db")
    a = s.create("one")
    s.add(a, "user", "hi\nthere")
    s.add(a, "assistant", "hello")
    assert [m.content for m in s.messages(a)] == ["hi\nthere", "hello"]
    b = s.create("two")
    s.add(b, "user", "x")
    assert [x.id for x in s.sessions()] == [b, a]  # most recently updated first
    s.delete(a)
    assert [x.id for x in s.sessions()] == [b]


def test_reply_remembers_model_and_tools_also_in_an_old_database(tmp_path):
    old = sqlite3.connect(tmp_path / "s.db")
    old.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id INTEGER, role TEXT, content TEXT, ts REAL)")
    old.close()
    s = SessionStore(tmp_path / "s.db")
    a = s.create("one")
    meta = {"model": "Qwen3.5-4B", "tools": [{"engine": "wikipedia", "query": "q", "count": 2, "error": ""}]}
    s.add(a, "user", "hi")
    s.add(a, "assistant", "hello", meta=meta)
    assert [m.meta for m in s.messages(a)] == [{}, meta]
