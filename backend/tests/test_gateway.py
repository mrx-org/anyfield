"""Calls to the gateway: token exchange at AuthKit for a user, nothing without one (but a dev API key)."""

import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastmcp.exceptions import ToolError

from anyfield.gateway import ACCESS_TOKEN_TYPE, GATEWAY_URL, TOKEN_EXCHANGE, GatewayClient, answer_of


def gateway(requests: list[httpx.Request], status: int = 200, **kwargs) -> GatewayClient:
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, json={"access_token": f"gw-{len(requests)}", "expires_in": 300})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    auth = {"authkit_domain": "https://auth.test/", "client_id": "client_1", "client_secret": "secret"}
    return GatewayClient("https://gateway.test/", http=http, **(auth | kwargs))


async def test_no_gateway_without_login():
    requests = []
    with pytest.raises(ToolError, match="Log in"):
        await gateway(requests).token(None)
    with pytest.raises(ToolError, match="Log in"):
        await gateway(requests, client_secret=None).token("alice")
    assert requests == []


async def test_a_dev_api_key_stands_for_everybody():
    requests = []
    assert await gateway(requests, api_key="mrx_dev").token(None) == "mrx_dev"
    assert await gateway(requests, api_key="mrx_dev", client_secret=None).token("alice") == "mrx_dev"
    assert requests == []


async def test_user_token_is_exchanged_once():
    requests = []
    client = gateway(requests)
    assert await client.token("alice") == "gw-1"
    assert await client.token("alice") == "gw-1"
    assert await client.token("bob") == "gw-2"
    assert len(requests) == 2

    request = requests[0]
    assert str(request.url) == "https://auth.test/oauth2/token"
    form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
    assert form == {
        "grant_type": TOKEN_EXCHANGE,
        "subject_token": "alice",
        "subject_token_type": ACCESS_TOKEN_TYPE,
        "resource": "https://gateway.test/mcp",
        "client_id": "client_1",
        "client_secret": "secret",
    }


