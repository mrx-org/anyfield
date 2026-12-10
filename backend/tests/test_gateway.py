"""Calls to the gateway: token exchange at AuthKit for a user, nothing without one (but a dev API key)."""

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
