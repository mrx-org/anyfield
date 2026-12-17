"""The AI chat in the web app: a thin proxy to Cursor's Cloud Agents API.

The browser cannot call `api.cursor.com` itself (CORS allows only Cursor's own
origins and localhost), so `/agent/...` forwards a few calls there. The user's
Cursor API key comes from the browser with every request (header `X-Cursor-Key`)
and is neither stored nor logged here.

Only a logged-in user may use the proxy (the same token check as `/mcp`), so it
is not open to anyone. On every new message (creating an agent, a follow-up run)
the proxy sets the agent's MCP servers itself: anyfield's `/mcp` with the user's
token from this very request, so the agent works in the user's sessions as the
user. AuthKit tokens live 5 minutes: a run that takes longer loses access to
anyfield for its later tool calls. A `mcpServers` sent by the client is dropped.

Without a login (the local test server) the proxy forwards without anyfield as
MCP server: the cloud agent could not reach a local server anyway.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from fastmcp import FastMCP
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from .auth import AuthProvider

CURSOR_API = "https://api.cursor.com/v1"
KEY_HEADER = "X-Cursor-Key"
MCP_NAME = "anyfield"

_ID = r"[A-Za-z0-9_-]+"
# (method, path below /v1) the proxy forwards; `inject`: anyfield is set as MCP server
ALLOWED: list[tuple[str, re.Pattern[str], bool]] = [
    ("GET", re.compile(r"models"), False),
    ("POST", re.compile(r"agents"), True),
    ("GET", re.compile(rf"agents/{_ID}"), False),
    ("DELETE", re.compile(rf"agents/{_ID}"), False),
    ("POST", re.compile(rf"agents/{_ID}/runs"), True),
    ("GET", re.compile(rf"agents/{_ID}/runs/{_ID}"), False),
    ("GET", re.compile(rf"agents/{_ID}/runs/{_ID}/stream"), False),
    ("POST", re.compile(rf"agents/{_ID}/runs/{_ID}/cancel"), False),
]


def _route(method: str, path: str) -> bool | None:
    """Whether to inject anyfield as MCP server; None: not forwarded."""
    for m, pattern, inject in ALLOWED:
        if m == method and pattern.fullmatch(path):
            return inject
    return None


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": {"message": message}}, status_code=status)


def register(
    mcp: FastMCP,
    base_url: str,
    auth: AuthProvider | None,
    *,
    upstream: str = CURSOR_API,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Route `/agent/{path}` to `upstream` (tests pass a mock `transport`)."""
    mcp_url = base_url.rstrip("/") + "/mcp"

    async def proxy(request: Request) -> Response:
        path = request.path_params["path"]
        inject = _route(request.method, path)
        if inject is None:
            return _error(404, f"Not forwarded: {request.method} /{path}")

        token = _bearer(request)
        if auth is not None and (token is None or await auth.verify_token(token) is None):
            return _error(401, "Login required.")
        key = request.headers.get(KEY_HEADER, "").strip()
        if not key:
            return _error(400, f"Cursor API key missing (header {KEY_HEADER}).")

        body: bytes | None = None
        if request.method == "POST":
            raw = await request.body()
            try:
                data: dict[str, Any] = json.loads(raw) if raw else {}
            except ValueError:
                return _error(400, "Body is not JSON.")
            if not isinstance(data, dict):
                return _error(400, "Body is not a JSON object.")
            if inject:
                data.pop("mcpServers", None)
                if auth is not None and token is not None:
                    data["mcpServers"] = [
                        {
                            "name": MCP_NAME,
                            "type": "http",
                            "url": mcp_url,
                            "headers": {"Authorization": f"Bearer {token}"},
                        }
                    ]
            body = json.dumps(data).encode()

        headers = {
            "Authorization": f"Bearer {key}",
            "Accept": request.headers.get("accept", "application/json"),
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        if last := request.headers.get("last-event-id"):
            headers["Last-Event-ID"] = last

        client = httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(30.0, read=None))
        upstream_request = client.build_request(
            request.method, f"{upstream}/{path}", params=request.query_params, headers=headers, content=body
        )
        try:
            answer = await client.send(upstream_request, stream=True)
        except httpx.HTTPError as e:
            await client.aclose()
            return _error(502, f"Cursor API not reachable: {type(e).__name__}")

        async def close() -> None:
            await answer.aclose()
            await client.aclose()

        passed = {
            k: v
            for k, v in answer.headers.items()
            if k.lower() in ("content-type", "retry-after", "cache-control")
        }
        return StreamingResponse(
            answer.aiter_bytes(),
            status_code=answer.status_code,
            headers=passed,
            background=BackgroundTask(close),
        )

    mcp.custom_route("/agent/{path:path}", methods=["GET", "POST", "DELETE"])(proxy)


def _bearer(request: Request) -> str | None:
    value = request.headers.get("authorization", "")
    scheme, _, token = value.partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None
