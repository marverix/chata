import httpx
import pytest

from chata.chat import web

PUBLIC = "93.184.216.34"


@pytest.fixture(autouse=True)
def no_dns(monkeypatch):
    """Names resolve without a network: a few point inside, the rest to a public address."""
    inside = {"localhost": "127.0.0.1", "router.local": "192.168.1.1", "v6.local": "::1", "sneaky.test": "10.0.0.5"}

    def resolve(host, port, **kwargs):
        literal = host if host[0].isdigit() or ":" in host else None
        return [(None, None, None, "", (inside.get(host) or literal or PUBLIC, port))]

    monkeypatch.setattr(web.socket, "getaddrinfo", resolve)


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.org/a", "http://localhost:8000/v1", "http://127.0.0.1/", "http://[::1]/",
    "http://router.local/", "http://v6.local/", "http://sneaky.test/", "http://169.254.1.1/", "https://me:pw@example.org/",
])
def test_blocked_addresses(url):
    with pytest.raises(web.WebError):
        web.check_url(url)


def test_public_address():
    web.check_url("https://example.org/page")


def test_only_known_addresses():
    allowed = web.Allowed(["https://pl.wikipedia.org/wiki/%C5%81%C3%B3d%C5%BA"])
    assert allowed.get("https://pl.wikipedia.org/wiki/Łódź#top") == "https://pl.wikipedia.org/wiki/%C5%81%C3%B3d%C5%BA"
    for url in ("https://pl.wikipedia.org/wiki/Łódź?secret=1", "https://evil.test/"):
        with pytest.raises(web.WebError):
            allowed.get(url)


def test_urls_in_a_message():
    assert web.urls_in("See https://a.test/x, and (https://b.test/y_(z)). Also http://c.test.") == [
        "https://a.test/x", "https://b.test/y_(z)", "http://c.test"]


def test_html_text_and_file_links():
    html = ("<html><head><title>Offer</title><script>var x</script></head><body><nav>menu</nav>"
            "<h1>Prices</h1><p>Flour <b>4</b> EUR</p><table><tr><td>a</td><td>b</td></tr></table>"
            "<a href='/files/list.pdf'>pdf</a><a href='/other'>page</a><footer>foot</footer></body></html>")
    text, links = web.html_text(html, "https://a.test/shop/")
    assert text == "Offer\n\nPrices\nFlour 4 EUR\na | b\npdfpage"
    assert links == ["https://a.test/files/list.pdf"]


def test_read_page_follows_redirects_but_not_inside():
    def handler(request):
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/end"})
        if request.url.path == "/out":
            return httpx.Response(302, headers={"location": "http://localhost/secret"})
        return httpx.Response(200, html="<p>Hello</p>")

    assert web.read_page("https://a.test/start", client(handler))[0] == "Hello"
    with pytest.raises(web.WebError, match="local network"):
        web.read_page("https://a.test/out", client(handler))


def test_read_text_document():
    handler = lambda _: httpx.Response(200, content="zażółć".encode(), headers={"content-type": "text/plain"})
    assert web.read_page("https://a.test/a.txt", client(handler))[0] == "zażółć"


def test_errors_and_limits():
    with pytest.raises(web.WebError, match="404"):
        web.read_page("https://a.test/", client(lambda _: httpx.Response(404)))
    big = lambda _: httpx.Response(200, content=b"a" * (web.MAX_PAGE_BYTES + 1), headers={"content-type": "text/html"})
    with pytest.raises(web.WebError, match="large"):
        web.read_page("https://a.test/", client(big))


def test_page_parts():
    text = "a" * web.PART_CHARS + "end"
    first = web.page_part("https://a.test", text, ["https://a.test/f.pdf"], 1)
    assert "part 1 of 2" in first and "part=2" in first and "f.pdf" not in first
    assert web.page_part("https://a.test", text, ["https://a.test/f.pdf"], 2).endswith("https://a.test/f.pdf")
    with pytest.raises(web.WebError):
        web.page_part("https://a.test", text, [], 3)


def test_download(tmp_path):
    web.download("https://a.test/a.bin", tmp_path / "a.bin", client(lambda _: httpx.Response(200, content=b"data")))
    assert (tmp_path / "a.bin").read_bytes() == b"data"
    assert not list(tmp_path.glob("*.part"))


def test_failed_download_leaves_nothing(tmp_path):
    with pytest.raises(web.WebError):
        web.download("https://a.test/a.bin", tmp_path / "a.bin", client(lambda _: httpx.Response(500)))
    assert not list(tmp_path.iterdir())


def test_stopped_download_leaves_nothing(tmp_path):
    handler = lambda _: httpx.Response(200, content=b"data")
    with pytest.raises(web.WebError, match="Stopped"):
        web.download("https://a.test/a.bin", tmp_path / "a.bin", client(handler), cancelled=lambda: True)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("url, name", [
    ("https://a.test/files/Cennik%202026.pdf?x=1", "Cennik 2026.pdf"), ("https://a.test/", "download"),
    ("https://a.test/..%2F..%2Fetc", "etc"), ("https://a.test/.hidden", "hidden"),
])
def test_file_name(url, name):
    assert web.file_name(url).endswith(name) and "/" not in web.file_name(url)


def test_definitions():
    assert [t["function"]["name"] for t in web.definitions(True, True)] == [web.OPEN, web.DOWNLOAD]
    assert web.definitions(False, False) == []
