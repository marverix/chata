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
