import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from gateway_files import files_info, files_list

from anyfield.file_tools import UserFiles
from anyfield.project_files import ProjectFiles, hashes_of
from anyfield.projects import Projects
from anyfield.server import build
from anyfield.store import MemoryStore

GATEWAY = "https://gw.test"


Z = "a" * 64
S = "b" * 64
FILES = [
    {
        "name": "a.zip",
        "type": "application/zip",
        "hash": Z,
        "size": 3,
        "uploaded_at": "2026-11-20T10:00:00+00:00",
    },
    {"name": "b.seq", "type": "text/plain", "hash": S, "size": 5, "uploaded_at": "2026-11-22T10:00:00+00:00"},
    # The same zip kept in my_files, under a name of its own
    {
        "name": "brain.zip",
        "hash": Z,
        "uploaded_at": "2026-11-19T10:00:00+00:00",
        "folder": "my_files/phantoms",
    },
]


class FakeGateway:
    def __init__(self):
        self.calls = []

    async def __call__(self, name, args):
        self.calls.append((name, args))
        if name == "files_list":
            return files_list(FILES, args)
        if name == "files_info":
            return files_info(FILES, args)
        if name == "files_upload_url":
            return {"url": f"{GATEWAY}/upload/tok/", "expires_in": 600}
        if name == "files_move":
            return {"moved": len(args["items"])}
        if name in ("files_delete", "files_rename", "files_make_folder", "files_copy"):
            return {"ok": name}
        if name == "files_link_project":
            missing = [f["sha256"] for f in args["files"] if f["sha256"].startswith("e")]
            if missing:
                raise ToolError(
                    f"MRX gateway, files_link_project: Not in the CAS (any more): {', '.join(missing)} - x"
                )
            return {
                "path": f"projects/{args['project']}",
                "name": args["project"],
                "files": len(args["files"]),
            }
        if name == "files_remove_project":
            return {"returned": 0}
        raise AssertionError(name)


async def call(c, tool, **args):
    return (await c.call_tool(tool, args)).structured_content


async def test_file_tools():
    gw = FakeGateway()
    mcp = build(MemoryStore(), "https://anyfield.test", files=UserFiles(gw, GATEWAY))
    async with Client(mcp) as c:
        top = await call(c, "list_user_files")
        assert [f["path"] for f in top["folders"]] == ["my_files", "projects", "tmp"] and top["files"] == []
        assert top["next_cursor"] is None
        tmp = await call(c, "list_user_files", folder="tmp", mode="sequence")
        assert [f["path"] for f in tmp["files"]] == [f"tmp/{S}"]
        assert gw.calls[-1] == (
            "files_list",
            {"folder": "tmp", "recursive": False, "limit": 200, "type": "seq,py,ipynb"},
        )
        assert tmp["files"][0]["url"] == f"{GATEWAY}/files/{S}"
        mine = await call(c, "list_user_files", folder="my_files")
        assert [f["path"] for f in mine["folders"]] == ["my_files/phantoms"]

        # Searching: the top, recursive, with a query; every place of a file
        found = await call(c, "list_user_files", recursive=True, query="zip", mode="bifti")
        assert sorted(f["name"] for f in found["files"]) == ["a.zip", "brain.zip"]

        moved = await call(c, "edit_user_files", action="move", items=[f"tmp/{S}"], to="my_files")
        assert moved == {"moved": 1}
        await call(c, "edit_user_files", action="rename", items=["my_files/phantoms"], name="Phantoms")
        assert gw.calls[-1] == ("files_rename", {"item": "my_files/phantoms", "name": "Phantoms"})
        await call(c, "edit_user_files", action="make_folder", items=["my_files/new"])
        assert gw.calls[-1] == ("files_make_folder", {"folder": "my_files/new"})
        with pytest.raises(ToolError, match="needs `to`"):
            await call(c, "edit_user_files", action="copy", items=[f"tmp/{S}"])

        up = await call(c, "create_file_upload_url", file_name="my x.zip")
        assert up == {"url": f"{GATEWAY}/upload/tok/my%20x.zip", "expires_in": 600}
        assert gw.calls[-1] == ("files_upload_url", {})

        tools = {t.name: t for t in await c.list_tools()}
        resources = {str(r.uri) for r in await c.list_resources()}
        for tool, app in [
            ("open_file_upload", "file-upload"),
            ("open_file_list", "file-list"),
            ("open_file_manager", "file-manager"),
        ]:
            assert tools[tool].meta["ui"]["resourceUri"] == f"ui://anyfield/{app}.html"
            assert f"ui://anyfield/{app}.html" in resources
        manager = await call(c, "open_file_manager")
        assert [f["path"] for f in manager["folders"]] == ["my_files", "projects", "tmp"]

        # The name of a file the caller has, for a phantom or sequence without one
        assert await UserFiles(gw, GATEWAY).name_of(S) == "b.seq"
        assert await UserFiles(gw, GATEWAY).name_of("f" * 64) is None

        r = await call(c, "open_file_list", mode="bifti", download=False, folder="my_files/phantoms")
        assert [f["name"] for f in r["files"]] == ["brain.zip"] and r["key"] is None
        assert r["folder"] == "my_files/phantoms"


