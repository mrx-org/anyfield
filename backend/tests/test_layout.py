"""Workspace layout (per user and session, `get_layout` / `set_layout`): checked and normalized."""

import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from anyfield.migrations import LAYOUT_VERSION
from anyfield.server import build
from anyfield.store import MemoryStore


@pytest.fixture
async def client(as_user):
    as_user("alice")
    store = MemoryStore()
    async with Client(build(store, "https://anyfield.test")) as c:
        c.store = store
        c.key = (await c.call_tool("create_project", {})).structured_content["key"]
        yield c


async def patch(c, layout):
    r = await c.call_tool("set_layout", {"session_key": c.key, "layout": layout})
    return r.structured_content["layout"]


def stack(*tools, **extra):
    return {"tabs": [{"tool": t} if isinstance(t, str) else t for t in tools], **extra}


async def test_default_is_null(client):
    r = await client.call_tool("get_layout", {"session_key": client.key})
    assert r.structured_content == {"layout": None}
    state = (await client.call_tool("get_state", {"session_key": client.key})).structured_content
    assert "layout" not in state["state"]


async def test_ids_sizes_and_options_are_normalized(client):
    layout = await patch(
        client,
        {
            "root": {
                "split": "row",
                "sizes": [1, 3],
                "children": [
                    stack(
                        "phantom_browser",
                        {"id": "list", "tool": "file_explorer", "options": {"mode": "sequence"}},
                    ),
                    stack("fov_viewer"),
                ],
            }
        },
    )
    root = layout["root"]
    assert root["sizes"] == [0.25, 0.75]
    tabs = root["children"][0]["tabs"]
    assert tabs[1] == {"id": "list", "tool": "file_explorer", "options": {"mode": "sequence"}}
    assert tabs[0]["id"] and tabs[0]["id"] != "list"
    assert root["children"][1]["tabs"][0]["id"]
    # Stored as normalized: patching it again changes nothing
    assert await patch(client, layout) == layout


async def test_same_direction_splits_are_flattened(client):
    layout = await patch(
        client,
        {
            "root": {
                "split": "row",
                "children": [
                    stack("phantom_browser"),
                    {"split": "row", "children": [stack("fov_viewer"), stack("fov_planner")]},
                ],
            }
        },
    )
    root = layout["root"]
    assert [c["tabs"][0]["tool"] for c in root["children"]] == [
        "phantom_browser",
        "fov_viewer",
        "fov_planner",
    ]
    assert root["sizes"] == [0.5, 0.25, 0.25]


async def test_an_empty_workspace(client):
    assert await patch(client, {"root": None}) == {"root": None}


@pytest.mark.parametrize(
    ("root", "message"),
    [
        (stack("workspace"), "Unknown tool"),
        (stack({"tool": "file_explorer", "options": {"mode": "x"}}), "Options of file_explorer"),
        (stack({"tool": "fov_viewer", "options": {"x": 1}}), "Options of fov_viewer"),
        (stack({"tool": "nifti_viewer", "options": {"url": "javascript:x"}}), "Options of nifti_viewer"),
        (stack({"id": "a", "tool": "fov_viewer"}, {"id": "a", "tool": "fov_planner"}), "used twice"),
        (stack("fov_viewer", active=1), "no tab"),
        (
            {"split": "row", "sizes": [1], "children": [stack("fov_viewer"), stack("fov_planner")]},
            "needs 2 sizes",
        ),
        (
            {"split": "row", "sizes": [1, 0], "children": [stack("fov_viewer"), stack("fov_planner")]},
            "greater than 0",
        ),
        ({"split": "row", "children": [stack("fov_viewer")]}, "at least 2"),
        ({"tabs": []}, "at least 1"),
    ],
)
async def test_invalid_layouts_are_rejected(client, root, message):
    with pytest.raises(ToolError, match=message):
        await patch(client, {"root": root})


async def test_too_many_panels(client):
    with pytest.raises(ToolError, match="At most 24"):
        await patch(client, {"root": stack(*["fov_viewer"] * 25)})


async def test_open_workspace(client):
    tool = next(t for t in await client.list_tools() if t.name == "open_workspace")
    assert tool.meta["ui"]["resourceUri"] == "ui://anyfield/workspace.html"
    assert "phantom_browser" in tool.description and "set_layout" in tool.description
    r = (
        await client.call_tool("open_workspace", {"layout": {"root": stack("fov_viewer")}})
    ).structured_content
    assert r["key"] is None and "layout" not in r["state"]
    assert r["layout"]["root"]["tabs"][0]["tool"] == "fov_viewer"
    with pytest.raises(ToolError, match="Unknown tool"):
        await client.call_tool("open_workspace", {"layout": {"root": stack("nope")}})
    opened = (
        await client.call_tool(
            "open_workspace", {"session_key": client.key, "layout": {"root": stack("fov_planner")}}
        )
    ).structured_content
    assert opened["key"] == client.key and "saved" not in opened
    assert opened["layout"]["root"]["tabs"][0]["tool"] == "fov_planner"
    stored = (await client.call_tool("get_layout", {"session_key": client.key})).structured_content
    assert stored["layout"]["root"]["tabs"][0]["tool"] == "fov_planner"


