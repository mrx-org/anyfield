"""Calls to the MRX gateway's tools, as the user who triggered them.

A logged-in user's token has anyfield as audience and must not be passed on.
It is exchanged at AuthKit for a gateway token of the same user (RFC 8693,
`act.sub` = anyfield's client id) and cached until shortly before it expires.
Without a login there is no gateway call: the gateway knows no anonymous user.
Only the local test server may set a personal API key (`MRX_GATEWAY_KEY`) that
every call goes out with. See `docs/security.md` in the mcp-gateway, section
"anyfield".

A call reuses the connection of the last call with the same gateway token
(`_Connection`): connect, TLS and the MCP handshake (initialize, initialized)
happen once per token, not per call. A connection nobody used for
`IDLE_CLOSE` seconds is closed; one whose call failed is dropped.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import time
from typing import Any

import httpx
from fastmcp import Client
from fastmcp.client.progress import ProgressHandler
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token

# The gateway's public URL (Cloudflare worker in front of Modal). `<GATEWAY_URL>/mcp`
# is also the resource (token audience) of exchanged tokens.
GATEWAY_URL = "https://mcp.anyfield.net"
TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"

# An exchanged token is replaced this long before it expires (AuthKit: 5 min)
EXPIRY_MARGIN = 30  # seconds
MAX_CACHED = 1000
# A connection to the gateway nobody used for this long is closed
IDLE_CLOSE = 60.0  # seconds


class _Connection:
    """An MCP connection to the gateway with one token, shared by the calls
    that use it at the same time. Connected once, in a task of its own, so a
    caller that gives up does not cancel the others' connect."""

    def __init__(self, url: str, token: str) -> None:
        self.client = Client(url, auth=token)
        self.loop = asyncio.get_running_loop()
        self.ready = asyncio.ensure_future(self.client.__aenter__())
        self.active = 0
        self.last = time.monotonic()

    @property
    def broken(self) -> bool:
        """Its connect failed or its session ended (the gateway went away)."""
        if not self.ready.done():
            return False
        if self.ready.cancelled() or self.ready.exception() is not None:
            return True
        task = self.client._session_state.session_task
        return task is None or task.done()

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            if not self.ready.done():
                self.ready.cancel()
            await self.client.close()


