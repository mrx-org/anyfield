"""The call log as tools (calllog.py): read it (`get_session_log`), add to it
(`log_event`) and show it (`open_log_viewer`, also a workspace panel)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from fastmcp.exceptions import ToolError
from pydantic import Field

from . import calllog
from .args import SessionKey
from .calllog import CallLog
from .projects import Projects, current_actor

LOG_APP_URI = "ui://anyfield/log-viewer.html"
MAX_MESSAGE = 500


def register(
    mcp: FastMCP,
    log: CallLog,
    projects: Projects,
    *,
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    app_html: Callable[[str, str, str], None],
) -> None:
    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_session_log(
        session_key: SessionKey,
        cursor: Annotated[
            str | None,
            Field(
                description="`cursor` of the last answer: only what is new or changed since (to follow live)"
            ),
        ] = None,
        before: Annotated[
            int | None, Field(description="`older` of an answer: the entries before those (paging back)")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=calllog.MAX_READ, description="About this many entries")] = 100,
        all_sessions: Annotated[
            bool, Field(description="All sessions of the project, not only this one")
        ] = False,
        tool: Annotated[
            str | None, Field(description="Only calls of this tool (or events of this kind)")
        ] = None,
        actor: Annotated[
            str | None, Field(description="Only calls whose actor contains this, e.g. anyfield-web")
        ] = None,
        errors_only: bool = False,
    ) -> dict[str, Any]:
        """What happened in the session, for debugging: every tool call made for it, by
        the user (website, MCP Apps) or an AI, and events the UI reported, oldest first.

        A call: `time`, `end`, `tool`, `args` (without the key), `actor` (as in the
        history), `app` and `instance` (which anyfield app, which page), `ms`, `rev`,
        `change` (keys of the state it changed) and `node` (the state in the history it
        led to: get_state(at=node)), `gateway` (the MRX gateway calls it made, with
        duration and error), `error` (and `stack` for unexpected ones). The same call
        repeated within seconds (e.g. dragging the FOV box) is one entry with `count`.
        An event: `event` (error, warning, info, action), `message`, `detail`.
        Polls are left out. Kept for a few days at most.

        To follow live, call again with the answer's `cursor`: entries whose `id` you
        have replace the old ones."""
        s = await projects.session(session_key)
        keep = calllog.matches(None if all_sessions else s.key, tool, actor, errors_only)
        try:
            return await log.read(s.project, cursor=cursor, before=before, limit=limit, keep=keep)
        except ValueError as e:
            raise ToolError(str(e)) from e

    @mcp.tool
    async def log_event(
        session_key: SessionKey,
        event: Literal["error", "warning", "info", "action"],
        message: Annotated[str, Field(max_length=MAX_MESSAGE)],
        detail: Annotated[Any, Field(description="Optional: any JSON (cut to 2000 characters)")] = None,
    ) -> dict[str, Any]:
        """Add an event to the session's log (get_session_log): anyfield's UI reports what
        happens without a tool call there, e.g. a view that failed to load or a plane
        the user switched to. An AI may note what it is about to try. Returns the entry."""
        s = await projects.session(session_key)
        return await calllog.record_event(log, s.project, s.key, event, message, detail, current_actor)

    @mcp.tool(app=AppConfig(resource_uri=LOG_APP_URI), annotations={"readOnlyHint": True})
    async def open_log_viewer(session_key: SessionKey) -> dict[str, Any]:
        """Show the session's log (get_session_log) live: every tool call, who made it
        (user or AI), what it changed, how long it took and its errors, with filters.
        In clients without MCP Apps this returns the session."""
        return await opened(session_key)

    app_html(LOG_APP_URI, "Log viewer", "log-viewer-app.html")
