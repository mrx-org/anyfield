import json

import pytest

from anyfield.migrations import (
    LAYOUT_VERSION,
    MARKER,
    SCHEMA_VERSION,
    _v3_state_to_v4,
    _v4_state_to_v5,
    migrate,
    migrate_json,
    migrate_layout_json,
    migrate_modal_store,
    migrate_node_json,
)
from anyfield.models import Node, Project, Session
from anyfield.store import MemoryStore

# A session as version 0 stored it (before 23.11.2026): no `version`, plane and tissues in the view
V0 = {
    "key": "k",
    "name": "n",
    "rev": 3,
    "state": {
        "phantom": None,
        "view": {"property": "T1", "plane": "cor", "tissues": ["WM"]},
        "fov": {"center_mm": [0, 0, 0], "rotation_deg": [0, 0, 0], "size_mm": [200, 200, 100]},
        "matrix": [128, 128, 1],
    },
}


def test_v0_to_current():
    s = migrate(V0)
    assert s["version"] == SCHEMA_VERSION
    assert s["state"]["view"] == {"property": "T1"} and s["state"]["tissues"] == ["WM"]
    s.pop("_extra")
    session = Session.model_validate(s)
    assert session.state.tissues == ["WM"] and session.rev == 3


# A session as version 2 stored it (before 28.11.2026): its own state, owner and name
V2 = {
    "version": 2,
    "key": "k",
    "name": "Kopf",
    "owner": "alice",
    "created_at": 10.0,
    "updated_at": 20.0,
    "rev": 7,
    "state": {
        "phantom": None,
        "tissues": None,
        "view": {"property": "T1"},
        "fov": {"center_mm": [0, 0, 0], "rotation_deg": [0, 0, 0], "size_mm": [200, 200, 100]},
        "matrix": [128, 128, 1],
        "layout": {"root": {"tabs": [{"id": "a", "tool": "session", "options": {}}], "active": 0}},
    },
}


def test_v2_session_becomes_a_project_with_one_session():
    s = migrate(V2)
    extra = s.pop("_extra")
    assert "layout" not in s["state"]
    session = Session.model_validate(s)
    assert session.key == "k" and session.project == "k" and session.name == "default" and session.rev == 7
    # The JSON editor was renamed in the v3 snapshot the step still writes (the node)
    raw = extra[f"n:k:{session.head}"]
    assert raw["state"]["layout"]["root"]["tabs"][0]["tool"] == "state"
    node = Node.model_validate_json(migrate_node_json(json.dumps(raw)))
    project = Project.model_validate(extra["p:k"])
    assert project.name == "Kopf" and project.owner == "alice"
    assert project.leaves == [session.head] and project.sessions["k"].head == session.head
    assert node.parent is None and node.state == session.state


async def test_the_store_writes_the_project_of_an_old_session():
    store = MemoryStore()
    store.entries["s:k"] = json.dumps(V2)
    s = await store.get("k")
    project = await store.get_project("k")
    assert project is not None and project.sessions["k"].head == s.head
    assert (await store.get_node("k", s.head)).state == s.state
    assert json.loads(store.entries["s:k"])["version"] == SCHEMA_VERSION


def test_v1_tissues_move_next_to_the_phantom():
    v1 = {**V0, "version": 1, "state": {**V0["state"], "view": {"property": "PD", "tissues": ["GM"]}}}
    s = migrate(v1)
    assert s["state"]["view"] == {"property": "PD"} and s["state"]["tissues"] == ["GM"]
    v1 = {**v1, "state": {**v1["state"], "view": {"property": "PD"}}}
    assert "tissues" not in migrate(v1)["state"]  # none: the default (all)


def test_current_stays_and_newer_is_refused():
    current = json.dumps(migrate(V0))
    assert migrate_json(current) is None
    with pytest.raises(ValueError, match="newer"):
        migrate({**V0, "version": SCHEMA_VERSION + 1})


def test_new_sessions_carry_the_current_version():
    assert Session(key="k", project="p", name="n", head="h").version == SCHEMA_VERSION


async def test_the_store_reads_old_sessions():
    store = MemoryStore()
    store.entries["s:k"] = json.dumps(V0)
    s = await store.get("k")
    assert s is not None and s.state.tissues == ["WM"]


class SyncDict:
    """The sync API of modal.Dict that the startup migration uses."""

    def __init__(self, data):
        self.data = dict(data)

    def keys(self):
        return iter(self.data)

    def get(self, k, default=None):
        return self.data.get(k, default)

    def put(self, k, v):
        self.data[k] = v