class GatewayClient:
    def __init__(
        self,
        url: str,
        api_key: str | None = None,
        *,
        authkit_domain: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.authkit_domain = authkit_domain.rstrip("/") if authkit_domain else None
        self.client_id = client_id
        self.client_secret = client_secret
        self.http = http
        # sha256 of the user's token -> (gateway token, monotonic expiry)
        self._tokens: dict[str, tuple[str, float]] = {}
        # gateway token -> its open connection
        self._connections: dict[str, _Connection] = {}
        self._closing: set[asyncio.Task[None]] = set()

    @classmethod
    def from_env(cls) -> GatewayClient | None:
        """From the Modal secret `workos-anyfield` (token exchange) or, on the
        local test server, a personal API key in `MRX_GATEWAY_KEY`; `None`
        with neither."""
        api_key = os.environ.get("MRX_GATEWAY_KEY") or None
        client = cls(
            os.environ.get("MRX_GATEWAY_URL", GATEWAY_URL),
            api_key,
            authkit_domain=os.environ.get("WORKOS_AUTHKIT_DOMAIN"),
            client_id=os.environ.get("WORKOS_CLIENT_ID"),
            client_secret=os.environ.get("WORKOS_CLIENT_SECRET"),
        )
        return client if api_key or client.exchanges else None

    @property
    def exchanges(self) -> bool:
        """Whether a user's token can be exchanged (the WorkOS client is set)."""
        return bool(self.authkit_domain and self.client_id and self.client_secret)

    async def token(self, user_token: str | None = None) -> str:
        """The bearer token for the gateway: the exchanged token of the user
        whose token this is, else the API key. Without either, a `ToolError`:
        the gateway needs a login."""
        if user_token is None or not self.exchanges:
            if self.api_key:
                return self.api_key
            raise ToolError("Log in to anyfield to use the MRX gateway (phantoms, sequences, files).")
        key = hashlib.sha256(user_token.encode()).hexdigest()
        now = time.monotonic()
        cached = self._tokens.get(key)
        if cached is not None and cached[1] > now:
            return cached[0]

        response = await self._post(
            f"{self.authkit_domain}/oauth2/token",
            data={
                "grant_type": TOKEN_EXCHANGE,
                "subject_token": user_token,
                "subject_token_type": ACCESS_TOKEN_TYPE,
                "resource": f"{self.url}/mcp",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
        )
        if response.status_code != 200:
            raise ToolError(f"Token exchange for the MRX gateway failed ({response.status_code}).")
        body = response.json()

        if len(self._tokens) >= MAX_CACHED:
            self._tokens = {k: v for k, v in self._tokens.items() if v[1] > now}
            if len(self._tokens) >= MAX_CACHED:
                self._tokens.clear()
        expires_in = int(body.get("expires_in", 300))
        self._tokens[key] = (body["access_token"], now + max(expires_in - EXPIRY_MARGIN, 0))
        return body["access_token"]

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        progress: ProgressHandler | None = None,
        *,
        images: bool = False,
    ) -> Any:
        """Call a gateway tool for the caller of the current request (see
        `token`). Returns the tool's structured result (or its text parsed as
        JSON); raises `ToolError` if it failed. `progress` gets the tool's progress
        notifications; `images`: see `answer_of`."""
        return await self.call_tool_with(await self.current_token(), name, arguments, progress, images=images)

    async def current_token(self) -> str:
        """The gateway token for the caller of the current request (see `token`)."""
        access = get_access_token()
        return await self.token(access.token if access is not None else None)

    async def call_tool_with(
        self,
        token: str,
        name: str,
        arguments: dict[str, Any] | None = None,
        progress: ProgressHandler | None = None,
        *,
        images: bool = False,
    ) -> Any:
        """As `call_tool`, with a gateway token got before (e.g. in another container)."""
        connection = self._connection(token)
        connection.active += 1
        try:
            await asyncio.shield(connection.ready)
            result = await connection.client.call_tool(
                name, arguments or {}, raise_on_error=False, progress_handler=progress
            )
        except BaseException:
            # The next call connects afresh rather than trying this one again
            self._forget(token, connection)
            raise
        finally:
            connection.active -= 1
            connection.last = time.monotonic()
            if connection.active == 0 and self._connections.get(token) is not connection:
                self._close(connection)
        return answer_of(name, result.content, result.structured_content, result.is_error, images)

    def _connection(self, token: str) -> _Connection:
        """The open connection for `token`, else a new one. Closes the ones
        nobody used for `IDLE_CLOSE` seconds."""
        loop = asyncio.get_running_loop()
        now = time.monotonic()
        for key, c in list(self._connections.items()):
            if c.loop is not loop:
                # Of an event loop that is gone (tests): nothing to close it on
                del self._connections[key]
            elif c.active == 0 and (c.broken or now - c.last > IDLE_CLOSE):
                self._forget(key, c)
                self._close(c)
        connection = self._connections.get(token)
        if connection is None or connection.broken:
            if connection is not None:
                # Its calls close it when they are done
                self._forget(token, connection)
                if connection.active == 0:
                    self._close(connection)
            connection = self._connections[token] = _Connection(f"{self.url}/mcp", token)
        return connection

    def _forget(self, token: str, connection: _Connection) -> None:
        if self._connections.get(token) is connection:
            del self._connections[token]

    def _close(self, connection: _Connection) -> None:
        """Close `connection` in the background."""
        task = asyncio.ensure_future(connection.close())
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    async def aclose(self) -> None:
        """Close every connection (at the end of a job)."""
        connections, self._connections = list(self._connections.values()), {}
        await asyncio.gather(*(c.close() for c in connections))
        await asyncio.gather(*self._closing)

    async def _post(self, url: str, **kwargs: Any) -> httpx.Response:
        if self.http is not None:
            return await self.http.post(url, **kwargs)
        async with httpx.AsyncClient(timeout=30) as http:
            return await http.post(url, **kwargs)


def answer_of(name: str, content: list[Any], structured: Any, is_error: bool, images: bool = False) -> Any:
    """A gateway tool's answer: its structured result, else its text parsed as JSON (or
    the text). A structured result that is an object also gets the resource links of
    the content as `resource_links` ([{uri, name}]), which it may not name itself (e.g.
    bifti_get_phantom: the archive is a link, the structured result only its grid).
    With `images` it also gets the content's images, as data: URLs under `images` (left
    out otherwise: they are large, and most callers only need the links).
    Raises `ToolError` if the tool failed."""
    text = "\n".join(c.text for c in content if isinstance(getattr(c, "text", None), str))
    if is_error:
        raise ToolError(f"MRX gateway, {name}: {text or 'failed'}")
    if structured is not None:
        links = [
            {"uri": str(c.uri), "name": c.name}
            for c in content
            if getattr(c, "type", None) == "resource_link"
        ]
        if links and isinstance(structured, dict) and "resource_links" not in structured:
            structured = {**structured, "resource_links": links}
        if images and isinstance(structured, dict):
            shown = [
                f"data:{c.mime_type};base64,{c.data}" for c in content if getattr(c, "type", None) == "image"
            ]
            if shown:
                structured = {**structured, "images": shown}
        return structured
    try:
        return json.loads(text)
    except ValueError:
        return text
