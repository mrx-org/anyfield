"""The history of a session's project as tools: read it (`get_history`), move the
session in it (`undo`, `redo`, `goto_state`) and show it (`open_history`). The logic
is in projects.py and history.py."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from pydantic import Field

from . import history
from .args import SessionKey
from .models import Session
from .projects import Projects

HISTORY_APP_URI = "ui://anyfield/history.html"
Steps = Annotated[int, Field(ge=1, le=1000)]


def register(
    mcp: FastMCP,
    projects: Projects,
    *,
    full: Callable[[Session], Awaitable[dict[str, Any]]],
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    app_html: Callable[[str, str, str], None],
) -> None:
    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_history(
        session_key: SessionKey,
        limit: Annotated[
            int, Field(ge=1, le=5000, description="At most this many states, newest first")
        ] = 200,
    ) -> dict[str, Any]:
        """The tree of states of the session's project, newest first: per state its
        `hash`, `parent`, `change` (the keys that changed, e.g. fov.center_mm), `actor`
        and `time`; the `leaves` (ends of branches) and the `sessions` with the state
        each is at (`head`). This session is `session`. Changes are committed
        automatically (several of the same change in a row are one state)."""
        s = await projects.session(session_key)
        return history.tree(await projects.project(s.project), s, limit)

    @mcp.tool
    async def undo(session_key: SessionKey, steps: Steps = 1) -> dict[str, Any]:
        """Undo: move the session back `steps` states in its history. Nothing is lost:
        redo goes forward again; a change after an undo starts a new branch."""
        return await full(await projects.undo(session_key, steps))

    @mcp.tool
    async def redo(session_key: SessionKey, steps: Steps = 1) -> dict[str, Any]:
        """Redo: move the session forward `steps` states (at a branch: the one it came
        back from, else the newest)."""
        return await full(await projects.redo(session_key, steps))

    @mcp.tool
    async def goto_state(
        session_key: SessionKey,
        state: Annotated[str, Field(description="Hash of a state of the project (get_history)")],
    ) -> dict[str, Any]:
        """Move the session to any state of its project's history (other sessions stay)."""
        return await full(await projects.goto(session_key, state))

    @mcp.tool(app=AppConfig(resource_uri=HISTORY_APP_URI), annotations={"readOnlyHint": True})
    async def open_history(
        session_key: SessionKey,
        sessions: Annotated[
            bool,
            Field(
                description="Let the user switch to another session of the project and branch off. "
                "False keeps the user on this session, e.g. so that they see what you see"
            ),
        ] = True,
    ) -> dict[str, Any]:
        """Show the history of the session's project as a tree, the sessions as coloured
        markers: undo, redo, a click jumps to a state; with `sessions` also switching to
        another session and branching off. In clients without MCP Apps this returns
        the session."""
        return await opened(session_key)

    app_html(HISTORY_APP_URI, "History", "history-app.html")
