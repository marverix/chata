import base64
import io

import pytest
from PIL import Image

from chata.chat import attachments
from chata.chat.sessions import SessionStore
from chata.core import paths


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):  # never touch the real per-user folders
    # Not through XDG_* variables: Windows ignores them.
    for name in ("data_dir", "thumbnails_dir"):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.setattr(paths, name, lambda folder=folder: folder)


def make_image(path, size=(2000, 1000), mode="RGB"):
    Image.new(mode, size, "red").save(path)
    return path


def decode(uri: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(uri.partition(",")[2])))


def test_store_copies_by_default_and_can_keep_the_original(tmp_path):
    original = make_image(tmp_path / "photo.png")
    copy = attachments.store(original, copy=True)
    assert copy != str(original) and attachments.folder() == type(original)(copy).parent
    assert attachments.store(original, copy=False) == str(original)
    assert attachments.store(copy, copy=True) == copy  # already ours: no second copy


def test_forget_removes_our_copies_but_never_an_original(tmp_path):
    original = make_image(tmp_path / "photo.png")
    copy = attachments.store(original, copy=True)
    attachments.forget([copy, str(original)])
    assert original.exists() and not type(original)(copy).exists()


def test_encode_shrinks_the_longer_side_only_when_asked(tmp_path):
    original = make_image(tmp_path / "big.png")
    assert max(decode(attachments.encode(original, downscale=True)).size) == attachments.MAX_SIDE
    assert decode(attachments.encode(original, downscale=False)).size == (2000, 1000)
    small = make_image(tmp_path / "small.png", (300, 200))
    assert decode(attachments.encode(small, downscale=True)).size == (300, 200)  # never enlarged


def test_thumbnail_is_cached_and_missing_files_give_none(tmp_path):
    original = make_image(tmp_path / "photo.png")
    thumb = attachments.thumbnail(original)
    assert thumb is not None and max(Image.open(thumb).size) == attachments.THUMB_SIDE
    assert attachments.thumbnail(original) == thumb
    assert attachments.thumbnail(tmp_path / "gone.png") is None


def test_session_keeps_the_image_paths_of_a_message(tmp_path):
    store = SessionStore(tmp_path / "s.db")
    sid = store.create()
    store.add(sid, "user", "what is this?", ["/a/one.png", "/a/two.png"])
    store.add(sid, "assistant", "a cat")
    user, assistant = store.messages(sid)
    assert user.images == ("/a/one.png", "/a/two.png") and assistant.images == ()
