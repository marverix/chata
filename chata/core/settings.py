import json
import os
from dataclasses import asdict, dataclass, fields

from chata.chat import websearch
from chata.core.paths import config_dir


@dataclass
class Settings:
    language: str = ""  # empty = follow the system locale
    active_model: str = ""  # repo id of the model the server should load
    device: str = ""  # OpenVINO device id; empty = pick the strongest
    port: int = 8000
    hf_token: str = ""  # Hugging Face access token, optional
    web_search: bool = False  # chat choice (off or on with `search_engine`), remembered between runs
    search_engine: str = "wikipedia"  # picked in the chat; see chata.chat.websearch.ENGINES
    langsearch_api_key: str = ""

    @staticmethod
    def _file():
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads(cls._file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        loaded = cls(**{k: v for k, v in raw.items() if k in known})
        if loaded.search_engine not in websearch.ENGINES:  # e.g. an engine that was removed
            loaded.search_engine = cls.search_engine
        return loaded

    def save(self) -> None:
        path = self._file()
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        if os.name == "posix":  # the file may hold a token
            path.chmod(0o600)
