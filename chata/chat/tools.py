"""What the chat can offer a model, and the permissions the user gives for it. Pure logic (no Qt).

Each permission is one tool the model may call. They are grouped for the menu (all the web search engines
under "Web search"); more groups can follow. What the user allows belongs to one chat (`ChatTools`, stored
with the session); setting a tool up (an API key) is global and lives in `Settings`.
"""
from dataclasses import asdict, dataclass

from chata.chat import websearch

WEB_SEARCH = "web_search"  # the group


@dataclass(frozen=True)
class Permission:
    id: str  # what Settings stores
    group: str
    name: str  # shown as it is; not translated (a product name)


PERMISSIONS = (
    Permission(websearch.WIKIPEDIA, WEB_SEARCH, "Wikipedia"),
    Permission(websearch.LANGSEARCH, WEB_SEARCH, "LangSearch"),
)
IDS = tuple(p.id for p in PERMISSIONS)


def available(permission_id: str, langsearch_key: str) -> bool:
    """Can the user allow it now? LangSearch needs its API key."""
    return websearch.usable(permission_id, langsearch_key)


def allowed(chosen: list[str], langsearch_key: str) -> list[str]:
    """The chosen permissions that can be used right now, in the menu's order."""
    return [p.id for p in PERMISSIONS if p.id in chosen and available(p.id, langsearch_key)]


@dataclass(frozen=True)
class ChatTools:
    """What the model may use in one chat. A new chat starts with the engines and web pages of the last used
    one; whatever reaches the user's files or writes to the disk always starts off."""

    engines: tuple[str, ...] = ()
    pages: bool = False  # read web pages from search results or the user's own links
    download: bool = False  # offer downloads; the user confirms every one
    folder: str = ""  # the folder the model may read; empty = none
    save: bool = False  # propose documents; the user confirms every save
    convert: bool = False  # run pandoc on attached or folder files; the user confirms every save

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> "ChatTools":
        engines = raw.get("engines")
        engines = engines if isinstance(engines, list | tuple) else ()
        return cls(
            tuple(i for i in IDS if i in engines),  # drops permissions that no longer exist
            raw.get("pages") is True,
            raw.get("download") is True,
            raw["folder"] if isinstance(raw.get("folder"), str) else "",
            raw.get("save") is True,
            raw.get("convert") is True,
        )
