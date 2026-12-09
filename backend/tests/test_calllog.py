"""The call log of a project: every tool call for a session, who made it, what it
changed, its gateway calls and errors; events from the UI; reading it live."""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from test_phantoms import FakeGateway

from anyfield import calllog
from anyfield.calllog import CallLog, MemoryKV
from anyfield.server import build
from anyfield.store import MemoryStore


class Gateway:
    """What build() needs of a GatewayClient, answering like the phantom tests' fake."""

    url = "https://gateway.test"

    def __init__(self):
        self.fake = FakeGateway()

    async def call_tool(self, name, arguments=None):
        return await self.fake(name, arguments or {})


@pytest.fixture
def now():
    return [1000.0]


@pytest.fixture
def kv():
    return MemoryKV()


@pytest.fixture
async def c(kv, now, as_user):
    as_user("alice")
    mcp = build(
        MemoryStore(), "https://anyfield.test", gateway=Gateway(), call_log=CallLog(kv, clock=lambda: now[0])
    )
    async with Client(mcp) as client:
        client.key = (await call(client, "create_project", name="P"))["key"]
        yield client


async def call(c, name, /, meta=None, **args):
    r = (await c.call_tool(name, args, meta=meta)).structured_content
    return r["result"] if isinstance(r, dict) and set(r) == {"result"} else r


async def entries(c, **args):
    return (await call(c, "get_session_log", session_key=c.key, **args))["entries"]


async def test_calls_with_what_they_changed(c, now):
    for x in (1, 2, 3):
        now[0] += 1
        await call(c, "set_fov", session_key=c.key, center_mm=[x, 0, 0])
    log = await entries(c)
    assert [e["tool"] for e in log] == ["create_project", "set_fov"]
    fov = log[1]
    # Dragging is one entry: counted, the last arguments, the keys it changed
    assert fov["count"] == 3 and fov["args"]["center_mm"] == [3, 0, 0] and "session_key" not in fov["args"]
    assert fov["change"] == ["fov.center_mm"] and fov["session"] == c.key
    state = await call(c, "get_state", session_key=c.key)
    assert fov["node"] == state["head"] and fov["rev"] == state["rev"] and fov["actor"].endswith("(alice)")
    # After a pause: a new entry
    now[0] += 10
    await call(c, "set_fov", session_key=c.key, center_mm=[9, 0, 0])
    assert [e.get("count", 1) for e in await entries(c, tool="set_fov")] == [3, 1]


async def test_polls_are_left_out(c):
    before = len(await entries(c))
    await call(c, "get_state", session_key=c.key, known_rev=1)
    await call(c, "get_history", session_key=c.key, meta={"anyfield/client": "anyfield-history"})
    assert len(await entries(c)) == before
    # An AI reading the state or the history is logged
    await call(c, "get_state", session_key=c.key)
    await call(c, "get_history", session_key=c.key)
    assert [e["tool"] for e in await entries(c)][-2:] == ["get_state", "get_history"]


async def test_errors(c):
    with pytest.raises(ToolError):
        await c.call_tool("set_fov", {"session_key": c.key, "size_mm": [-1, 1, 1]})
    with pytest.raises(ToolError):
        await c.call_tool("goto_state", {"session_key": c.key, "state": "nope"})
    log = await entries(c, errors_only=True)
    assert [e["tool"] for e in log] == ["set_fov", "goto_state"]
    assert "Unknown state" in log[1]["error"] and "stack" not in log[1]


async def test_who_and_the_gateway_calls(c):
    meta = {
        "anyfield/client": "anyfield-web",
        "anyfield/tool": "phantom_browser",
        "anyfield/instance": "tab1",
        "anyfield/session": c.key,
    }
    # No session_key in the arguments: the app's session from `_meta`
    await call(c, "list_phantom_collections", meta=meta)
    with pytest.raises(ToolError):
        await c.call_tool("list_phantoms", {"collection": "nope"}, meta=meta)
    a, b = (await entries(c))[-2:]
    assert a["tool"] == "list_phantom_collections" and a["actor"].startswith("anyfield-web")
    assert a["app"] == "phantom_browser" and a["instance"] == "tab1"
    assert [g["tool"] for g in a["gateway"]] == ["bifti_list_collections"] and "error" not in a["gateway"][0]
    assert b["gateway"][0]["error"].endswith("unknown collection") and "error" in b
    # Without a session nothing is logged
    await call(c, "list_phantom_collections")
    assert len(await entries(c, all_sessions=True)) == 3


async def test_sessions_of_the_project_and_filters(c):
    other = (await call(c, "create_session", session_key=c.key, name="B"))["key"]
    await call(c, "move_fov", session_key=other, delta_mm=[0, 0, 1])
    mine = await entries(c)
    assert mine[-1]["tool"] == "create_session" and mine[-1]["new_session"] == other
    everything = await entries(c, all_sessions=True)
    assert everything[-1]["tool"] == "move_fov" and everything[-1]["session"] == other
    assert [e["tool"] for e in await entries(c, all_sessions=True, tool="move_fov")] == ["move_fov"]
    assert await entries(c, actor="no such client") == []


