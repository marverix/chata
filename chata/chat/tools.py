"""What the chat can offer a model, and the permissions the user gives for it. Pure logic (no Qt).

Each permission is one tool the model may call. They are grouped for the menu (all the web search engines
under "Web search"); more groups can follow. The user's choice is a list of permission ids in `Settings`.
"""
from dataclasses import dataclass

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
