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


def test_old_single_engine_choice_becomes_a_tool_permission(config):
    (config / "settings.json").write_text(json.dumps(
        {"search_engine": "langsearch", "web_search": True, "port": 9000}))
    s = Settings.load()
    assert (s.enabled_tools, s.port) == (["langsearch"], 9000)
    s.save()
    assert "web_search" not in (config / "settings.json").read_text()


def test_old_search_that_was_off_or_removed_gives_no_or_the_default_permission(config):
    (config / "settings.json").write_text(json.dumps({"search_engine": "duckduckgo", "web_search": False}))
    assert Settings.load().enabled_tools == []
    (config / "settings.json").write_text(json.dumps({"search_engine": "duckduckgo", "web_search": True}))
    assert Settings.load().enabled_tools == ["wikipedia"]


def test_unknown_permissions_are_dropped_and_old_brave_settings_with_them(config):
    (config / "settings.json").write_text(json.dumps(
        {"enabled_tools": ["wikipedia", "brave"], "brave_api_key": "old"}))
    s = Settings.load()
    assert s.enabled_tools == ["wikipedia"]
    s.save()
    assert "brave" not in (config / "settings.json").read_text()
