import hashlib
import io
import json
import os
import tarfile

import httpx
import pytest

from chata.chat import pandoc


def archive(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return out.getvalue()


def serve(data: bytes) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=data)))


@pytest.fixture
def release(monkeypatch):
    """A tiny stand-in for the download; returns the bytes the asset describes."""
    data = archive({"pandoc-1/bin/pandoc": b"#!/bin/sh\n", "pandoc-1/bin/other": b"x"})
    monkeypatch.setattr(pandoc, "_binary_name", lambda: "pandoc")
    monkeypatch.setattr(pandoc, "asset", lambda: pandoc.Asset("p.tar.gz", len(data), hashlib.sha256(data).hexdigest()))
    return data


def test_install_takes_only_the_program_and_remove_deletes_it(tmp_path, release):
    assert pandoc.installed(tmp_path) is None
    seen = []
    binary = pandoc.install(lambda done, total: seen.append((done, total)), lambda: False, tmp_path, serve(release))
    assert binary == pandoc.installed(tmp_path) and binary.read_bytes() == b"#!/bin/sh\n"
    assert seen[-1] == (len(release), len(release))
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == ["pandoc"]
    if os.name == "posix":
        assert os.access(binary, os.X_OK)
    pandoc.remove(tmp_path)
    assert pandoc.installed(tmp_path) is None


@pytest.mark.parametrize("change", [lambda d: d[:-1], lambda d: d[:-1] + b"!", lambda d: d + b"!"])
def test_a_download_that_is_not_the_pinned_file_is_not_installed(tmp_path, release, change):
    with pytest.raises(pandoc.PandocError):
        pandoc.install(lambda a, b: None, lambda: False, tmp_path, serve(change(release)))
    assert list(tmp_path.rglob("*")) == []


def test_a_cancelled_download_leaves_nothing(tmp_path, release):
    with pytest.raises(pandoc.PandocError):
        pandoc.install(lambda a, b: None, lambda: True, tmp_path, serve(release))
    assert list(tmp_path.rglob("*")) == []


def test_result_name_is_a_plain_name_in_a_known_format():
    assert pandoc.result_name("../x/report.DOCX") == "report.docx"
    assert pandoc.result_name("page.html") == "page.html"
    for wrong in ("report.pdf", "report"):
        with pytest.raises(pandoc.PandocError):
            pandoc.result_name(wrong)


def test_plain_text_keeps_its_lines_and_is_not_read_as_markup():
    blocks = json.loads(pandoc._literal("# not a heading\n  *indented*\n\nnext"))["blocks"]
    assert [b["t"] for b in blocks] == ["Para", "Para"]
    assert blocks[0]["c"] == [{"t": "Str", "c": "# not a heading"}, {"t": "LineBreak"},
                              {"t": "Str", "c": "\u00a0\u00a0*indented*"}]


@pytest.mark.skipif(os.name != "posix", reason="the stand-in program is a shell script")
def test_pandoc_runs_sandboxed_and_its_error_is_reported(tmp_path):
    program = tmp_path / "pandoc"
    program.write_text('#!/bin/sh\necho "$@" > ' + str(tmp_path / "args") + "\necho 'bad input' >&2\nexit 1\n")
    program.chmod(0o755)
    source = tmp_path / "a.md"
    source.write_text("hi")
    with pytest.raises(pandoc.PandocError, match="bad input"):
        pandoc.convert(program, source, tmp_path / "a.docx")
    assert "--sandbox" in (tmp_path / "args").read_text()
