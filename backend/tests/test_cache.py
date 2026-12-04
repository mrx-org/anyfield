"""The gateway cache: fresh answers from memory, the last known one from the store
while the gateway is slow, and freshness and refresh through `_meta`."""

import asyncio

import pytest
from fastmcp import Client

from anyfield.cache import FRESHNESS_META, REFRESH_META, Cached
from anyfield.calllog import MemoryKV
from anyfield.phantoms import Catalog
from anyfield.server import build
from anyfield.store import MemoryStore


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class Gateway:
    """Answers with a counter; `gate` holds the answers back (a gateway starting)."""

    def __init__(self) -> None:
        self.n = 0
        self.gate: asyncio.Event | None = None
        self.fail = False

    async def __call__(self, tool, arguments):
        if self.gate is not None:
            await self.gate.wait()
        if self.fail:
            raise RuntimeError("down")
        self.n += 1
        return {"collections": [{"name": f"c{self.n}"}]}


def cached(gw, store=None, clock=None, ttl=60.0):
    return Cached(gw, ttl, store=store, wait_s=0.01, clock=clock or Clock())


async def test_fresh_answers_come_from_memory():
    gw = Gateway()
    c = cached(gw)
    assert await c._cached("t", {}) == await c._cached("t", {})
    assert gw.n == 1


async def test_a_slow_gateway_gets_the_last_known_answer_and_updates_it_later():
    gw, clock, store = Gateway(), Clock(), MemoryKV()
    c = cached(gw, store, clock)
    first = await c._cached("t", {})
    clock.t += 120  # older than ttl
    gw.gate = asyncio.Event()
    assert await c._cached("t", {}) == first
    gw.gate.set()
    await asyncio.sleep(0.05)
    assert await c._cached("t", {}) != first


async def test_the_last_known_answer_outlives_the_container():
    gw, clock, store = Gateway(), Clock(), MemoryKV()
    first = await cached(gw, store, clock)._cached("t", {})
    # A new container: nothing in memory, the gateway down
    clock.t += 3600
    gw.fail = True
    assert await cached(gw, store, clock)._cached("t", {}) == first
    assert await Cached(None, 60, store=store, clock=clock)._cached("t", {}) == first


async def test_without_a_store_a_call_waits_for_the_gateway():
    gw, clock = Gateway(), Clock()
    c = cached(gw, None, clock)
    await c._cached("t", {})
    clock.t += 120
    gw.gate = asyncio.Event()
    asyncio.get_running_loop().call_later(0.05, gw.gate.set)
    assert await c._cached("t", {}) == {"collections": [{"name": "c2"}]}


async def test_an_error_without_a_known_answer_is_raised():
    gw = Gateway()
    gw.fail = True
    with pytest.raises(RuntimeError):
        await cached(gw, MemoryKV())._cached("t", {})


@pytest.fixture
async def client(as_user):
    as_user("alice")
    gw = Gateway()
    mcp = build(MemoryStore(), "https://anyfield.test", catalog=Catalog(gw, store=MemoryKV()))
    async with Client(mcp) as c:
        c.gw = gw
        yield c


async def test_results_tell_their_freshness_and_refresh_asks_the_gateway(client):
    r = await client.call_tool("list_phantom_collections", {})
    assert r.meta[FRESHNESS_META]["stale"] is False
    assert isinstance(r.meta[FRESHNESS_META]["fetched_at"], float)
    await client.call_tool("list_phantom_collections", {})
    assert client.gw.n == 1
    r = await client.call_tool("list_phantom_collections", {}, meta={REFRESH_META: True})
    assert client.gw.n == 2
    assert r.structured_content["result"][0]["collection"] == "c2"


async def test_tools_without_gateway_answers_have_no_freshness(client):
    r = await client.call_tool("create_project", {})
    assert FRESHNESS_META not in (r.meta or {})
