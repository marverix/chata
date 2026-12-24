import json
import os
from dataclasses import asdict, dataclass, field, fields

from chata.chat import tools, websearch
from chata.core.paths import config_dir


@dataclass
class Settings:
    language: str = ""  # empty = follow the system locale
    active_model: str = ""  # repo id of the model the server should load
    device: str = ""  # OpenVINO device id; empty = pick the strongest
    port_mode: str = "random"  # "random": a free port in network.RANDOM_PORTS at every start; "fixed": `port`
    port: int = 8000
    listen_on_network: bool = False  # bind 0.0.0.0: everyone on the network can use the server, without a password
    chat_font_size: int = 16  # pixels, the conversation only
    hf_token: str = ""  # Hugging Face access token, optional
    enabled_tools: list[str] = field(default_factory=list)  # permissions given to the model in the chat, see chata.chat.tools
    langsearch_api_key: str = ""
    tool_folder: str = ""  # the folder the model may read with its tools; empty = none
    tool_save: bool = False  # the model may propose documents; the user confirms every save
    tool_pages: bool = False  # the model may read web pages from search results or the user's own links
    tool_download: bool = False  # the model may offer downloads; the user confirms every one
    image_copy: bool = True  # keep our own copy of attached images (else only the path to the original)
    image_downscale: bool = True  # shrink big images before the model gets them: faster, fewer tokens

    @staticmethod
    def _file():
        return config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads(cls._file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if "enabled_tools" not in raw and raw.get("web_search"):  # before tool permissions: one engine, on or off
            engine = raw.get("search_engine")
            raw["enabled_tools"] = [engine if engine in websearch.ENGINES else websearch.WIKIPEDIA]
        known = {f.name for f in fields(cls)}
        loaded = cls(**{k: v for k, v in raw.items() if k in known})
        chosen = loaded.enabled_tools if isinstance(loaded.enabled_tools, list) else []
        loaded.enabled_tools = [t for t in tools.IDS if t in chosen]  # drops permissions that no longer exist
        return loaded

    def save(self) -> None:
        path = self._file()
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        if os.name == "posix":  # the file may hold a token
            path.chmod(0o600)
