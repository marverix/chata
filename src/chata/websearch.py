"""Web search for the chat: Wikipedia without a key, or the Brave Search API with one.

The app searches itself and puts the results into the prompt, so it works with small models that
are poor at calling tools. Pure logic (no Qt) so it can be tested with canned responses.
"""
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import quote

import httpx

WIKIPEDIA = "wikipedia"
BRAVE = "brave"
ENGINES = (WIKIPEDIA, BRAVE)

_WIKI_API = "https://{lang}.wikipedia.org/w/api.php"
_WIKI_PAGE = "https://{lang}.wikipedia.org/wiki/{title}"
_BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
# Wikimedia blocks generic agents (403/429). Its policy asks for the app name plus a way to reach the
# maintainers: replace the placeholder with the project's real URL or a contact address.
PROJECT_CONTACT = "https://github.com/"
_USER_AGENT = f"Chata/0.1 ({PROJECT_CONTACT})"
_THINK = re.compile(r"<think>.*?</think>|\A.*?</think>", re.S)


class SearchError(Exception):
    """A readable reason the search did not produce results."""


@dataclass(frozen=True)
class Result:
    title: str
    url: str
    snippet: str


def _wikipedia(query: str, lang: str, client: httpx.Client) -> list[Result]:
    """Article introductions, best match first (generator=search gives pages unordered, hence `index`)."""
    params = {
        "action": "query", "format": "json", "formatversion": "2", "generator": "search",
        "gsrsearch": query, "gsrlimit": 8, "prop": "extracts", "exintro": 1, "explaintext": 1, "exchars": 700,
    }
    r = client.get(_WIKI_API.format(lang=lang), params=params, headers={"User-Agent": _USER_AGENT})
    if r.status_code == 429:
        raise SearchError("Wikipedia rate limit reached.")
    r.raise_for_status()
    pages = sorted((r.json().get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 0))
    return [Result(p["title"], _WIKI_PAGE.format(lang=lang, title=quote(p["title"].replace(" ", "_"))),
                   " ".join((p.get("extract") or "").split()))
            for p in pages if p.get("title")]


def _brave(query: str, key: str, client: httpx.Client) -> list[Result]:
    if not key:
        raise SearchError("Brave Search needs an API key. Add it in Settings.")
    r = client.get(_BRAVE_URL, params={"q": query, "count": 8},
                   headers={"X-Subscription-Token": key, "Accept": "application/json"})
    if r.status_code in (401, 403):
        raise SearchError("Brave Search rejected the API key.")
    if r.status_code == 429:
        raise SearchError("Brave Search rate limit reached.")
    r.raise_for_status()
    found = (r.json().get("web") or {}).get("results") or []
    return [Result(_text(i.get("title", "")), i.get("url", ""), _text(i.get("description", "")))
            for i in found if i.get("url")]


def _text(markup: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", markup).replace("&amp;", "&").replace("&quot;", '"').split())


def search(query: str, engine: str = WIKIPEDIA, brave_key: str = "", limit: int = 5,
           client: httpx.Client | None = None, lang: str = "en") -> list[Result]:
    own = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=True)
    try:
        found = _brave(query, brave_key, client) if engine == BRAVE else _wikipedia(query, lang, client)
    except httpx.HTTPError as e:
        raise SearchError(f"The search request failed: {e}") from e
    finally:
        if own:
            client.close()
    return found[:limit]


def context_prompt(question: str, query: str, results: list[Result], today: date | None = None) -> str:
    """The user's message with the search results put in front of it."""
    today = today or date.today()
    lines = [f"Web search results for \"{query}\" (retrieved {today.isoformat()}):", ""]
    for i, r in enumerate(results, 1):
        lines += [f"[{i}] {r.title}", f"    {r.url}"]
        if r.snippet:
            lines.append(f"    {r.snippet}")
        lines.append("")
    lines += [
        "Answer the question below using these results when they are relevant. Cite sources as [1], [2]. "
        "If the results do not contain the answer, say so instead of guessing.",
        "",
        f"Question: {question}",
    ]
    return "\n".join(lines)


def sources_markdown(results: list[Result], heading: str) -> str:
    items = "\n".join(f"{i}. [{r.title}]({r.url})" for i, r in enumerate(results, 1))
    return f"**{heading}**\n\n{items}"


def clean_query(raw: str, fallback: str) -> str:
    """A model-written search query: drop reasoning, quotes and extra lines; fall back to the question."""
    text = _THINK.sub("", raw).strip()
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    line = line.strip("\"'`* ").removeprefix("Query:").removeprefix("query:").strip()
    return line[:200] if line else fallback[:200]