class FakeVolume:
    commits = 0

    def reload(self):
        pass

    def commit(self):
        self.commits += 1


def test_startup_migrates_dict_and_volume_once(tmp_path):
    d = SyncDict({"s:k": json.dumps(V0), "o:owner": json.dumps(["k"])})
    (tmp_path / "s_k.json").write_text(json.dumps(V0))
    (tmp_path / "o_owner.json").write_text(json.dumps(["k"]))
    vol = FakeVolume()

    assert migrate_modal_store(d, vol, tmp_path) == 2
    assert json.loads(d.data["s:k"])["version"] == SCHEMA_VERSION
    assert json.loads((tmp_path / "s_k.json").read_text())["state"]["view"] == {"property": "T1"}
    assert json.loads(d.data["p:k"])["id"] == "k" and (tmp_path / "p_k.json").exists()
    assert d.data["o:owner"] == json.dumps(["k"])  # owner lists are no sessions
    assert d.data[MARKER] == SCHEMA_VERSION and vol.commits == 1

    # Marked: the next start does nothing
    d.data["s:k"] = json.dumps(V0)
    assert migrate_modal_store(d, vol, tmp_path) == 0
    assert vol.commits == 1


def test_startup_without_a_volume_dir(tmp_path):
    d = SyncDict({})
    assert migrate_modal_store(d, FakeVolume(), tmp_path / "missing") == 0
    assert d.data[MARKER] == SCHEMA_VERSION


# The layout of a session as version 3 stored it (before 7.12.2026): the phantom preview,
# nested in a split
V3_LAYOUT = {
    "root": {
        "split": "row",
        "sizes": [0.5, 0.5],
        "children": [
            {"tabs": [{"id": "a", "tool": "phantom_browser", "options": {}}], "active": 0},
            {"tabs": [{"id": "b", "tool": "phantom_preview", "options": {}}], "active": 0},
        ],
    }
}
V3 = {
    "version": 3,
    "key": "k",
    "project": "p",
    "name": "default",
    "head": "h",
    "rev": 2,
    "state": {**V2["state"], "layout": V3_LAYOUT},
}


def test_v4_drops_the_theme_editor():
    layout = {
        "root": {
            "split": "row",
            "sizes": [0.5, 0.5],
            "children": [
                {"tabs": [{"id": "a", "tool": "phantom_browser"}], "active": 0},
                {
                    "tabs": [
                        {"id": "b", "tool": "theme_editor"},
                        {"id": "c", "tool": "feedback"},
                    ],
                    "active": 0,
                },
            ],
        }
    }
    only = {"root": {"tabs": [{"id": "t", "tool": "theme_editor"}], "active": 0}}
    stepped = _v4_state_to_v5({**V3["state"], "layout": layout})
    tabs = [t["tool"] for child in stepped["layout"]["root"]["children"] for t in child["tabs"]]
    assert tabs == ["phantom_browser", "feedback"]
    assert stepped["layout"]["root"]["children"][1]["active"] == 0
    assert _v4_state_to_v5({**V3["state"], "layout": only})["layout"] is None
    # The current schema drops the arrangement altogether
    assert "layout" not in migrate({**V3, "version": 4, "state": {**V3["state"], "layout": layout}})["state"]


def test_v3_phantom_preview_is_the_nifti_viewer():
    stepped = _v3_state_to_v4(V3["state"])
    tabs = [c["tabs"][0] for c in stepped["layout"]["root"]["children"]]
    assert [t["tool"] for t in tabs] == ["phantom_browser", "nifti_viewer"] and tabs[1]["id"] == "b"
    s = migrate(V3)
    assert "_extra" not in s and "layout" not in s["state"]
    Session.model_validate(s)
    assert "layout" not in migrate({**V3, "state": {**V3["state"], "layout": None}})["state"]


def test_v6_drops_the_layout():
    v5 = {**V3, "version": 5}
    s = migrate(v5)
    assert s["version"] == SCHEMA_VERSION and "layout" not in s["state"]
    Session.model_validate(s)


