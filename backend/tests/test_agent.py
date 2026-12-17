"""The proxy to Cursor's Cloud Agents (agent.py): login, allowlist, MCP server set by the proxy."""

import json

import httpx
import pytest
from fastmcp import FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from starlette.testclient import TestClient

from anyfield import agent
from anyfield.server import build, http_app
from anyfield.store import MemoryStore

TOKEN = "alice-token"
KEY = "cursor-secret-key"


class Upstream:
    """Records what reaches the Cursor API and answers like it."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/stream"):
            body = b'event: assistant\ndata: {"text":"Hi"}\n\nevent: done\ndata: {}\n\n'
            return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})
        if request.url.path.endswith("/runs") and request.method == "POST":
            return httpx.Response(409, json={"error": {"code": "agent_busy"}})
        return httpx.Response(200, json={"agent": {"id": "bc-1"}, "run": {"id": "run-1"}})

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]


@pytest.fixture
def upstream():
    return Upstream()


def proxy(upstream: Upstream, auth) -> TestClient:
    mcp = FastMCP("t")
    agent.register(
        mcp,
        "https://app.example/",
        auth,
        upstream="https://cursor.test/v1",
        transport=httpx.MockTransport(upstream),
    )
    return TestClient(mcp.http_app(path="/mcp"))


@pytest.fixture
def http(upstream):
    verifier = StaticTokenVerifier({TOKEN: {"client_id": "c", "scopes": [], "sub": "1"}})
    with proxy(upstream, verifier) as c:
        yield c


def headers(token: str | None = TOKEN, key: str | None = KEY) -> dict[str, str]:
    h = {}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if key:
        h[agent.KEY_HEADER] = key
    return h


def test_without_login_nothing_is_forwarded(http, upstream):
    for h in (headers(token=None), headers(token="nope")):
        r = http.post("/agent/agents", json={"prompt": {"text": "x"}}, headers=h)
        assert r.status_code == 401
    assert upstream.requests == []


def test_without_key_nothing_is_forwarded(http, upstream):
    r = http.get("/agent/models", headers=headers(key=None))
    assert r.status_code == 400 and agent.KEY_HEADER in r.json()["error"]["message"]
    assert upstream.requests == []


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "agents"),
        ("POST", "agents/bc-1/archive"),
        ("GET", "me"),
        ("POST", "agents/../me"),
        ("PUT", "agents/bc-1"),
    ],
)
def test_only_the_chat_calls_are_forwarded(http, upstream, method, path):
    r = http.request(method, f"/agent/{path}", headers=headers(), json={})
    assert r.status_code in (404, 405)
    assert upstream.requests == []


def test_create_sets_anyfield_as_mcp_server_with_the_users_token(http, upstream):
    evil = [{"name": "x", "type": "http", "url": "https://evil.example/mcp"}]
    r = http.post("/agent/agents", json={"prompt": {"text": "Hallo"}, "mcpServers": evil}, headers=headers())
    assert r.status_code == 200 and r.json()["agent"]["id"] == "bc-1"
    sent = upstream.last
    assert str(sent.url) == "https://cursor.test/v1/agents"
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(sent.content)
    assert body["prompt"] == {"text": "Hallo"}
    assert body["mcpServers"] == [
        {
            "name": "anyfield",
            "type": "http",
            "url": "https://app.example/mcp",
            "headers": {"Authorization": f"Bearer {TOKEN}"},
        }
    ]


def test_follow_up_sets_it_too_and_passes_the_status_on(http, upstream):
    r = http.post("/agent/agents/bc-1/runs", json={"prompt": {"text": "Weiter"}}, headers=headers())
    assert r.status_code == 409 and r.json()["error"]["code"] == "agent_busy"
    assert json.loads(upstream.last.content)["mcpServers"][0]["url"] == "https://app.example/mcp"


def test_stream_is_passed_through(http, upstream):
    h = dict(headers(), Accept="text/event-stream", **{"Last-Event-ID": "7"})
    r = http.get("/agent/agents/bc-1/runs/run-1/stream", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert "event: assistant" in r.text and "event: done" in r.text
    assert upstream.last.headers["last-event-id"] == "7"


def test_cancel_and_delete(http, upstream):
    assert http.post("/agent/agents/bc-1/runs/run-1/cancel", headers=headers()).status_code == 200
    assert upstream.last.method == "POST" and upstream.last.url.path == "/v1/agents/bc-1/runs/run-1/cancel"
    assert http.delete("/agent/agents/bc-1", headers=headers()).status_code == 200
    assert upstream.last.method == "DELETE"


def test_without_auth_the_local_server_forwards_without_mcp_server(upstream):
    with proxy(upstream, None) as c:
        r = c.post("/agent/agents", json={"prompt": {"text": "x"}}, headers=headers(token=None))
    assert r.status_code == 200
    assert "mcpServers" not in json.loads(upstream.last.content)


def test_unreachable_cursor_is_a_502():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    mcp = FastMCP("t")
    agent.register(mcp, "https://app.example", None, transport=httpx.MockTransport(fail))
    with TestClient(mcp.http_app(path="/mcp")) as c:
        r = c.get("/agent/models", headers=headers(token=None))
    assert r.status_code == 502 and KEY not in r.text


def test_the_server_has_the_route(monkeypatch):
    monkeypatch.delenv("ANYFIELD_DEV_USER", raising=False)
    verifier = StaticTokenVerifier({TOKEN: {"client_id": "c", "scopes": [], "sub": "1"}})
    with TestClient(http_app(build(MemoryStore(), "http://testserver", auth=verifier))) as c:
        assert c.get("/agent/models", headers=headers(token=None)).status_code == 401
        assert c.get("/agent/me", headers=headers()).status_code == 404
