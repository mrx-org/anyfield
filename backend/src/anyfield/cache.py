"""Gateway answers, cached: fresh ones from memory, the last known one kept in a
KV (a Modal Dict) so that it outlives the container.

When an answer is older than `ttl_s`, the gateway is asked again. If that takes
longer than `wait_s` (the gateway starting from zero, say), the last known answer
is returned right away, marked stale, and the call goes on in the background;
the next call gets its result. A client sees how fresh an answer is and asks for
a fresh one through the tool call's `_meta` (`FreshnessMiddleware`), so the tools
themselves keep their arguments and results.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

import mcp.types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult

from .calllog import KV
from .calllog import _meta as _request_meta

log = logging.getLogger(__name__)

Call = Callable[[str, dict[str, Any]], Awaitable[Any]]

# `_meta` of a tool call: ask the gateway, whatever the cache holds
REFRESH_META = "anyfield/refresh"
# `_meta` of a result: {"fetched_at": seconds since the epoch, "stale": bool}
FRESHNESS_META = "anyfield/freshness"
# How long a call waits for the gateway before it takes the last known answer
WAIT_S = 1.5
MAX_CACHED = 2000

_refresh: ContextVar[bool] = ContextVar("anyfield_refresh", default=False)
_freshness: ContextVar[dict[str, Any] | None] = ContextVar("anyfield_freshness", default=None)


def _note(fetched_at: float, stale: bool) -> None:
    """Tell the current tool call how fresh the answer it used is (the oldest counts)."""
    f = _freshness.get()
    if f is None:
        return
    f["fetched_at"] = min(f.get("fetched_at", fetched_at), fetched_at)
    f["stale"] = f.get("stale", False) or stale


class Cached:
    """Gateway answers cached for `ttl_s`, concurrent identical calls merged.
    With a `store`, the last known answer is kept there and, once older than
    `ttl_s`, still returned when the gateway takes longer than `wait_s`.
    Without a gateway every call raises `unavailable`, unless something is known."""

    unavailable: type[Exception] = ValueError

    def __init__(
        self,
        call: Call | None,
        ttl_s: float,
        store: KV | None = None,
        wait_s: float = WAIT_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._call = call
        self.ttl_s = ttl_s
        self.wait_s = wait_s
        self._store = store
        self._clock = clock
        # key -> (fetched at, answer)
        self._cache: dict[str, tuple[float, Any]] = {}
        self._pending: dict[str, asyncio.Task] = {}

    async def _known(self, key: str) -> tuple[float, Any] | None:
        hit = self._cache.get(key)
        if hit is None and self._store is not None:
            try:
                stored = await self._store.get(f"g:{key}")
            except Exception:
                log.warning("gateway cache: reading failed", exc_info=True)
                stored = None
            if isinstance(stored, dict) and "t" in stored:
                hit = (float(stored["t"]), stored.get("v"))
                self._remember(key, hit)
        return hit

    def _remember(self, key: str, hit: tuple[float, Any]) -> None:
        if len(self._cache) >= MAX_CACHED:
            self._cache.clear()
        self._cache[key] = hit

    async def _fetch(self, key: str, tool: str, arguments: dict[str, Any]) -> tuple[float, Any]:
        assert self._call is not None
        try:
            value = await self._call(tool, arguments)
            hit = (self._clock(), value)
            self._remember(key, hit)
            if self._store is not None:
                try:
                    await self._store.put(f"g:{key}", {"t": hit[0], "v": value})
                except Exception:
                    log.warning("gateway cache: writing failed", exc_info=True)
            return hit
        finally:
            self._pending.pop(key, None)

    async def _cached(self, tool: str, arguments: dict[str, Any]) -> Any:
        key = json.dumps([tool, arguments], sort_keys=True)
        refresh = _refresh.get()
        hit = await self._known(key)
        if hit is not None and not refresh and self._clock() - hit[0] < self.ttl_s:
            _note(hit[0], False)
            return hit[1]
        if self._call is None:
            if hit is not None and not refresh:
                _note(hit[0], True)
                return hit[1]
            raise self.unavailable("The MRX gateway is not available on this server.")

        task = self._pending.get(key)
        if task is None:
            task = asyncio.ensure_future(self._fetch(key, tool, arguments))
            # A call nobody waits for any more must not report its error as unhandled
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            self._pending[key] = task
        if hit is not None and not refresh and self._store is not None:
            done, _ = await asyncio.wait({task}, timeout=self.wait_s)
            if not done or task.cancelled() or task.exception() is not None:
                # Too slow (or failed): what is known, the fresh answer comes later
                _note(hit[0], True)
                return hit[1]
        # shield: a caller that gives up does not cancel the call for the others
        fetched_at, value = await asyncio.shield(task)
        _note(fetched_at, False)
        return value


class FreshnessMiddleware(Middleware):
    """`_meta["anyfield/refresh"]` in a tool call: ask the gateway, whatever is
    cached. Results that used cached gateway answers get `_meta["anyfield/freshness"]`:
    when the oldest was fetched and whether it is stale (a newer one is on its way)."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        meta = _request_meta(context)
        freshness: dict[str, Any] = {}
        t1 = _freshness.set(freshness)
        t2 = _refresh.set(bool(meta.get(REFRESH_META)))
        try:
            result = await call_next(context)
        finally:
            _freshness.reset(t1)
            _refresh.reset(t2)
        if freshness and not result.is_error:
            result.meta = {**(result.meta or {}), FRESHNESS_META: freshness}
        return result
