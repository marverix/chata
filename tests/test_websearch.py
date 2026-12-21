from datetime import date

import httpx
import pytest

from chata import websearch
from chata.websearch import Result

WIKI_REPLY = {"query": {"pages": [
    {"pageid": 2, "title": "Łódź", "index": 2, "extract": "Łódź is a city\nin central Poland."},
    {"pageid": 1, "title": "Lodz Ghetto", "index": 1, "extract": "A WWII ghetto."},
    {"pageid": 3, "title": "No extract", "index": 3},
]}}


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_wikipedia_results_are_ordered_and_linked():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host"] = request.url.host
        seen["q"] = request.url.params["gsrsearch"]
        seen["agent"] = request.headers["user-agent"]
        return httpx.Response(200, json=WIKI_REPLY)

    found = websearch.search("lodz", lang="pl", client=client(handler))
    assert [r.title for r in found] == ["Lodz Ghetto", "Łódź", "No extract"]
    assert found[1] == Result("Łódź", "https://pl.wikipedia.org/wiki/%C5%81%C3%B3d%C5%BA", "Łódź is a city in central Poland.")
    assert found[2].snippet == ""
    assert seen["host"] == "pl.wikipedia.org" and seen["q"] == "lodz" and seen["agent"].startswith("Chata/")


def test_wikipedia_with_no_matches_is_an_empty_list():
    assert websearch.search("zzzz", client=client(lambda r: httpx.Response(200, json={"batchcomplete": True}))) == []


def test_wikipedia_rate_limit_is_a_readable_error():
    with pytest.raises(websearch.SearchError, match="rate limit"):
        websearch.search("x", client=client(lambda r: httpx.Response(429)))


def test_brave_results_and_headers():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers["x-subscription-token"]
        seen["q"] = request.url.params["q"]
        body = {"web": {"results": [
            {"title": "A <strong>b</strong>", "url": "https://a.example", "description": "d &amp; e"},
            {"title": "no url"},
        ]}}
        return httpx.Response(200, json=body)

    found = websearch.search("llm", websearch.BRAVE, "secret", client=client(handler))
    assert found == [Result("A b", "https://a.example", "d & e")]
    assert seen == {"key": "secret", "q": "llm"}


def test_brave_without_key_or_with_bad_key():
    with pytest.raises(websearch.SearchError, match="API key"):
        websearch.search("x", websearch.BRAVE, "", client=client(lambda r: httpx.Response(200)))
    with pytest.raises(websearch.SearchError, match="rejected"):
        websearch.search("x", websearch.BRAVE, "bad", client=client(lambda r: httpx.Response(401)))


def test_network_failure_becomes_search_error():
    def boom(request):
        raise httpx.ConnectError("offline")

    with pytest.raises(websearch.SearchError, match="offline"):
        websearch.search("x", client=client(boom))


def test_limit_and_context_prompt():
    c = client(lambda r: httpx.Response(200, json=WIKI_REPLY))
    assert len(websearch.search("x", limit=1, client=c)) == 1
    prompt = websearch.context_prompt("What is it?", "openvino genai", [Result("T", "https://u", "S")], date(2026, 12, 20))
    assert prompt.startswith('Web search results for "openvino genai" (retrieved 2026-12-20):')
    assert "[1] T\n    https://u\n    S" in prompt
    assert prompt.endswith("Question: What is it?")


def test_sources_block_is_markdown_links():
    text = websearch.sources_markdown([Result("T", "https://u", "")], "Sources")
    assert text == "**Sources**\n\n1. [T](https://u)"


def test_model_written_query_is_cleaned():
    assert websearch.clean_query('<think>hmm</think>\n"best python tui libraries"\nextra', "q") == "best python tui libraries"
    assert websearch.clean_query("reasoning only</think>", "fallback question") == "fallback question"
    assert websearch.clean_query("Query: rust vs go", "q") == "rust vs go"