async def test_nifti_viewer_options(client):
    url = "https://gw.test/files/" + "e" * 64
    panel = {"id": "r", "tool": "nifti_viewer", "options": {"url": url, "title": "reco.nii.gz"}}
    r = await patch(
        client, {"root": stack(panel, {"id": "f", "tool": "nifti_viewer", "options": {"grid": "fov"}})}
    )
    assert r["root"]["tabs"][0] == panel and r["root"]["tabs"][1]["options"] == {"grid": "fov"}


async def test_set_layout_does_not_touch_the_session(client):
    before = (await client.call_tool("get_state", {"session_key": client.key})).structured_content
    await patch(client, {"root": stack("fov_viewer")})
    after = (await client.call_tool("get_state", {"session_key": client.key})).structured_content
    assert after["rev"] == before["rev"] and after["head"] == before["head"]
    await client.call_tool("patch_state", {"session_key": client.key, "patch": {"matrix": [64, 64, 1]}})
    await client.call_tool("undo", {"session_key": client.key})
    kept = (await client.call_tool("get_layout", {"session_key": client.key})).structured_content
    assert kept["layout"]["root"]["tabs"][0]["tool"] == "fov_viewer"
    with pytest.raises(ToolError, match="set_layout"):
        await client.call_tool(
            "patch_state", {"session_key": client.key, "patch": {"layout": {"root": None}}}
        )


async def test_each_user_has_their_own_layout(client, as_user):
    await patch(client, {"root": stack("fov_viewer")})
    as_user("bob")
    assert (await client.call_tool("get_layout", {"session_key": client.key})).structured_content[
        "layout"
    ] is None
    await patch(client, {"root": stack("fov_planner")})
    as_user("alice")
    alice = (await client.call_tool("get_layout", {"session_key": client.key})).structured_content
    assert alice["layout"]["root"]["tabs"][0]["tool"] == "fov_viewer"


async def test_the_layout_needs_a_login(client, as_user):
    as_user(None)
    for tool, args in (("set_layout", {"layout": {"root": stack("fov_viewer")}}), ("get_layout", {})):
        with pytest.raises(ToolError, match="Login required"):
            await client.call_tool(tool, {"session_key": client.key, **args})
    as_user("alice")
    assert (await client.call_tool("get_layout", {"session_key": client.key})).structured_content[
        "layout"
    ] is None


async def test_deleting_a_session_or_project_deletes_its_layouts(as_user):
    as_user("alice")
    store = MemoryStore()
    async with Client(build(store, "https://anyfield.test")) as c:
        opened = (await c.call_tool("create_project", {})).structured_content
        key = opened["key"]
        other = (await c.call_tool("create_session", {"session_key": key})).structured_content["key"]
        for who in ("alice", "bob"):
            as_user(who)
            for k in (key, other):
                await c.call_tool("set_layout", {"session_key": k, "layout": {"root": stack("fov_viewer")}})
        as_user("alice")
        assert any(e.startswith(f"w:bob:{key}") for e in store.entries)
        await c.call_tool("delete_session", {"session_key": key})
        assert not [e for e in store.entries if e.endswith(key) and e[0] in "wl"]
        assert f"w:bob:{other}" in store.entries
        await c.call_tool("delete_project", {"project_id": opened["project"]["id"]})
        assert not [e for e in store.entries if e[0] in "wl"]


async def test_the_layout_is_stored_with_its_version(client):
    await patch(client, {"root": stack("fov_viewer")})
    raw = json.loads(await client.store.get_workspace("alice", client.key))
    assert raw["version"] == LAYOUT_VERSION
    got = (await client.call_tool("get_layout", {"session_key": client.key})).structured_content
    assert "version" not in got["layout"]


async def test_an_old_layout_is_migrated_when_read(client):
    old = {"root": {"tabs": [{"id": "a", "tool": "file_list", "options": {"mode": "bifti"}}], "active": 0}}
    await client.store.put_workspace("alice", client.key, json.dumps(old))
    got = (await client.call_tool("get_layout", {"session_key": client.key})).structured_content
    assert got["layout"]["root"]["tabs"][0] == {
        "id": "a",
        "tool": "file_explorer",
        "options": {"mode": "bifti"},
    }
    raw = json.loads(await client.store.get_workspace("alice", client.key))
    assert raw["version"] == LAYOUT_VERSION
