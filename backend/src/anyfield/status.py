"""Whether the MRX gateway is up, for the UI's "gateway starting" notice.

Both anyfield and the gateway run on Modal and scale to zero. Modal tells how many
containers the gateway has (`num_total_runners`): none means its next call starts
one, which takes a while. A container that has not answered yet is starting, too:
anyfield sees that as a gateway call that has been waiting for a while when the
gateway has not answered for longer than it stays up idle. A slow call to a gateway
that answered recently is just slow. Asking for the status also wakes the gateway (at most once a minute),
so that it starts while the user is still looking at the page.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal

import httpx

from .cache import Call

log = logging.getLogger(__name__)

# The gateway's Modal app and function (mcp-gateway, src/mcp_gateway/__init__.py)
GATEWAY_APP = "mcp-gateway"
GATEWAY_FUNCTION = "func"
# A gateway call waiting this long, without an answer since, means it is starting
SLOW_S = 2.0
WAKE_EVERY_S = 60.0
# The gateway's idle time before it stops (its `scaledown_window`)
IDLE_S = 300.0

GatewayState = Literal["running", "starting", "idle", "unknown"]
Stats = Callable[[], Awaitable[dict[str, int] | None]]


async def modal_stats() -> dict[str, int] | None:
    """The gateway's containers from Modal; None where Modal cannot tell (local)."""
    try:
        import modal

        f = modal.Function.from_name(GATEWAY_APP, GATEWAY_FUNCTION)
        s = await f.get_current_stats.aio()
        return {"runners": s.num_total_runners, "backlog": s.backlog}
    except Exception:
        log.debug("gateway status: no stats from Modal", exc_info=True)
        return None


class GatewayStatus:
    """Tracks anyfield's gateway calls (`track`) and reports the gateway's state."""

    def __init__(
        self,
        gateway_url: str | None,
        stats: Stats | None = modal_stats,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.gateway_url = gateway_url.rstrip("/") if gateway_url else None
        self._stats = stats
        self._clock = clock
        self._pending: dict[int, float] = {}
        self._last_ok: float | None = None
        self._last_wake: float | None = None
        self._next = 0

    def track(self, call: Call) -> Call:
        """`call` (a gateway call), noting when calls start and answer."""

        async def wrapper(name: str, arguments: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self._next += 1
            n = self._next
            self._pending[n] = self._clock()
            try:
                result = await call(name, arguments or {}, **kwargs)
                self._last_ok = self._clock()
                return result
            finally:
                self._pending.pop(n, None)

        return wrapper

    def _waiting(self) -> bool:
        """A call has been waiting for SLOW_S, and the gateway has not answered for
        longer than it stays up when idle: it is starting, not just slow."""
        if not self._pending:
            return False
        now = self._clock()
        oldest = min(self._pending.values())
        asleep = self._last_ok is None or now - self._last_ok > IDLE_S
        return now - oldest >= SLOW_S and asleep

    async def get(self) -> dict[str, Any]:
        stats = await self._stats() if self._stats else None
        runners = stats["runners"] if stats else None
        state: GatewayState
        if self._waiting():
            state = "starting"
        elif runners is None:
            recent = self._last_ok is not None and self._clock() - self._last_ok < IDLE_S
            state = "running" if recent else "unknown"
        elif runners == 0:
            state = "starting" if stats and stats["backlog"] else "idle"
        else:
            state = "running"
        if state in ("idle", "unknown"):
            self.wake()
        return {
            "gateway": state,
            **({"runners": runners} if runners is not None else {}),
            "waiting_calls": len(self._pending),
        }

    def wake(self) -> None:
        """Start the gateway in the background (a plain request; at most once a minute)."""
        now = self._clock()
        if not self.gateway_url or (self._last_wake is not None and now - self._last_wake < WAKE_EVERY_S):
            return
        self._last_wake = now
        task = asyncio.ensure_future(self._ping())
        task.add_done_callback(lambda t: t.cancelled() or t.exception())

    async def _ping(self) -> None:
        try:
            async with httpx.AsyncClient(timeout=120) as http:
                await http.get(f"{self.gateway_url}/keys")
        except Exception:
            log.debug("gateway status: wake-up request failed", exc_info=True)
