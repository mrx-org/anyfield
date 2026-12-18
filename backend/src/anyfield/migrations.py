"""Migrations of stored sessions: old schema versions to the current one.

Every stored session carries `version` (missing: 0). Each step turns the raw JSON
of one version into the next; steps work on plain dicts, never on the models,
so they stay valid when the models change later.

When the session schema changes:
1. Raise `SCHEMA_VERSION` by one.
2. Add a step `_vN_to_vN+1` to `STEPS` (raw dict in, raw dict out; no I/O).
3. Add a test with a session as it was stored before (tests/test_migrations.py).
4. If the step changes only the state, add it to `STATE_STEPS` too: the nodes of a
   project's history hold old states (they are migrated when read).

A step may add entries of other kinds (e.g. v2 → v3 turns one session into a
project, its root node and a session): it returns them under `EXTRA` (entry key →
raw dict), and whoever migrates writes them unless they exist already.

`migrate_modal_store` runs at container start (modal_app.web) and rewrites every
session in the Dict and on the Volume once; a marker in the Dict makes later starts
skip it. The store also migrates each session it reads (`migrate_json`), for
sessions that containers with older code write during a deploy.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SCHEMA_VERSION = 8
MARKER = "meta:schema_version"
EXTRA = "_extra"

Raw = dict[str, Any]


def _v0_to_v1(s: Raw) -> Raw:
    """`view.plane` is gone (each viewer picks its plane)."""
    state = dict(s.get("state") or {})
    view = dict(state.get("view") or {})
    view.pop("plane", None)
    state["view"] = view
    return {**s, "state": state}


def _v1_to_v2(s: Raw) -> Raw:
    """`view.tissues` is now `state.tissues`, next to the phantom: the tissues belong
    to the phantom that is viewed (and later simulated), not to a view."""
    state = dict(s.get("state") or {})
    view = dict(state.get("view") or {})
    if "tissues" in view:
        state.setdefault("tissues", view.pop("tissues"))
    state["view"] = view
    return {**s, "state": state}


def _v2_to_v3(s: Raw) -> Raw:
    """A session becomes a project with a tree of states: the project (same id as the
    old key, so the owner's list of keys is now the list of project ids) with the
    session's state as its root node, and a session `default` under the old key that
    points at it. The JSON editor tool `session` is now `state` (layout panels)."""
    state = dict(s.get("state") or {})
    layout = state.get("layout")
    if isinstance(layout, dict):
        state["layout"] = json.loads(json.dumps(layout).replace('"tool": "session"', '"tool": "state"'))
    key = s["key"]
    t = s.get("updated_at") or s.get("created_at") or 0.0
    # Frozen copy of history.node_hash at schema version 3
    body = {"parent": None, "state": state, "change": [], "actor": "migration", "time": t}
    h = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    node = {"version": 3, "hash": h, **body}
    project = {
        "version": 3,
        "id": key,
        "name": s.get("name") or "Project",
        "owner": s.get("owner"),
        "created_at": s.get("created_at") or t,
        "updated_at": t,
        "nodes": {h: {"parent": None, "change": [], "actor": "migration", "time": t}},
        "leaves": [h],
        "sessions": {key: {"name": "default", "color": "#3b82f6", "head": h, "updated_at": t}},
    }
    session = {
        "version": 3,
        "key": key,
        "project": key,
        "name": "default",
        "color": "#3b82f6",
        "created_at": s.get("created_at") or t,
        "updated_at": t,
        "rev": s.get("rev", 0),
        "head": h,
        "state": state,
        "redo": {},
    }
    return {**session, EXTRA: {f"p:{key}": project, f"n:{key}:{h}": node}}


def _v3_state_to_v4(state: Raw) -> Raw:
    """The phantom preview is now the NIfTI viewer: layout panels `phantom_preview`
    become `nifti_viewer` (same options: none)."""
    layout = state.get("layout")
    if not isinstance(layout, dict):
        return state

    def rename(node: Any) -> Any:
        if isinstance(node, dict):
            node = {k: rename(v) for k, v in node.items()}
            if node.get("tool") == "phantom_preview":
                node["tool"] = "nifti_viewer"
            return node
        if isinstance(node, list):
            return [rename(v) for v in node]
        return node

    return {**state, "layout": rename(layout)}


def _v3_to_v4(s: Raw) -> Raw:
    return {**s, "state": _v3_state_to_v4(dict(s.get("state") or {}))}


def _without_tools(node: Any, tools: set[str]) -> Any:
    """Drop workspace panels of the given (removed) tools. An area with nothing left
    goes away; a split with one child left becomes that child."""
    if not isinstance(node, dict):
        return node
    if "tabs" in node:
        tabs = [t for t in node.get("tabs") or [] if not (isinstance(t, dict) and t.get("tool") in tools)]
        if not tabs:
            return None
        active = node.get("active", 0)
        if not isinstance(active, int) or not 0 <= active < len(tabs):
            active = 0
        return {**node, "tabs": tabs, "active": active}
    if "children" in node:
        old = node.get("children") or []
        sizes = node.get("sizes")
        children = []
        kept_sizes: list[float] = []
        for i, child in enumerate(old):
            kept = _without_tools(child, tools)
            if kept is None:
                continue
            children.append(kept)
            if isinstance(sizes, list) and i < len(sizes) and isinstance(sizes[i], int | float):
                kept_sizes.append(float(sizes[i]))
        if not children:
            return None
        if len(children) == 1:
            return children[0]
        out = {**node, "children": children}
        if len(kept_sizes) == len(children) and sum(kept_sizes) > 0:
            total = sum(kept_sizes)
            out["sizes"] = [s / total for s in kept_sizes]
        else:
            out.pop("sizes", None)
        return out
    return node


def _v4_state_to_v5(state: Raw) -> Raw:
    """The custom theme editor is gone: its workspace panels are removed."""
    layout = state.get("layout")
    if not isinstance(layout, dict):
        return state
    root = _without_tools(layout.get("root"), {"theme_editor"})
    return {**state, "layout": None if root is None else {**layout, "root": root}}


def _v4_to_v5(s: Raw) -> Raw:
    return {**s, "state": _v4_state_to_v5(dict(s.get("state") or {}))}


def _v5_state_to_v6(state: Raw) -> Raw:
    """The workspace arrangement is no longer part of the session (it is kept per user)."""
    state = dict(state)
    state.pop("layout", None)
    return state


def _v5_to_v6(s: Raw) -> Raw:
    return {**s, "state": _v5_state_to_v6(dict(s.get("state") or {}))}


# A file of a GitHub repository at a commit, as the gateway pinned files before v7
_PINNED_RAW = re.compile(r"^https://raw\.githubusercontent\.com/[^/]+/[^/]+/[0-9a-f]{40}/.+$")


def _v6_state_to_v7(state: Raw) -> Raw:
    """A sequence of a source names its source pinned (`pinned`, a source object as
    the gateway's sequence tools take it) instead of the file's pinned `url`. A file
    pinned on GitHub becomes a `file` source of that URL; any other (a module) is
    unset: the sequence browser chooses the default again. The sequence sources
    (`sources`) are new: unset, the default ones."""
    seq = state.get("sequence")
    if not isinstance(seq, dict) or "url" not in seq:
        return state
    url = seq.get("url")
    if not isinstance(url, str) or not _PINNED_RAW.match(url):
        return {**state, "sequence": None}
    rest = {k: v for k, v in seq.items() if k != "url"}
    pinned = {"type": "file", "path": url, "dependencies": [], "python": "3.12"}
    return {**state, "sequence": {**rest, "pinned": pinned}}


def _v6_to_v7(s: Raw) -> Raw:
    return {**s, "state": _v6_state_to_v7(dict(s.get("state") or {}))}


def _v7_state_to_v8(state: Raw) -> Raw:
    """The user's FoV has a mode (MRX-121): a box as before is now an absolute FoV,
    `{"mode": "absolute", "box": <the box>}`. (New states start relative to the
    sequence's own FoV.)"""
    fov = state.get("fov")
    if not isinstance(fov, dict) or "mode" in fov:
        return state
    return {**state, "fov": {"mode": "absolute", "box": fov}}


def _v7_to_v8(s: Raw) -> Raw:
    return {**s, "state": _v7_state_to_v8(dict(s.get("state") or {}))}


STEPS: dict[int, Callable[[Raw], Raw]] = {
    0: _v0_to_v1,
    1: _v1_to_v2,
    2: _v2_to_v3,
    3: _v3_to_v4,
    4: _v4_to_v5,
    5: _v5_to_v6,
    6: _v6_to_v7,
    7: _v7_to_v8,
}

# Steps that change the state alone, for the nodes of a project's history (which exist
# from version 3 on): a node keeps its hash and is migrated each time it is read.
STATE_STEPS: dict[int, Callable[[Raw], Raw]] = {
    3: _v3_state_to_v4,
    4: _v4_state_to_v5,
    5: _v5_state_to_v6,
    6: _v6_state_to_v7,
    7: _v7_state_to_v8,
}


# --- Workspace layouts (`w:<user>:<session>`) --------------------------------
#
# Layouts are kept apart from the sessions and have their own version (`version` in
# the stored JSON; missing: 0). They are migrated when read (`migrate_layout_json`)
# and written back by whoever read them. When the layout's shape or its tools change:
# raise `LAYOUT_VERSION`, add a step to `LAYOUT_STEPS` (raw dict in and out), test it.

LAYOUT_VERSION = 1


def _layout_v0_to_v1(layout: Raw) -> Raw:
    """The file tools are one, the file explorer: panels `file_list` (same options)
    and `file_manager` become `file_explorer`, panels `file_upload` go (the explorer
    uploads)."""

    def rename(node: Any) -> Any:
        if isinstance(node, dict):
            node = {k: rename(v) for k, v in node.items()}
            if node.get("tool") in ("file_list", "file_manager"):
                node["tool"] = "file_explorer"
            return node
        if isinstance(node, list):
            return [rename(v) for v in node]
        return node

    root = _without_tools(rename(layout.get("root")), {"file_upload"})
    return {**layout, "root": root}


LAYOUT_STEPS: dict[int, Callable[[Raw], Raw]] = {
    0: _layout_v0_to_v1,
}


def migrate_layout_json(raw: str) -> str | None:
    """A stored layout (`w:<user>:<session>`) in the current layout version, or None
    if it is current already."""
    layout = json.loads(raw)
    version = layout.get("version", 0)
    if version == LAYOUT_VERSION:
        return None
    if version > LAYOUT_VERSION:
        raise ValueError(f"layout version {version} is newer than this code ({LAYOUT_VERSION})")
    while version < LAYOUT_VERSION:
        layout = LAYOUT_STEPS[version](layout)
        version += 1
    return json.dumps({**layout, "version": version})


def migrate(s: Raw) -> Raw:
    """A stored session (raw dict) in the current schema version; entries a step adds
    come under `EXTRA`."""
    version = s.get("version", 0)
    if version > SCHEMA_VERSION:
        raise ValueError(f"session version {version} is newer than this code ({SCHEMA_VERSION})")
    extra: dict[str, Raw] = {}
    while version < SCHEMA_VERSION:
        s = STEPS[version](s)
        extra.update(s.pop(EXTRA, {}))
        version += 1
    return {**s, "version": version, **({EXTRA: extra} if extra else {})}


def migrate_node_json(raw: str) -> str:
    """A stored node (`n:<project>:<hash>`) in the current schema version. Nodes are
    immutable and addressed by their hash, so they are not written back: an old
    one is migrated whenever it is read (undo, redo, goto_state)."""
    n = json.loads(raw)
    version = n.get("version", SCHEMA_VERSION)
    if version == SCHEMA_VERSION:
        return raw
    if version > SCHEMA_VERSION:
        raise ValueError(f"node version {version} is newer than this code ({SCHEMA_VERSION})")
    state = dict(n.get("state") or {})
    while version < SCHEMA_VERSION:
        state = STATE_STEPS[version](state)
        version += 1
    return json.dumps({**n, "state": state, "version": version})


def migrate_json(raw: str) -> tuple[str, dict[str, str]] | None:
    """`raw` migrated and the entries the steps added (entry key → JSON), or None if
    it is current already."""
    s = json.loads(raw)
    if s.get("version", 0) == SCHEMA_VERSION:
        return None
    m = migrate(s)
    extra = m.pop(EXTRA, {})
    return json.dumps(m), {k: json.dumps(v) for k, v in extra.items()}


def migrate_modal_store(dict_: Any, volume: Any, root: Path) -> int:
    """Migrate all sessions (`s:<key>`) in the Modal Dict and on the Volume
    (`<root>/s_<key>.json`) once per schema version. Returns how many entries changed.
    Safe if several containers run it at once: each step is a pure function of the
    stored JSON, so they all write the same."""
    if dict_.get(MARKER) == SCHEMA_VERSION:
        return 0
    changed = 0
    for key in list(dict_.keys()):
        if not key.startswith("s:"):
            continue
        raw = dict_.get(key)
        new = migrate_json(raw) if raw is not None else None
        if new is not None:
            for entry, value in new[1].items():
                if dict_.get(entry) is None:
                    dict_.put(entry, value)
            dict_.put(key, new[0])
            changed += 1
    try:
        volume.reload()
    except Exception:  # reload fails while files are open; reading may still work
        log.debug("volume reload failed", exc_info=True)
    files = sorted(root.glob("s_*.json")) if root.exists() else []
    for path in files:
        new = migrate_json(path.read_text())
        if new is not None:
            for entry, value in new[1].items():
                extra_path = root / f"{entry.replace(':', '_')}.json"
                if not extra_path.exists():
                    extra_path.write_text(value)
            path.write_text(new[0])
            changed += 1
    if files:
        volume.commit()
    dict_.put(MARKER, SCHEMA_VERSION)
    log.info("migrated %d stored session entries to schema version %d", changed, SCHEMA_VERSION)
    return changed