def test_from_env_needs_a_key_or_the_workos_client(monkeypatch):
    for name in ("MRX_GATEWAY_KEY", "WORKOS_AUTHKIT_DOMAIN", "WORKOS_CLIENT_ID", "WORKOS_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    assert GatewayClient.from_env() is None
    monkeypatch.setenv("WORKOS_AUTHKIT_DOMAIN", "https://auth.test")
    monkeypatch.setenv("WORKOS_CLIENT_ID", "c")
    monkeypatch.setenv("WORKOS_CLIENT_SECRET", "s")
    client = GatewayClient.from_env()
    assert client is not None and client.api_key is None


def test_from_env_uses_public_gateway(monkeypatch):
    monkeypatch.setenv("MRX_GATEWAY_KEY", "mrx_dev")
    monkeypatch.delenv("MRX_GATEWAY_URL", raising=False)
    client = GatewayClient.from_env()
    assert client.url == GATEWAY_URL == "https://mcp.anyfield.net"


async def test_from_env_exchange_resource(monkeypatch):
    """Token exchange with resource https://mcp.anyfield.net/mcp."""
    requests = []
    monkeypatch.setenv("MRX_GATEWAY_KEY", "mrx_dev")
    monkeypatch.delenv("MRX_GATEWAY_URL", raising=False)
    client = GatewayClient.from_env()
    client.authkit_domain, client.client_id, client.client_secret = "https://auth.test", "c", "s"
    client.http = gateway(requests).http
    await client.token("alice")
    form = {k: v[0] for k, v in parse_qs(requests[0].content.decode()).items()}
    assert form["resource"] == "https://mcp.anyfield.net/mcp"


async def test_refused_exchange_is_a_tool_error():
    with pytest.raises(ToolError, match="Token exchange"):
        await gateway([], status=400).token("alice")


def test_answer_keeps_resource_links_of_structured_results():
    link = SimpleNamespace(type="resource_link", uri="https://gw.test/files/abc", name="phantom.zip")
    text = SimpleNamespace(type="text", text="Phantom cached as abc")
    r = answer_of("bifti_get_phantom", [text, link], {"coarsening": 2}, False)
    assert r == {
        "coarsening": 2,
        "resource_links": [{"uri": "https://gw.test/files/abc", "name": "phantom.zip"}],
    }
    # Without structured content: the text, as JSON if it is
    assert answer_of("t", [text, link], None, False) == "Phantom cached as abc"
    assert answer_of("t", [SimpleNamespace(type="text", text='{"a": 1}')], None, False) == {"a": 1}
    with pytest.raises(ToolError, match="t: broken"):
        answer_of("t", [SimpleNamespace(type="text", text="broken")], None, True)


def test_answer_gives_images_only_when_asked():
    image = SimpleNamespace(type="image", data="aGk=", mime_type="image/png")
    structured = {"path": "a.png"}
    assert answer_of("knowledge_read", [image], structured, False) == structured
    r = answer_of("knowledge_read", [image], structured, False, images=True)
    assert r == {"path": "a.png", "images": ["data:image/png;base64,aGk="]}


class Gateway:
    """An in-memory gateway, and every MCP client anyfield opens to it."""

    def __init__(self) -> None:
        from fastmcp import Client, FastMCP

        server = FastMCP("gateway")
        self.running = 0
        self.most = 0

        @server.tool
        async def echo(text: str) -> dict:
            self.running += 1
            self.most = max(self.most, self.running)
            await asyncio.sleep(0.01)
            self.running -= 1
            return {"text": text}

        @server.tool
        def fail() -> str:
            raise ValueError("no")

        self.clients: list[tuple[str, Client]] = []

        def connect(url: str, auth: str) -> Client:
            client = Client(server)
            self.clients.append((auth, client))
            return client

        self.connect = connect


@pytest.fixture
def gw(monkeypatch):
    from anyfield import gateway as gateway_module

    fake = Gateway()
    monkeypatch.setattr(gateway_module, "Client", fake.connect)
    return fake


async def test_calls_with_one_token_share_one_connection(gw):
    client = GatewayClient("https://gateway.test")
    assert await client.call_tool_with("t1", "echo", {"text": "a"}) == {"text": "a"}
    assert await client.call_tool_with("t1", "echo", {"text": "b"}) == {"text": "b"}
    answers = await asyncio.gather(*(client.call_tool_with("t1", "echo", {"text": str(i)}) for i in range(5)))
    assert [a["text"] for a in answers] == ["0", "1", "2", "3", "4"]
    assert gw.most > 1  # at the same time, over the one connection
    await client.call_tool_with("t2", "echo", {"text": "c"})
    assert [token for token, _ in gw.clients] == ["t1", "t2"]
    await client.aclose()
    assert not any(c.is_connected() for _, c in gw.clients)


async def test_a_failed_tool_keeps_the_connection(gw):
    client = GatewayClient("https://gateway.test")
    with pytest.raises(ToolError, match="fail"):
        await client.call_tool_with("t1", "fail")
    await client.call_tool_with("t1", "echo", {"text": "a"})
    assert len(gw.clients) == 1
    await client.aclose()


async def test_a_broken_or_idle_connection_is_replaced(gw, monkeypatch):
    from anyfield import gateway as gateway_module

    client = GatewayClient("https://gateway.test")
    await client.call_tool_with("t1", "echo", {"text": "a"})
    await gw.clients[0][1].close()  # the gateway went away
    await client.call_tool_with("t1", "echo", {"text": "b"})
    assert len(gw.clients) == 2

    monkeypatch.setattr(gateway_module, "IDLE_CLOSE", 0.0)
    await asyncio.sleep(0.001)
    await client.call_tool_with("t2", "echo", {"text": "c"})
    await asyncio.sleep(0.05)
    assert not gw.clients[1][1].is_connected()  # t1's, idle: closed
    await client.call_tool_with("t1", "echo", {"text": "d"})
    assert len(gw.clients) == 4
    await client.aclose()
