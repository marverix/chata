import subprocess
import sys
import threading
import time

import pytest

from chata.models import downloader


def fake_child(monkeypatch, script: str):
    real = subprocess.Popen
    monkeypatch.setattr(downloader.subprocess, "Popen",
                        lambda cmd, **kw: real([sys.executable, "-c", script], **kw))


def test_progress_and_stage_are_forwarded(monkeypatch):
    fake_child(monkeypatch, (
        "import json\n"
        "print(json.dumps({'event':'stage','name':'downloading'}), flush=True)\n"
        "print(json.dumps({'event':'progress','done':5,'total':10}), flush=True)\n"
        "print(json.dumps({'event':'done'}), flush=True)\n"))
    seen, stages = [], []
    downloader.fetch("a/b", lambda d, t: seen.append((d, t)), stages.append)
    assert seen == [(5, 10)] and stages == ["downloading"]


def test_child_error_becomes_exception(monkeypatch):
    fake_child(monkeypatch, "import json,sys\nprint(json.dumps({'event':'error','message':'boom'}))\nsys.exit(1)")
    with pytest.raises(RuntimeError, match="boom"):
        downloader.fetch("a/b", lambda d, t: None)


def test_cancel_kills_the_child_quickly(monkeypatch):
    fake_child(monkeypatch, "import time\nprint('{\"event\": \"stage\", \"name\": \"downloading\"}', flush=True)\ntime.sleep(60)")
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    start = time.time()
    with pytest.raises(downloader.Cancelled):
        downloader.fetch("a/b", lambda d, t: None, cancel=cancel)
    assert time.time() - start < 5


def test_vision_language_layout_counts_as_installed(tmp_path, monkeypatch):
    from chata.models import downloader

    monkeypatch.setattr(downloader, "status", lambda p: downloader.Status.READY)
    assert not downloader.is_ready(tmp_path)
    (tmp_path / "openvino_language_model.xml").write_text("x")
    assert downloader.is_ready(tmp_path)
