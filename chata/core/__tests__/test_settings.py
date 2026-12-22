import json
import os
import stat

import pytest

from chata.core import settings as settings_module
from chata.core.settings import Settings


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "config_dir", lambda: tmp_path)
    return tmp_path


def test_roundtrip_and_old_keys_ignored(config):
    (config / "settings.json").write_text(json.dumps({"hf_token": "hf_x", "llmstats_api_key": "old", "port": 9000}))
    s = Settings.load()
    assert (s.hf_token, s.port) == ("hf_x", 9000)
    s.hf_token = "hf_y"
    s.save()
    assert Settings.load().hf_token == "hf_y"
    assert "llmstats_api_key" not in (config / "settings.json").read_text()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_settings_file_is_private(config):
    Settings(hf_token="hf_secret").save()
    assert stat.S_IMODE((config / "settings.json").stat().st_mode) == 0o600


def test_a_removed_search_engine_falls_back_to_the_default(config):
    (config / "settings.json").write_text(json.dumps({"search_engine": "duckduckgo", "port": 9000}))
    s = Settings.load()
    assert (s.search_engine, s.port) == ("wikipedia", 9000)


def test_old_brave_settings_are_dropped(config):
    (config / "settings.json").write_text(json.dumps(
        {"search_engine": "brave", "brave_api_key": "old", "web_search": True}))
    s = Settings.load()
    assert (s.search_engine, s.web_search) == ("wikipedia", True)
    s.save()
    assert "brave" not in (config / "settings.json").read_text()