async def test_live_with_a_cursor(c, now):
    first = await call(c, "get_session_log", session_key=c.key)
    await call(c, "move_fov", session_key=c.key, delta_mm=[0, 0, 1])
    second = await call(c, "get_session_log", session_key=c.key, cursor=first["cursor"])
    new = [e for e in second["entries"] if e["id"] not in {x["id"] for x in first["entries"]}]
    assert [e["tool"] for e in new] == ["move_fov"]
    # The same entry, counted again: it comes again under its id
    now[0] += 1
    await call(c, "move_fov", session_key=c.key, delta_mm=[0, 0, 1])
    third = await call(c, "get_session_log", session_key=c.key, cursor=second["cursor"])
    again = next(e for e in third["entries"] if e["id"] == new[0]["id"])
    assert again["count"] == 2
    with pytest.raises(ToolError, match="Invalid cursor"):
        await c.call_tool("get_session_log", {"session_key": c.key, "cursor": "x"})


async def test_events(c):
    meta = {"anyfield/client": "anyfield-fov-viewer", "anyfield/tool": "fov_viewer"}
    for _ in range(2):
        await c.call_tool(
            "log_event",
            {"session_key": c.key, "event": "error", "message": "maps failed", "detail": {"status": 500}},
            meta=meta,
        )
    log = await entries(c)
    assert [e["kind"] for e in log] == ["call", "event"]  # log_event is not also a call
    ev = log[1]
    assert ev["event"] == "error" and ev["message"] == "maps failed" and ev["detail"] == {"status": 500}
    assert ev["count"] == 2 and ev["app"] == "fov_viewer"
    assert [e["kind"] for e in await entries(c, errors_only=True)] == ["event"]


async def test_deleting_the_project_deletes_its_log(c, kv):
    assert any(k.startswith("lc:") for k in kv.data)
    pid = (await call(c, "get_state", session_key=c.key))["project"]["id"]
    await call(c, "delete_project", project_id=pid)
    assert not any(k.startswith(("lc:", "lh:")) for k in kv.data)


async def test_the_log_viewer_app_and_panel(c):
    tools = {t.name: t for t in await c.list_tools()}
    assert tools["open_log_viewer"].meta["ui"]["resourceUri"] == "ui://anyfield/log-viewer.html"
    s = await call(c, "open_log_viewer", session_key=c.key)
    assert s["key"] == c.key
    layout = {"root": {"tabs": [{"tool": "log_viewer"}], "active": 0}}
    saved = await call(c, "set_layout", session_key=c.key, layout=layout)
    assert saved["layout"]["root"]["tabs"][0]["tool"] == "log_viewer"


# --- The store underneath ----------------------------------------------------


def entry(t: float, tool: str = "set_fov", **kw) -> dict:
    return {"kind": "call", "time": t, "end": t, "tool": tool, "session": "s", "actor": "a", **kw}


async def test_chunks_paging_and_what_is_kept(monkeypatch):
    monkeypatch.setattr(calllog, "CHUNK", 3)
    monkeypatch.setattr(calllog, "KEEP", 4)
    kv, now = MemoryKV(), [0.0]
    log = CallLog(kv, clock=lambda: now[0])
    for i in range(14):
        now[0] = i * 10.0  # no merging
        await log.add("p", entry(now[0], tool=f"t{i}"))
    page = await log.read("p", limit=4)
    # The newest whole chunks; chunk 1 (t0-t2) is gone
    assert [e["tool"] for e in page["entries"]] == ["t9", "t10", "t11", "t12", "t13"]
    back = await log.read("p", before=page["older"], limit=4)
    assert [e["tool"] for e in back["entries"]] == ["t3", "t4", "t5", "t6", "t7", "t8"] and back[
        "older"
    ] is None
    assert "lc:p:1" not in kv.data and "lc:p:2" in kv.data


async def test_two_containers_write_one_log():
    kv, now = MemoryKV(), [0.0]
    a, b = CallLog(kv, clock=lambda: now[0]), CallLog(kv, clock=lambda: now[0])
    await a.add("p", entry(1, tool="from_a"))
    await b.add("p", entry(2, tool="from_b"))
    await a.add("p", entry(3, tool="a_again"))
    await b.flush()  # within FLUSH_S
    first = await a.read("p")
    assert [e["tool"] for e in first["entries"]] == ["from_a", "from_b", "a_again"]
    # Each container its own chunk; the cursor stays at the oldest open one
    assert first["cursor"] == "1"
    await b.add("p", entry(4, tool="b_again"))
    await b.flush()
    live = await a.read("p", cursor=first["cursor"])
    assert [e["tool"] for e in live["entries"]][-1] == "b_again"
    # Long after: both chunks closed, the cursor moves past them
    now[0] = 1000.0
    assert (await a.read("p", cursor=live["cursor"]))["cursor"] == "3"


def test_arguments_are_cut():
    out = calllog.summarize({"session_key": "k", "small": [1, 2], "big": "x" * 5000})
    assert out["small"] == [1, 2] and "session_key" not in out
    assert out["big"].endswith(f"…({5002 - calllog.MAX_ARG} more)")