async def test_old_nodes_are_migrated_when_read():
    node = {
        "version": 3,
        "hash": "h",
        "parent": None,
        "state": V3["state"],
        "change": [],
        "actor": "a",
        "time": 1.0,
    }
    store = MemoryStore()
    store.entries["n:p:h"] = json.dumps(node)
    n = await store.get_node("p", "h")
    stored = json.loads(store.entries["n:p:h"])
    stepped = _v3_state_to_v4(stored["state"])
    assert n.hash == "h" and "layout" not in n.state.model_dump()
    assert stepped["layout"]["root"]["children"][1]["tabs"][0]["tool"] == "nifti_viewer"
    assert stored["version"] == 3  # immutable: not written back
    current = json.dumps({**node, "version": SCHEMA_VERSION})
    assert migrate_node_json(current) == current


def test_v7_pins_a_source_sequence_as_its_github_file():
    url = "https://raw.githubusercontent.com/mrx-org/anyfield/" + "a" * 40 + "/pypulseq/anyseq/gre_seq.py"
    seq = {
        "source": "anyseq",
        "type": "py",
        "url": url,
        "name": "gre_seq.py",
        "func": "seq_gre",
        "params": {"TE": 1},
    }
    s = migrate({**V3, "version": 6, "state": {"sequence": seq}})
    assert s["version"] == SCHEMA_VERSION
    assert s["state"]["sequence"] == {
        "source": "anyseq",
        "type": "py",
        "name": "gre_seq.py",
        "func": "seq_gre",
        "params": {"TE": 1},
        "pinned": {"type": "file", "path": url, "dependencies": [], "python": "3.12"},
    }
    Session.model_validate(s)


def test_v7_unsets_a_module_sequence_and_keeps_a_cas_one():
    module = {
        "source": "mrseq",
        "type": "module",
        "url": "mrseq.sequences.x@1",
        "name": "x.py",
        "func": "main",
    }
    assert migrate({**V3, "version": 6, "state": {"sequence": module}})["state"]["sequence"] is None
    cas = {"sha256": "c" * 64, "type": "py", "name": "mine.py", "func": "seq_a", "params": {}}
    s = migrate({**V3, "version": 6, "state": {"sequence": cas}})
    assert s["state"]["sequence"] == cas
    assert Session.model_validate(s).state.sources is None


def test_v8_a_box_is_an_absolute_fov():
    box = {"center_mm": [1, 2, 3], "rotation_deg": [0, 0, 30], "size_mm": [220, 220, 5]}
    s = migrate({**V3, "version": 7, "state": {"fov": box}})
    assert s["version"] == SCHEMA_VERSION
    assert s["state"]["fov"] == {"mode": "absolute", "box": box}
    fov = Session.model_validate(s).state.fov
    assert fov.mode == "absolute" and fov.box.size_mm == (220, 220, 5)


def test_v8_leaves_a_fov_with_a_mode():
    rel = {"mode": "relative", "transform": {"position_mm": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": 2}}
    assert migrate({**V3, "version": 7, "state": {"fov": rel}})["state"]["fov"] == rel


# A layout as stored before layouts had a version (before 15.12.2026): three file tools
LAYOUT_V0 = {
    "root": {
        "split": "row",
        "children": [
            {"tabs": [{"id": "u", "tool": "file_upload", "options": {}}], "active": 0},
            {
                "tabs": [
                    {"id": "l", "tool": "file_list", "options": {"mode": "nifti", "download": True}},
                    {"id": "m", "tool": "file_manager", "options": {}},
                    {"id": "u2", "tool": "file_upload", "options": {}},
                ],
                "active": 2,
            },
        ],
        "sizes": [0.25, 0.75],
    }
}


def test_layout_v0_has_one_file_explorer_and_no_upload():
    m = json.loads(migrate_layout_json(json.dumps(LAYOUT_V0)))
    assert m["version"] == LAYOUT_VERSION
    root = m["root"]
    assert root["tabs"] == [
        {"id": "l", "tool": "file_explorer", "options": {"mode": "nifti", "download": True}},
        {"id": "m", "tool": "file_explorer", "options": {}},
    ]
    assert root["active"] == 0


def test_layout_of_uploads_only_becomes_empty():
    old = {"root": {"tabs": [{"tool": "file_upload"}], "active": 0}}
    assert json.loads(migrate_layout_json(json.dumps(old))) == {"root": None, "version": LAYOUT_VERSION}


def test_current_layout_is_left_alone():
    assert migrate_layout_json(json.dumps({"root": None, "version": LAYOUT_VERSION})) is None
    with pytest.raises(ValueError):
        migrate_layout_json(json.dumps({"root": None, "version": LAYOUT_VERSION + 1}))
