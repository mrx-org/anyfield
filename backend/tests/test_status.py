"""The gateway's status: from Modal's container count and anyfield's waiting calls."""

import asyncio

from fastmcp import Client

from anyfield import status as status_mod
from anyfield.server import build
from anyfield.status import GatewayStatus
from anyfield.store import MemoryStore


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def stats(runners, backlog=0):
    async def get():
        return {"runners": runners, "backlog": backlog}

    return get


async def test_state_from_the_container_count(monkeypatch):
    woken = []
    monkeypatch.setattr(GatewayStatus, "wake", lambda self: woken.append(1))
    assert (await GatewayStatus("https://gw", stats(1)).get())["gateway"] == "running"
    assert (await GatewayStatus("https://gw", stats(0, backlog=1)).get())["gateway"] == "starting"
    assert (await GatewayStatus("https://gw", stats(0)).get())["gateway"] == "idle"
    # An idle gateway is woken up
    assert woken == [1]


async def test_a_call_waiting_without_an_answer_means_starting(monkeypatch):
    monkeypatch.setattr(GatewayStatus, "wake", lambda self: None)
    clock = Clock()
    s = GatewayStatus("https://gw", stats(1), clock=clock)
    gate = asyncio.Event()

    async def gateway(name, arguments):
        await gate.wait()
        return {}

    call = asyncio.ensure_future(s.track(gateway)("t", {}))
    await asyncio.sleep(0)
    assert (await s.get())["gateway"] == "running"
    clock.t += 3
    assert (await s.get()) == {"gateway": "starting", "runners": 1, "waiting_calls": 1}
    gate.set()
    await call
    assert (await s.get())["gateway"] == "running"


async def test_a_slow_call_to_a_gateway_that_answered_recently_is_not_starting(monkeypatch):
    monkeypatch.setattr(GatewayStatus, "wake", lambda self: None)
    clock = Clock()
    s = GatewayStatus("https://gw", stats(1), clock=clock)

    async def fast(name, arguments):
        return {}

    await s.track(fast)("t", {})
    gate = asyncio.Event()

    async def slow(name, arguments):
        await gate.wait()
        return {}

    call = asyncio.ensure_future(s.track(slow)("t", {}))
    await asyncio.sleep(0)
    clock.t += 3
    assert (await s.get())["gateway"] == "running"
    gate.set()
    await call


async def test_without_modal_recent_answers_tell(monkeypatch):
    monkeypatch.setattr(GatewayStatus, "wake", lambda self: None)
    clock = Clock()
    s = GatewayStatus(None, stats=None, clock=clock)
    assert (await s.get())["gateway"] == "unknown"

    async def gateway(name, arguments):
        return {}

    await s.track(gateway)("t", {})
    assert (await s.get())["gateway"] == "running"
    clock.t += status_mod.IDLE_S + 1
    assert (await s.get())["gateway"] == "unknown"


async def test_wake_up_at_most_once_a_minute(monkeypatch):
    pings = []

    async def ping(self):
        pings.append(1)

    monkeypatch.setattr(GatewayStatus, "_ping", ping)
    clock = Clock()
    s = GatewayStatus("https://gw", stats(0), clock=clock)
    await s.get()
    await s.get()
    clock.t += status_mod.WAKE_EVERY_S
    await s.get()
    await asyncio.sleep(0)
    assert pings == [1, 1]


async def test_the_tool(as_user):
    as_user("alice")
    mcp = build(MemoryStore(), "https://anyfield.test", gateway_status=GatewayStatus(None, stats=None))
    async with Client(mcp) as c:
        r = await c.call_tool("get_server_status", {})
    assert r.structured_content == {"gateway": "unknown", "waiting_calls": 0}
