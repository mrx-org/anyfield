"""Feedback: stored with sender, client and a snapshot of the session; never read back."""

import json
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from anyfield import feedback
from anyfield.server import build

BASE_URL = "https://anyfield.test"


@pytest.fixture
def box():
    return feedback.MemoryFeedback()


@pytest.fixture
async def fb_client(store, box):
    async with Client(build(store, BASE_URL, feedback_box=box)) as c:
        yield c


async def call(c, tool, **args):
    return (await c.call_tool(tool, args)).structured_content


async def test_feedback_without_session(fb_client, box, as_user):
    as_user("alice")
    r = await call(fb_client, "send_feedback", text="Mehr Phantome bitte", mood=4)
    assert r == {"id": box.entries[0]["id"], "received": True}
    e = box.entries[0]
    assert (e["text"], e["mood"], e["user"]) == ("Mehr Phantome bitte", 4, {"id": "alice", "login": "alice"})
    assert e["actor"] and "snapshot" not in e


async def test_feedback_with_session_snapshot(fb_client, box, as_user):
    as_user("alice")
    s = await call(fb_client, "create_project", name="P")
    key = s["key"]
    await call(fb_client, "patch_state", session_key=key, patch={"fov": {"transform": {"scale": 0.5}}})
    with pytest.raises(ToolError):
        await call(fb_client, "set_fov", session_key=key, size_mm=[-1, 1, 1])
    await call(fb_client, "send_feedback", text="FOV hakt", session_key=key, context={"tool": "fov_planner"})
    e = box.entries[0]
    assert e["user"]["id"] == "alice" and e["mood"] is None
    assert e["context"] == {"tool": "fov_planner"}
    snap = e["snapshot"]
    assert snap["session"]["key"] == key and snap["session"]["project"] == s["project"]["id"]
    assert snap["state"]["fov"]["transform"]["scale"] == 0.5
    assert snap["history"][-1]["change"] == ["fov.transform"] and "state" not in snap["history"][-1]
    assert snap["errors"] and snap["errors"][-1]["tool"] == "set_fov"
    assert all("stack" not in err for err in snap["errors"])


async def test_feedback_is_checked(fb_client, box):
    for args in ({"text": ""}, {"text": "x", "mood": 6}, {"text": "x" * (feedback.MAX_TEXT + 1)}):
        with pytest.raises(ToolError):
            await call(fb_client, "send_feedback", **args)
    with pytest.raises(ToolError):
        await call(fb_client, "send_feedback", text="x", session_key="nope")
    assert box.entries == []


async def test_long_context_is_cut(fb_client, box, as_user):
    as_user("alice")
    await call(fb_client, "send_feedback", text="x", context={"a": "y" * 10000})
    c = box.entries[0]["context"]
    assert isinstance(c, str) and len(c) == feedback.MAX_CONTEXT + 1


async def test_the_feedback_app_and_panel(fb_client):
    tools = {t.name: t for t in await fb_client.list_tools()}
    assert tools["open_feedback"].meta["ui"]["resourceUri"] == "ui://anyfield/feedback.html"
    assert (await call(fb_client, "open_feedback"))["key"] is None
    layout = {"root": {"tabs": [{"tool": "feedback"}], "active": 0}}
    r = await call(fb_client, "open_workspace", layout=layout)
    assert r["layout"]["root"]["tabs"][0]["tool"] == "feedback"


class FakeVolume:
    commits = 0

    def commit(self):
        self.commits += 1


async def test_volume_feedback_writes_one_file_each(tmp_path: Path):
    vol = FakeVolume()
    box = feedback.VolumeFeedback(vol, tmp_path / "feedback")
    a = feedback.new_entry("eins", 5, {"id": "u", "login": None}, "web")
    b = feedback.new_entry("zwei", None, {"id": "u", "login": None}, "web")
    await box.add(a)
    await box.add(b)
    files = sorted((tmp_path / "feedback").rglob("*.json"))
    assert len(files) == 2 and vol.commits == 2
    assert {json.loads(f.read_text())["text"] for f in files} == {"eins", "zwei"}
    assert files[0].parent.name == a["date"][:7]