async def test_file_list_with_a_session(as_user):
    as_user("alice")
    mcp = build(MemoryStore(), "https://anyfield.test", files=UserFiles(FakeGateway(), GATEWAY))
    async with Client(mcp) as c:
        key = (await call(c, "create_project"))["key"]
        r = await call(c, "open_file_list", session_key=key, mode="bifti")
        # The session for the app (a click makes a bifti its phantom), and the files
        assert r["key"] == key and "state" in r and r["folder"] == ""


def test_hashes_of_a_state():
    state = {
        "phantom": {"sha256": Z, "name": "brain.zip"},
        "sequence": {"sha256": S},
        "measurements": [{"files": {"signal": {"sha256": "c" * 64, "file_name": "signal.npy", "url": "x"}}}],
        "niftis": [
            {"url": f"{GATEWAY}/files/{'d' * 64}", "title": "reco"},
            {"url": "https://else.org/files/" + "e" * 64},
        ],
        "other": {"sha256": "not a hash"},
    }
    assert hashes_of(state, GATEWAY) == {
        Z: {"name": "brain.zip"},
        S: {},
        "c" * 64: {"name": "signal.npy"},
        "d" * 64: {"name": "reco"},
    }


async def test_a_project_keeps_the_files_of_its_states(as_user):
    as_user("alice")
    gw = FakeGateway()
    project_files = ProjectFiles(gw, GATEWAY)
    store = MemoryStore()
    mcp = build(store, "https://anyfield.test", files=UserFiles(gw, GATEWAY), project_files=project_files)
    async with Client(mcp) as c:
        created = await call(c, "create_project", name="Brain scan")
        key, project = created["key"], created["project"]["id"]
        assert ("files_link_project", {"project": project, "files": [], "name": "Brain scan"}) in gw.calls

        await call(c, "select_phantom", session_key=key, sha256=Z, name="brain.zip")
        await project_files.settled()
        links = [a for n, a in gw.calls if n == "files_link_project" and a["files"]]
        # The change's own link (the background reconcile of the first open may come too)
        assert {"project": project, "files": [{"sha256": Z, "name": "brain.zip"}]} in links

        # A change that adds no file links nothing
        before = len(gw.calls)
        await call(c, "patch_state", session_key=key, patch={"matrix": [32, 32, 1]})
        assert not [n for n, _ in gw.calls[before:] if n == "files_link_project"]

        # Opened in another container: every file of every state again, in the background
        await project_files.settled()
        fresh = ProjectFiles(gw, GATEWAY)
        await Projects(store, fresh).reconcile_files(project)
        assert gw.calls[-1][1]["files"] == [{"sha256": Z, "name": "brain.zip"}]

        await call(c, "delete_project", project_id=project)
        assert gw.calls[-1] == ("files_remove_project", {"project": project})


async def test_files_the_cas_lost_are_left_out(as_user):
    as_user("alice")
    gw = FakeGateway()
    files = ProjectFiles(gw, GATEWAY)
    assert await files.link("p1", {Z: {}, "e" * 64: {}}) == 1
    assert gw.calls[-1][1]["files"] == [{"sha256": Z}]


async def test_without_a_login_nothing_is_linked(as_user):
    as_user(None)
    gw = FakeGateway()
    assert await ProjectFiles(gw, GATEWAY).link("p1", {Z: {}}) is None
    assert gw.calls == []


async def test_files_of_a_change_can_go_to_the_project_later(as_user):
    """A measurement's end: the state is stored first, its files go in the background."""
    as_user("alice")
    gw = FakeGateway()
    project_files = ProjectFiles(gw, GATEWAY)
    store = MemoryStore()
    mcp = build(store, "https://anyfield.test", files=UserFiles(gw, GATEWAY), project_files=project_files)
    async with Client(mcp) as c:
        created = await call(c, "create_project", name="Brain scan")
        key, project = created["key"], created["project"]["id"]
        await project_files.settled()
        projects = Projects(store, project_files)

        async def unchecked(old, new):
            return new

        def with_phantom(st):
            return st.model_copy(update={"phantom": {"sha256": Z, "name": "brain.zip"}})

        before = len(gw.calls)
        s = await projects.change(key, with_phantom, unchecked, link_later=True)
        assert s.state.phantom is not None and len(gw.calls) == before
        await project_files.settled()
        # (a reconcile, as on the first open in a container, may come too)
        link = ("files_link_project", {"project": project, "files": [{"sha256": Z, "name": "brain.zip"}]})
        assert link in gw.calls[before:]
