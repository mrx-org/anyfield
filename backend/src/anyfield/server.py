"""The anyfield MCP server: small UI tools (phantom, FOV planner), optionally
bound to a session whose state is a small JSON. Browser, MCP App and AI all use
the same tools. Every tool needs a login; a session key gives access to that session."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig, ResourceCSP
from fastmcp.exceptions import ToolError
from pydantic import Field, ValidationError
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from . import (
    agent,
    calllog,
    chat_tools,
    feedback,
    file_tools,
    history_tools,
    log_tools,
    measure_tools,
    phantom_tools,
    project_tools,
    seq_tools,
    wiki_tools,
)
from . import fov as fov_ops
from . import layout as layout_ops
from . import settings as user_settings
from .args import ExpectedRev, OptionalSessionKey, SessionKey, Vec3Arg
from .auth import AuthProvider, require_user
from .cache import FreshnessMiddleware
from .calllog import KV, CallLog, CallLogMiddleware, MemoryKV
from .file_tools import UserFiles
from .gateway import GATEWAY_URL, GatewayClient
from .measurements import Measurements
from .migrations import LAYOUT_VERSION, migrate_layout_json
from .models import (
    AbsoluteFov,
    FileRef,
    FovChoice,
    FovTransform,
    Layout,
    PhantomChoice,
    Project,
    RelativeFov,
    Sequence,
    Session,
    SourcesFile,
    State,
    Vec3,
    merge_patch,
)
from .phantoms import PROPERTY_KEYS, Catalog, PhantomMaps
from .project_files import ProjectFiles
from .projects import Projects, current_actor, session_view
from .protocol import PY_MIME
from .runner import Call, JobTools, OnProgress, Runner, TaskRunner
from .seq_geometry import SequenceGeometry
from .sequences import SequenceCatalog, SequenceError, read_cas, read_cas_bytes
from .status import GatewayStatus
from .store import SessionStore

log = logging.getLogger(__name__)

FOV_APP_URI = "ui://anyfield/fov-planner.html"
FOV_VIEWER_APP_URI = "ui://anyfield/fov-viewer.html"
STATE_APP_URI = "ui://anyfield/state.html"
WORKSPACE_APP_URI = "ui://anyfield/workspace.html"
WORKSPACE_DESCRIPTION = (
    "Show anyfield's workspace: several tools in panels (tabs, side by side or one above "
    "the other) that the user arranges, adds and closes; e.g. to present a result with the "
    "viewer and the planner side by side. The arrangement belongs to the logged-in user and "
    "this session (`get_layout`, `set_layout`); it is not part of the session state, so undo "
    "and goto_state do not move panels. Shape of `layout` (null: the default arrangement): "
    '{"root": node}, a node is a split {"split": "row"|"column", "children": [nodes], '
    '"sizes": [fractions]} or a stack of tabs {"tabs": [{"id"?, "tool", "options"?}], '
    '"active": index}. {"root": null} is an empty workspace. Tools: '
    + ", ".join(layout_ops.TOOLS)
    + ' (their open_* tool without `open_`; options as there, e.g. file_explorer {"mode": '
    '"sequence"}). Panel ids are given by the server if left out. With a session, pass '
    "`layout` to store it for the logged-in user and open the workspace (or call set_layout, "
    "then open_workspace). Without a session the layout is only the starting view, returned "
    "next to the state, and is not stored. In clients without MCP Apps this returns the session or the state."
)
MAX_MATRIX = 1024
# The page is checked on every load (it names the assets of the current build); the
# assets have the hash of their content in their name, so they never change.
PAGE_CACHE = {"Cache-Control": "no-cache"}
ASSET_CACHE = {"Cache-Control": "public, max-age=31536000, immutable"}


def build(
    store: SessionStore,
    base_url: str,
    *,
    auth: AuthProvider | None = None,
    static_dir: Path | None = None,
    catalog: Catalog | None = None,
    maps: PhantomMaps | None = None,
    gateway: GatewayClient | None = None,
    files: UserFiles | None = None,
    project_files: ProjectFiles | None = None,
    sequences: SequenceCatalog | None = None,
    wiki: wiki_tools.Wiki | None = None,
    call_log: CallLog | None = None,
    feedback_box: feedback.FeedbackBox | None = None,
    gateway_cache: KV | None = None,
    gateway_status: GatewayStatus | None = None,
    read_bytes: Callable[[str, int], Awaitable[bytes]] | None = None,
    measure_kv: KV | None = None,
    measure_runner: Runner | None = None,
    measure_call: Call | None = None,
) -> FastMCP:
    """`gateway` serves the phantom catalog, CAS phantoms, maps and the user's
    files; tests pass `catalog`, `maps` and `files` instead. `project_files`: keeps the
    files of the projects at the gateway (default: with `gateway`; tests). `sequences`: the
    sequence sources, `wiki`: the knowledge base (tests; else from the gateway). `feedback_box`: where
    send_feedback puts feedback (default: in memory). `gateway_cache`: where the
    last known catalog answers outlive the container (cache.py; default: memory).
    `measure_kv`: the measurements' records (default: memory); `measure_runner`:
    where a long measurement runs (runner.py; default: a task of this process);
    `measure_call`: the gateway for measurements (tests; default: `gateway`)."""
    base_url = base_url.rstrip("/")
    # Gateway calls are listed in the log entry of the tool call they are made for
    status = gateway_status or GatewayStatus(gateway.url if gateway else None)
    call = calllog.traced(status.track(gateway.call_tool)) if gateway else None
    gateway_cache = gateway_cache or MemoryKV()
    catalog = catalog or Catalog(call, store=gateway_cache)
    maps = maps or PhantomMaps(call)
    files = files or UserFiles(call, gateway.url if gateway else GATEWAY_URL)
    sequences = sequences or SequenceCatalog(
        call, store=gateway_cache, read=read_cas(gateway.url) if gateway else None
    )
    if wiki is None:
        # The images of the notes come as content of the answer, not as links
        with_images = partial(gateway.call_tool, images=True) if gateway else None
        wiki_call = calllog.traced(status.track(with_images)) if with_images else None
        wiki = wiki_tools.Wiki(wiki_call, store=gateway_cache)
    geometry = SequenceGeometry(sequences, maps, call, read_cas_bytes(gateway.url) if gateway else read_bytes)
    # The gateway for a measurement's job: untraced (it outlives the tool call that
    # starts it), with the tool's progress notifications
    job_call = status.track(gateway.call_tool) if gateway else measure_call
    measure_call = calllog.traced(measure_call) if measure_call else call
    mcp = FastMCP(
        "anyfield",
        instructions=(
            "anyfield is the user interface for planning virtual MRI scans: small tools to choose a "
            "phantom, view it, plan the field of view (FOV) and choose a sequence. Every UI tool works "
            "without a session (the user's choice comes back to the chat) or with a `session_key`: then the choice is "
            "stored in the session's state, a small JSON (`get_state`, `patch_state`), and the user "
            "sees changes in the browser within a second, and vice versa. The workspace arrangement "
            "is separate (`get_layout`, `set_layout`): per logged-in user and per session, not in "
            "the state, so undo does not move panels. A session belongs to a project "
            "and points into its history, a tree of states: every change is committed automatically "
            "(undo, redo, goto_state, get_history; create_session branches off). Every tool needs a "
            "login; a session key gives access to that session, also to someone it was shared with. "
            "Coordinates are world RAS in mm."
        ),
        auth=auth,
    )
    if project_files is None and gateway is not None and call is not None:
        project_files = ProjectFiles(call, gateway.url)

    async def initial() -> State:
        """A new project's state: the default sequence sources, stored in the CAS
        (without them, e.g. no gateway, the state leaves them to the default)."""
        try:
            return State(sources=SourcesFile(sha256=await sequences.default_file()))
        except Exception:  # a project is created anyway
            log.warning("could not store the default sequence sources", exc_info=True)
            return State()

    projects = Projects(store, project_files, initial)
    call_log = call_log or CallLog(MemoryKV())

    async def project_of(key: str) -> str | None:
        s = await store.get(key)
        return s.project if s else None

    mcp.add_middleware(CallLogMiddleware(call_log, project_of, current_actor))
    mcp.add_middleware(FreshnessMiddleware())

    def public(s: Session, project: Project | None = None) -> dict[str, Any]:
        return session_view(s, base_url, project)

    async def load(key: str) -> Session:
        return await projects.session(key)

    async def full(s: Session) -> dict[str, Any]:
        """The session with its project's name."""
        return public(s, await store.get_project(s.project))

    async def checked(old: State, new: State) -> State:
        """Validate a new state against the old one: FOV limits, known phantom and property."""
        try:
            fov = fov_ops.check_choice(new.fov)
        except ValueError as e:
            raise ToolError(str(e)) from e
        if any(not (1 <= m <= MAX_MATRIX) for m in new.matrix):
            raise ToolError(f"matrix values must be in [1, {MAX_MATRIX}]")
        # A CAS phantom needs no check: its hash is the permission
        if isinstance(new.phantom, PhantomChoice) and new.phantom != old.phantom:
            await phantom_tools.check(catalog, new.phantom.collection, new.phantom.name)
        # Another phantom has other tissues: unless they were chosen with it, show all
        if new.phantom != old.phantom and new.tissues == old.tissues:
            new = new.model_copy(update={"tissues": None})
        if new.view.property not in PROPERTY_KEYS:
            raise ToolError(f"Unknown property {new.view.property!r}. Known: {', '.join(PROPERTY_KEYS)}")
        new = await seq_tools.check(sequences, old, new)
        return new.model_copy(update={"fov": fov})

    async def change(
        session_key: str,
        fn: Callable[[State], State],
        expected_rev: int | None = None,
        *,
        mergeable: bool = True,
        link_later: bool = False,
    ) -> Session:
        """Apply `fn` to a session's state (validated) and commit it to the project's
        history (projects.Projects.change)."""
        return await projects.change(
            session_key, fn, checked, expected_rev, mergeable=mergeable, link_later=link_later
        )

    def html(uri: str, name: str, file: str) -> None:
        app_html(mcp, uri, name, file, base_url, static_dir)

    # --- Projects and their sessions, the history -----------------------------

    project_tools.register(mcp, projects, call_log, base_url=base_url, full=full, app_html=html)
    history_tools.register(mcp, projects, full=full, opened=lambda key: opened(key), app_html=html)

    # --- Session state (session key only) ------------------------------------

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_state(
        session_key: SessionKey,
        known_rev: Annotated[
            int | None, Field(description="Last revision the caller has; if unchanged, only {rev, unchanged}")
        ] = None,
        at: Annotated[
            str | None,
            Field(
                description="Hash of an earlier state (get_history): return that state instead, without going there"
            ),
        ] = None,
    ) -> dict[str, Any]:
        """A session: name, its project, revision, the state it is at (`head`) with the
        state itself (phantom, view, fov, matrix, sequence) and the link to
        open it in the browser. The workspace arrangement is `get_layout`, not part of
        the state. With `at`: any state of the project's history."""
        session = await load(session_key)
        if at is not None:
            node = await projects.node(session.project, at)
            return {
                "hash": node.hash,
                "parent": node.parent,
                "change": node.change,
                "actor": node.actor,
                "time": node.time,
                "state": node.state.model_dump(),
            }
        if known_rev is not None and known_rev == session.rev:
            return {"rev": session.rev, "unchanged": True}
        return await full(session)

    @mcp.tool
    async def patch_state(
        session_key: SessionKey,
        patch: Annotated[
            dict[str, Any],
            Field(
                description="JSON Merge Patch (RFC 7386) on the state, e.g. "
                '{"view": {"property": "T1"}, "matrix": [256, 256, 1]}; '
                '{"phantom": null} selects the default phantom'
            ),
        ],
        expected_rev: ExpectedRev = None,
    ) -> dict[str, Any]:
        """Change several parts of a session's state at once (a new state in its history).
        The workspace arrangement is not part of the state: `set_layout`. Returns the session."""
        if "layout" in patch:
            raise ToolError(
                "The workspace arrangement is not part of the session state. "
                "Set it with set_layout, or pass it to open_workspace."
            )
        session = await change(
            session_key,
            lambda st: State.model_validate(merge_patch(st.model_dump(), patch)),
            expected_rev,
        )
        return await full(session)

    @mcp.tool(app=AppConfig(resource_uri=STATE_APP_URI), annotations={"readOnlyHint": True})
    async def open_state(session_key: SessionKey) -> dict[str, Any]:
        """Show the session's state as JSON for the user to edit: "Update" sends the
        changes (patch_state, rejected with the reason if they do not validate or the
        session changed meanwhile), "Reload" drops them and loads the current state.
        In clients without MCP Apps this returns the session and the web link."""
        return await opened(session_key)

    app_html(mcp, STATE_APP_URI, "State", "state-app.html", base_url, static_dir)

    # --- The log of the session's tool calls ---------------------------------

    log_tools.register(
        mcp,
        call_log,
        projects,
        opened=lambda key: opened(key),
        app_html=html,
    )

    # --- Feedback to the team --------------------------------------------------

    feedback.register(
        mcp,
        feedback_box if feedback_box is not None else feedback.MemoryFeedback(),
        projects,
        call_log,
        opened=lambda key: opened(key),
        app_html=html,
    )

    # --- Wiki (the gateway's knowledge base) ------------------------------------

    wiki_tools.register(mcp, wiki, opened=lambda key: opened(key), app_html=html)

    # --- Workspace arrangement (per user and session, not in the state) -----

    def parsed_layout(layout: dict[str, Any] | None) -> dict[str, Any] | None:
        """`layout` normalized, or None for the default arrangement. LayoutError as ToolError."""
        if layout is None:
            return None
        try:
            return layout_ops.normalize(Layout.model_validate(layout)).model_dump()
        except (layout_ops.LayoutError, ValidationError) as e:
            raise ToolError(str(e)) from e

    async def write_layout(session_key: str, layout: dict[str, Any] | None) -> dict[str, Any]:
        """Store this user's layout for the session, normalized."""
        await load(session_key)
        normalized = parsed_layout(layout)
        user = require_user()
        await store.put_workspace(
            user.id,
            session_key,
            None if normalized is None else json.dumps({**normalized, "version": LAYOUT_VERSION}),
        )
        return {"layout": normalized}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_layout(session_key: SessionKey) -> dict[str, Any]:
        """This user's arrangement of the workspace for this session. Not part of the
        session state: undo and goto_state do not change it. `layout` null: the default
        arrangement; `{"root": null}`: an empty workspace."""
        await load(session_key)
        user = require_user()
        raw = await store.get_workspace(user.id, session_key)
        if raw is None:
            return {"layout": None}
        migrated = migrate_layout_json(raw)
        if migrated is not None:
            raw = migrated
            await store.put_workspace(user.id, session_key, raw)
        layout = json.loads(raw)
        layout.pop("version", None)
        return {"layout": layout}

    @mcp.tool
    async def set_layout(
        session_key: SessionKey,
        layout: Annotated[
            dict[str, Any] | None,
            Field(
                description="The arrangement (the shape `open_workspace` describes), or null for "
                'the default. {"root": null} is an empty workspace'
            ),
        ],
    ) -> dict[str, Any]:
        """Replace this user's workspace arrangement for this session and return it
        normalized (panel ids filled in). Does not change the session or its history."""
        return await write_layout(session_key, layout)

    # --- Workspace: several tools in panels ---------------------------------

    @mcp.tool(app=AppConfig(resource_uri=WORKSPACE_APP_URI), description=WORKSPACE_DESCRIPTION)
    async def open_workspace(
        session_key: OptionalSessionKey = None,
        layout: Annotated[
            dict[str, Any] | None,
            Field(
                description="Arrangement to show (shape in the tool description). With a session "
                "it is stored for the logged-in user and the workspace opens on it; without one "
                "it is only the starting view and is not stored. Leave it out for the stored or "
                "the default arrangement"
            ),
        ] = None,
    ) -> dict[str, Any]:
        # Description: WORKSPACE_DESCRIPTION (it names the tools)
        if session_key is not None:
            result = await opened(session_key)
            if layout is not None:
                result = {**result, **(await write_layout(session_key, layout))}
            return result
        return {"key": None, "state": State().model_dump(), "layout": parsed_layout(layout)}

    app_html(mcp, WORKSPACE_APP_URI, "Workspace", "workspace-app.html", base_url, static_dir)

    # --- FOV planner ---------------------------------------------------------

    async def change_fov(
        session_key: str, fn, expected_rev: int | None, warnings: list[str] | None = None
    ) -> dict[str, Any]:
        session = await change(
            session_key, lambda st: st.model_copy(update={"fov": fn(st.fov)}), expected_rev
        )
        fov = session.state.fov
        return {
            "rev": session.rev,
            "fov": fov.model_dump(),
            "summary": fov_ops.describe_choice(fov),
            "warnings": warnings or [],
        }

    async def base_size(session_key: str) -> tuple[Vec3, list[str]]:
        """The size of the session's sequence's own FoV (for a change that needs it)."""
        seq = (await load(session_key)).state.sequence
        try:
            base = await geometry.base(seq)
        except SequenceError as e:
            raise ToolError(f"The sequence's FoV is needed for this and could not be found: {e}") from e
        return tuple(base["size_mm"]), list(base["warnings"])  # type: ignore[return-value]

    @mcp.tool
    async def set_fov(
        session_key: SessionKey,
        center_mm: Annotated[Vec3Arg | None, Field(description="Center (x, y, z) in world mm")] = None,
        rotation_deg: Annotated[
            Vec3Arg | None, Field(description="Rotation about x, then y, then z, in degrees")
        ] = None,
        size_mm: Annotated[
            Vec3Arg | None, Field(description="Edge lengths (x, y, z) of the box in mm")
        ] = None,
        expected_rev: ExpectedRev = None,
    ) -> dict[str, Any]:
        """Set the user's FoV as a box (world coordinates); fields left out stay as they
        are. In absolute mode this is the box. In relative mode (the default) the
        centre is the transform's shift and the rotation its rotation; a size scales
        the sequence's own FoV uniformly (geometric mean of the ratios: a warning if
        they differ - use set_fov_mode('absolute') for a box of any size)."""
        warnings: list[str] = []
        st = (await load(session_key)).state
        if size_mm is not None and any(not (0 < s <= fov_ops.MAX_SIZE_MM) for s in size_mm):
            raise ToolError(f"size_mm must be in (0, {fov_ops.MAX_SIZE_MM:g}] mm")
        if isinstance(st.fov, RelativeFov) and size_mm is not None:
            base, warnings = await base_size(session_key)
            scale, non_uniform = fov_ops.scale_of(_v(size_mm), base)  # type: ignore[arg-type]
            if non_uniform:
                warnings.append(
                    f"Relative mode scales uniformly: the geometric mean {scale:.4g} of the sizes is used."
                )
        else:
            scale = None

        def put(f: FovChoice) -> FovChoice:
            if isinstance(f, AbsoluteFov):
                return AbsoluteFov(box=fov_ops.set_fov(f.box, _v(center_mm), _v(rotation_deg), _v(size_mm)))
            t = f.transform
            return RelativeFov(
                transform=FovTransform(
                    position_mm=_v(center_mm) or t.position_mm,
                    rotation_deg=_v(rotation_deg) or t.rotation_deg,
                    scale=scale if scale is not None else t.scale,
                )
            )

        return await change_fov(session_key, put, expected_rev, warnings)

    @mcp.tool
    async def set_fov_transform(
        session_key: SessionKey,
        position_mm: Annotated[
            Vec3Arg | None, Field(description="Shift (x, y, z) of the FoV in world mm")
        ] = None,
        rotation_deg: Annotated[
            Vec3Arg | None, Field(description="Rotation about x, then y, then z, in degrees")
        ] = None,
        scale: Annotated[float | None, Field(gt=0, description="Uniform scale of the sequence's FoV")] = None,
        expected_rev: ExpectedRev = None,
    ) -> dict[str, Any]:
        """Set the FoV relative to the sequence's own: the transform the sequence is
        loaded with, as on a scanner (shift, rotation, uniform scale). Switches to
        relative mode; fields left out stay as they are (from an absolute box: its
        centre, rotation and the geometric mean of its scale)."""
        warnings: list[str] = []
        st = (await load(session_key)).state
        current = st.fov
        if isinstance(current, AbsoluteFov):
            base, warnings = await base_size(session_key)
            current, _ = fov_ops.with_mode(current, "relative", base)
        assert isinstance(current, RelativeFov)
        t = current.transform
        new = RelativeFov(
            transform=FovTransform(
                position_mm=_v(position_mm) or t.position_mm,
                rotation_deg=_v(rotation_deg) or t.rotation_deg,
                scale=scale if scale is not None else t.scale,
            )
        )
        return await change_fov(session_key, lambda _f: new, expected_rev, warnings)

    @mcp.tool
    async def set_fov_mode(
        session_key: SessionKey,
        mode: Annotated[
            Literal["relative", "absolute"],
            Field(description="relative: a transform of the sequence's FoV; absolute: a box"),
        ],
        expected_rev: ExpectedRev = None,
    ) -> dict[str, Any]:
        """Switch how the user's FoV is kept, keeping its box where possible:
        absolute starts from the box the relative FoV gives; relative takes the
        transform of the box (a scale that differs per axis becomes its geometric
        mean, with a warning)."""
        base, warnings = await base_size(session_key)
        st = (await load(session_key)).state
        new, non_uniform = fov_ops.with_mode(st.fov, mode, base)
        if non_uniform:
            warnings.append("The box's scale differed per axis: relative mode uses its geometric mean.")
        return await change_fov(session_key, lambda _f: new, expected_rev, warnings)

    @mcp.tool
    async def move_fov(
        session_key: SessionKey,
        delta_mm: Annotated[Vec3Arg, Field(description="Shift (x, y, z) in world mm")],
        expected_rev: ExpectedRev = None,
    ) -> dict[str, Any]:
        """Shift the field of view by a vector in world coordinates (either mode)."""
        return await change_fov(session_key, lambda f: fov_ops.move_choice(f, _v(delta_mm)), expected_rev)

    @mcp.tool
    async def rotate_fov(
        session_key: SessionKey,
        delta_deg: Annotated[Vec3Arg, Field(description="Degrees added to the rotation about x, y, z")],
        expected_rev: ExpectedRev = None,
    ) -> dict[str, Any]:
        """Rotate the field of view: adds to its rotation angles (either mode)."""
        return await change_fov(session_key, lambda f: fov_ops.rotate_choice(f, _v(delta_deg)), expected_rev)

    @mcp.tool(app=AppConfig(resource_uri=FOV_APP_URI), annotations={"readOnlyHint": True})
    async def open_fov_planner(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show the FOV planner: sliders for the FOV box (position, rotation, size)
        and its matrix, with a preview of the phantom resliced onto that grid to fold
        out. With a session it edits the session's FOV; without one the user plans
        locally and sends the result back to the chat. In clients without MCP Apps
        this returns the state and the web link."""
        return await opened(session_key)

    @mcp.tool(app=AppConfig(resource_uri=FOV_VIEWER_APP_URI), annotations={"readOnlyHint": True})
    async def open_fov_viewer(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show the visual FOV planner: the phantom with the FOV box, which the user
        moves, turns and resizes with the mouse (Ctrl + drag, Ctrl + right drag,
        Ctrl + wheel). With a session it edits the session's FOV; without one the user
        plans locally and sends the result back to the chat. The sliders are
        open_fov_planner. In clients without MCP Apps this returns the state and the web link."""
        return await opened(session_key)

    async def opened(session_key: str | None) -> dict[str, Any]:
        """What every open_* tool returns (the app opens on it): with a session the
        session (`key`, `name`, `rev`, `state`, `web_url`, ...), without one `key: None`
        and the `state` to start from. A tool adds its own data under its own key
        (e.g. `files`)."""
        if session_key:
            return await full(await load(session_key))
        return {"key": None, "state": State().model_dump()}

    app_html(mcp, FOV_APP_URI, "FOV planner", "fov-app.html", base_url, static_dir)
    app_html(mcp, FOV_VIEWER_APP_URI, "FOV viewer", "fov-viewer-app.html", base_url, static_dir)

    # --- Phantoms (BIfTI): a separate tool ----------------------------------

    file_tools.register(mcp, files, opened=opened, base_url=base_url, static_dir=static_dir)

    phantom_tools.register(
        mcp,
        phantom_tools.Ctx(base_url=base_url, change=change, public=public, opened=opened),
        catalog=catalog,
        maps=maps,
        files=files,
        static_dir=static_dir,
    )

    async def measurement_protocol(seq: Sequence, context: dict[str, Any]) -> FileRef:
        """A measurement's protocol script, stored in the CAS (protocol.py)."""
        prot, sha = await sequences.protocol(seq, context)
        return FileRef(sha256=sha, url=files.download_url(sha), file_name=prot.file_name, mime=PY_MIME)

    seq_tools.register(
        mcp,
        phantom_tools.Ctx(base_url=base_url, change=change, public=public, opened=opened),
        catalog=sequences,
        geometry=geometry,
        files=files,
        load=load,
        static_dir=static_dir,
    )

    # The chat panel's chats: per user and session in the store, like the layout (chat_tools.py)
    chat_tools.register(mcp, store, load=load)

    measure_kv = measure_kv or MemoryKV()
    if measure_runner is None and job_call is not None:
        progress_call = job_call

        async def job_gateway(name: str, args: dict[str, Any], on_progress: OnProgress | None) -> Any:
            return await progress_call(name, args, progress=on_progress)

        measure_runner = TaskRunner(JobTools(job_gateway, measure_kv, geometry.prepare, measurement_protocol))

    measure_tools.register(
        mcp,
        Measurements(
            measure_kv,
            measure_runner,
            measure_call,
            projects,
            change,
            geometry.prepare,
            measurement_protocol,
        ),
        opened=opened,
        full=full,
        app_html=html,
    )

    user_settings.register(mcp, store)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_server_status() -> dict[str, Any]:
        """Whether the MRX gateway (phantoms, sequences, files) is up: `gateway` is
        running, starting (its calls wait until it is), idle (stopped, the next call
        starts it) or unknown. Asking also wakes it up. For the UI's notice; a tool
        call that needs the gateway waits for it anyway."""
        return await status.get()

    # --- HTTP routes ----------------------------------------------------------

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> Response:
        return JSONResponse({"ok": True})

    # The AI chat of the web app: a proxy to Cursor's Cloud Agents (agent.py)
    agent.register(mcp, base_url, auth)

    base_host = urlsplit(base_url).netloc

    async def index(request: Request) -> Response:
        # Login only works on the base URL: it is the token audience, and the
        # browser's origin must be allowed at AuthKit. Send other hosts (the
        # modal.run URL) there. The host is the public one (`ForwardedHeaders`),
        # so requests through the Cloudflare worker are not redirected again.
        if request.url.netloc != base_host:
            target = base_url + request.url.path + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(target, status_code=308)
        page = static_dir / "index.html" if static_dir else None
        if page and page.exists():
            return FileResponse(page, headers=PAGE_CACHE)
        return HTMLResponse("<!doctype html><p>anyfield: frontend not built.</p>", headers=PAGE_CACHE)

    mcp.custom_route("/", methods=["GET"])(index)
    mcp.custom_route("/s/{key}", methods=["GET"])(index)
    mcp._anyfield_static_dir = static_dir  # read by http_app below
    return mcp


def app_html(mcp: FastMCP, uri: str, name: str, file: str, base_url: str, static_dir: Path | None) -> None:
    """Register an MCP App's HTML (a single-file build in `static_dir`) as resource `uri`."""

    @mcp.resource(
        uri,
        name=name,
        # No border from the host: the app fills the chat's card itself
        app=AppConfig(
            csp=ResourceCSP(
                connect_domains=[base_url, GATEWAY_URL], resource_domains=[base_url, GATEWAY_URL]
            ),
            prefers_border=False,
        ),
    )
    def html() -> str:
        path = static_dir / file if static_dir else None
        if path and path.exists():
            return path.read_text()
        return f"<!doctype html><p>{name} not built (frontend/dist missing).</p>"


def http_app(mcp: FastMCP):
    """ASGI app: `/mcp` (a login for every request), OAuth routes, web app."""
    app = mcp.http_app(path="/mcp", stateless_http=True, middleware=_middleware())
    static_dir = getattr(mcp, "_anyfield_static_dir", None)
    if static_dir and (static_dir / "assets").exists():
        app.routes.append(Mount("/assets", ImmutableFiles(directory=static_dir / "assets")))
    return app


class ImmutableFiles(StaticFiles):
    """Static files cached for good (the build hashes their names); a missing one is not."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            response.headers.update(ASSET_CACHE)
        return response


def _v(v: list[float] | None) -> Vec3 | None:
    return None if v is None else (v[0], v[1], v[2])


class ForwardedHeaders:
    """Behind the Cloudflare worker, requests arrive for the modal.run host.
    Take the public host from X-Forwarded-Host, else X-Original-Host, and the
    scheme from X-Forwarded-Proto (first line and entry each), so `request.url`
    and everything built from it shows the public URL. Without the headers
    nothing changes.

    Modal's proxy drops X-Forwarded-Host/-Proto (scheme is https there anyway),
    so the worker must also send X-Original-Host."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers: dict[bytes, bytes] = {}
            for k, v in scope["headers"]:
                headers.setdefault(k.lower(), v)
            host = _first(headers.get(b"x-forwarded-host")) or _first(headers.get(b"x-original-host"))
            proto = _first(headers.get(b"x-forwarded-proto"))
            if host or proto:
                scope = dict(scope)
                if host:
                    scope["headers"] = [(k, v) for k, v in scope["headers"] if k.lower() != b"host"]
                    scope["headers"].append((b"host", host.encode("latin-1")))
                if proto:
                    ws = scope["type"] == "websocket"
                    scope["scheme"] = {"https": "wss" if ws else "https", "http": "ws" if ws else "http"}.get(
                        proto.lower(), scope.get("scheme", "http")
                    )
        await self.app(scope, receive, send)


def _first(value: bytes | None) -> str:
    return value.decode("latin-1").split(",")[0].strip() if value else ""


def _middleware() -> list[Middleware]:
    return [
        Middleware(ForwardedHeaders),
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["GET", "POST", "OPTIONS", "DELETE"],
            allow_headers=["*"],
            expose_headers=["Mcp-Session-Id", "WWW-Authenticate"],
        ),
    ]
