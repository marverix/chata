"""Web search for the chat: Wikipedia without a key, or the LangSearch API (free key, no card).

Two ways to use it. A model whose chat template supports tools gets `tool()` and decides itself when to
search. For any other model the app searches for every message and puts the results into the prompt
(`context_prompt`). Pure logic (no Qt) so it can be tested with canned responses.
"""
import json
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import quote

import httpx

WIKIPEDIA = "wikipedia"
LANGSEARCH = "langsearch"
ENGINES = (WIKIPEDIA, LANGSEARCH)


def usable(engine: str, langsearch_key: str) -> bool:
    """Wikipedia always works; LangSearch needs its API key."""
    return engine == WIKIPEDIA or (engine == LANGSEARCH and bool(langsearch_key.strip()))

_WIKI_API = "https://{lang}.wikipedia.org/w/api.php"
_WIKI_PAGE = "https://{lang}.wikipedia.org/wiki/{title}"
_LANGSEARCH_URL = "https://api.langsearch.com/v1/web-search"
_SNIPPET_CHARS = 700  # a long prompt is slow to prefill on a small GPU
# Wikimedia blocks generic agents (403/429). Its policy asks for the app name plus a way to reach the
# maintainers, so the agent carries the project URL.
PROJECT_CONTACT = "https://github.com/marverix/chata"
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


def _error_message(r: httpx.Response) -> str:
    """The API's own explanation (`message` or `msg`), if the body has one."""
    try:
        body = r.json()
    except ValueError:
        return ""
    return str(body.get("message") or body.get("msg") or "") if isinstance(body, dict) else ""


def _langsearch(query: str, key: str, client: httpx.Client) -> list[Result]:
    if not key:
        raise SearchError("LangSearch needs an API key. Add it in the Tools tab.")
    r = client.post(_LANGSEARCH_URL, json={"query": query, "count": 8, "freshness": "noLimit"},
                    headers={"Authorization": f"Bearer {key}"})
    if r.status_code in (401, 403):
        raise SearchError("LangSearch rejected the API key.")
    if r.status_code == 429:
        # Either the short-term rate limit or the daily allowance (resets at 00:00 UTC); the API says which.
        raise SearchError(f"LangSearch limit reached. {_error_message(r)}".strip())
    r.raise_for_status()
    body = r.json()
    found = (((body.get("data") or {}).get("webPages") or {}).get("value")) or []
    results = []
    for i in found:
        if not i.get("url"):
            continue
        text = i.get("snippet") or i.get("text") or " ".join(i.get("highlights") or [])
        results.append(Result(" ".join((i.get("name") or i["url"]).split()), i["url"],
                              " ".join(text.split())[:_SNIPPET_CHARS]))
    return results


def _text(markup: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", markup).replace("&amp;", "&").replace("&quot;", '"').split())


def search(query: str, engine: str = WIKIPEDIA, api_key: str = "", limit: int = 5,
           client: httpx.Client | None = None, lang: str = "en") -> list[Result]:
    own = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=True)
    try:
        found = _langsearch(query, api_key, client) if engine == LANGSEARCH else _wikipedia(query, lang, client)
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


# One tool per engine, so a model that may use both picks the one that fits the question.
TOOL_NAMES = {WIKIPEDIA: "search_wikipedia", LANGSEARCH: "search_web"}
_TOOL_HELP = {
    WIKIPEDIA: ("Search Wikipedia for encyclopedic facts: people, places, history, science, definitions. It returns "
                "article introductions. It does not cover news, prices or recent events."),
    LANGSEARCH: ("Search the web (today is {today}). Use it for recent events, news, prices, or anything an "
                 "encyclopedia would not have."),
}


def tool(engine: str = WIKIPEDIA, today: date | None = None) -> dict:
    """The OpenAI-style tool definition that lets a model ask for a search with this engine itself."""
    help_text = _TOOL_HELP[engine].format(today=(today or date.today()).isoformat())
    return {"type": "function", "function": {
        "name": TOOL_NAMES[engine],
        "description": f"{help_text} Do not use it for small talk, or for things you already know well.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "A short search query, at most 8 words."}},
            "required": ["query"]},
    }}


def engine_for_tool(name: str) -> str | None:
    return next((engine for engine, tool_name in TOOL_NAMES.items() if tool_name == name), None)


def tool_query(arguments: str | dict) -> str:
    """The query out of a tool call's arguments (a JSON string or an object); empty if there is none."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return ""
    query = arguments.get("query", "") if isinstance(arguments, dict) else ""
    return query.strip()[:200] if isinstance(query, str) else ""


def tool_result(numbered: list[tuple[int, Result]]) -> str:
    """What the model reads after calling the tool. Numbers are shared by all searches of one answer."""
    if not numbered:
        return "No results."
    lines = []
    for n, r in numbered:
        lines += [f"[{n}] {r.title}", f"    {r.url}"]
        if r.snippet:
            lines.append(f"    {r.snippet}")
    lines += ["", "Answer using these results when they are relevant, and cite them as [1], [2]. "
              "If they do not contain the answer, say so instead of guessing."]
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
