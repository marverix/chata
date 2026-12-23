import json
from datetime import date

import httpx
import pytest

from chata.chat import websearch
from chata.chat.websearch import Result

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


def test_langsearch_request_and_results():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["method"] = request.method
        seen["body"] = json.loads(request.content)
        body = {"code": 200, "data": {"webPages": {"value": [
            {"name": "A  b", "url": "https://a.example", "snippet": "d\n e"},
            {"name": "T", "url": "https://t.example", "snippet": None, "text": "full text"},
            {"name": "H", "url": "https://h.example", "highlights": ["x", "y"]},
            {"name": "no url"},
        ]}}}
        return httpx.Response(200, json=body)

    found = websearch.search("llm", websearch.LANGSEARCH, "secret", client=client(handler))
    assert found == [Result("A b", "https://a.example", "d e"), Result("T", "https://t.example", "full text"),
                     Result("H", "https://h.example", "x y")]
    assert seen["auth"] == "Bearer secret" and seen["method"] == "POST"
    assert seen["body"]["query"] == "llm" and seen["body"]["count"] == 8


def test_langsearch_empty_and_long_results():
    empty = client(lambda r: httpx.Response(200, json={"data": {"webPages": {"value": []}}}))
    assert websearch.search("x", websearch.LANGSEARCH, "k", client=empty) == []
    odd = client(lambda r: httpx.Response(200, json={"code": 200, "data": None}))
    assert websearch.search("x", websearch.LANGSEARCH, "k", client=odd) == []
    long = client(lambda r: httpx.Response(200, json={"data": {"webPages": {"value": [
        {"name": "n", "url": "https://l.example", "snippet": "w " * 2000}]}}}))
    assert len(websearch.search("x", websearch.LANGSEARCH, "k", client=long)[0].snippet) <= 700


def test_langsearch_errors_are_readable():
    with pytest.raises(websearch.SearchError, match="API key"):
        websearch.search("x", websearch.LANGSEARCH, "", client=client(lambda r: httpx.Response(200)))
    with pytest.raises(websearch.SearchError, match="rejected"):
        websearch.search("x", websearch.LANGSEARCH, "bad", client=client(lambda r: httpx.Response(401)))
    limited = client(lambda r: httpx.Response(429, json={"message": "Daily allowance used up."}))
    with pytest.raises(websearch.SearchError, match="limit reached. Daily allowance used up."):
        websearch.search("x", websearch.LANGSEARCH, "k", client=limited)
    with pytest.raises(websearch.SearchError, match="limit reached"):
        websearch.search("x", websearch.LANGSEARCH, "k", client=client(lambda r: httpx.Response(429, text="no json")))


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


def test_langsearch_is_usable_only_with_a_key():
    assert websearch.usable(websearch.WIKIPEDIA, "")
    assert not websearch.usable(websearch.LANGSEARCH, "")
    assert not websearch.usable(websearch.LANGSEARCH, "   ")
    assert websearch.usable(websearch.LANGSEARCH, "key")
    assert not websearch.usable("brave", "key")


def test_each_engine_has_its_own_tool_and_it_maps_back():
    wiki, web = websearch.tool(websearch.WIKIPEDIA), websearch.tool(websearch.LANGSEARCH)
    assert wiki["function"]["name"] != web["function"]["name"]
    assert wiki["function"]["parameters"]["required"] == ["query"]
    assert websearch.engine_for_tool(wiki["function"]["name"]) == websearch.WIKIPEDIA
    assert websearch.engine_for_tool(web["function"]["name"]) == websearch.LANGSEARCH
    assert websearch.engine_for_tool("rm_rf") is None
    assert "encyclopedic" in wiki["function"]["description"] and "today is" in web["function"]["description"]


def test_tool_query_parsing():
    assert websearch.tool_query('{"query": " weather in Lodz "}') == "weather in Lodz"
    assert websearch.tool_query({"query": "x"}) == "x"
    assert websearch.tool_query("not json") == ""
    assert websearch.tool_query('{"q": 1}') == ""


def test_tool_result_keeps_the_shared_numbers():
    text = websearch.tool_result([(3, websearch.Result("T", "https://a.example", "snippet"))])
    assert text.startswith("[3] T") and "https://a.example" in text
    assert websearch.tool_result([]) == "No results."
