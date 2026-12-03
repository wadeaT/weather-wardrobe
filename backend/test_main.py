"""Backend tests. Unsplash is mocked, so no real key or network is needed."""

import httpx
import pytest
from fastapi.testclient import TestClient

import main

PHOTO = {
    "id": "abc",
    "description": "Sunset over the river",
    "alt_description": "orange sky above a city river",
    "urls": {"regular": "https://images.unsplash.com/r", "small": "https://images.unsplash.com/s"},
    "links": {"html": "https://unsplash.com/photos/abc"},
    "color": "#aa5500",
    "width": 4000,
    "height": 3000,
    "user": {"name": "Jane Doe", "links": {"html": "https://unsplash.com/@jane"}},
}


def mock_unsplash(monkeypatch, handler):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(main.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "test-key")
    return TestClient(main.app)


def test_returns_cards_with_attribution(client, monkeypatch):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["query"] = request.url.params["query"]
        return httpx.Response(200, json={"total": 1, "total_pages": 1, "results": [PHOTO]})

    mock_unsplash(monkeypatch, handler)
    res = client.get("/api/images", params={"query": "black linen shirt"})

    assert res.status_code == 200
    card = res.json()["results"][0]
    assert seen == {"auth": "Client-ID test-key", "query": "black linen shirt"}
    assert card["title"] == "Sunset over the river"
    assert card["photographer"] == "Jane Doe"
    assert "utm_source=" in card["photographerUrl"] and "utm_medium=referral" in card["photoUrl"]
    assert "test-key" not in res.text  # key never leaks to the browser


def test_requires_query(client):
    assert client.get("/api/images").status_code == 422
    assert client.get("/api/images", params={"query": "   "}).status_code == 400


@pytest.mark.parametrize("value", [None, "your_unsplash_access_key_here"])
def test_missing_key(client, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("UNSPLASH_ACCESS_KEY")
    else:
        monkeypatch.setenv("UNSPLASH_ACCESS_KEY", value)
    res = client.get("/api/images", params={"query": "lisbon nature"})
    assert res.status_code == 500 and "UNSPLASH_ACCESS_KEY" in res.json()["detail"]


def test_rate_limited(client, monkeypatch):
    mock_unsplash(monkeypatch, lambda r: httpx.Response(403, text="Rate Limit Exceeded"))
    res = client.get("/api/images", params={"query": "lisbon nature"})
    assert res.status_code == 503 and "rate limit" in res.json()["detail"].lower()


def test_unsplash_unreachable(client, monkeypatch):
    def handler(request):
        raise httpx.ConnectError("down")

    mock_unsplash(monkeypatch, handler)
    res = client.get("/api/images", params={"query": "lisbon nature"})
    assert res.status_code == 502


def test_serves_frontend(client):
    res = client.get("/")
    assert res.status_code == 200 and "Weather Outfit Ideas" in res.text


def test_root_redirects_to_index_html(client):
    # On Vercel the CDN serves public/index.html at /index.html only, so / must redirect there.
    res = client.get("/", follow_redirects=False)
    assert res.status_code == 307 and res.headers["location"] == "/index.html"


def test_broadens_query_when_no_results(client, monkeypatch):
    queries = []

    def handler(request):
        q = request.url.params["query"]
        queries.append(q)
        hits = [PHOTO] if len(q.split()) <= 3 else []
        return httpx.Response(200, json={"total": len(hits), "total_pages": len(hits), "results": hits})

    mock_unsplash(monkeypatch, handler)
    body = client.get("/api/images", params={"query": "black minimal waterproof raincoat outfit"}).json()
    # Trimming keeps a clothing word: "outfit" is re-added when the trimmed words have none.
    assert queries == ["black minimal waterproof raincoat outfit", "black minimal waterproof raincoat",
                       "black minimal waterproof outfit", "black minimal outfit"]
    assert body["query"] == "black minimal outfit" and len(body["results"]) == 1


def test_later_pages_are_not_broadened(client, monkeypatch):
    queries = []

    def handler(request):
        queries.append(request.url.params["query"])
        return httpx.Response(200, json={"total": 0, "total_pages": 0, "results": []})

    mock_unsplash(monkeypatch, handler)
    client.get("/api/images", params={"query": "a b c d e outfit", "page": 2})
    assert queries == ["a b c d e outfit"]


def test_non_clothing_query_is_made_about_clothing(client, monkeypatch):
    queries = []

    def handler(request):
        queries.append(request.url.params["query"])
        return httpx.Response(200, json={"total": 1, "total_pages": 1, "results": [PHOTO]})

    mock_unsplash(monkeypatch, handler)
    body = client.get("/api/images", params={"query": "Orange"}).json()
    assert queries == ["orange outfit"] and body["query"] == "orange outfit"


def test_frontend_is_not_cached_stale(client):
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert client.get("/app.js").headers["cache-control"] == "no-cache"
