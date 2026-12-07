"""Projects and their sessions as tools. Projects (list, create, rename, delete) need
a login (auth.LOGIN_TOOLS); the sessions of a project only a session key. The logic
is in projects.py."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from pydantic import Field

from .args import SessionKey
from .auth import require_user
from .calllog import CallLog
from .models import Project, Session
from .projects import Projects, project_summary, session_view

ProjectId = Annotated[str, Field(description="Project id (list_projects)")]


def register(
    mcp: FastMCP,
    projects: Projects,
    call_log: CallLog,
    *,
    base_url: str,
    full: Callable[[Session], Awaitable[dict[str, Any]]],
) -> None:
    def summary(p: Project) -> dict[str, Any]:
        return project_summary(p, base_url)

    # --- Projects (login required, see auth.LOGIN_TOOLS) ----------------------

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_projects() -> list[dict[str, Any]]:
        """List the projects of the logged-in user, most recently changed first, each with
        its sessions (key, name, color; most recently changed first). A project without
        a session gets one (`default`, on its newest state)."""
        user = require_user()
        return [summary(p) for p in await projects.owned_projects(user.id)]

    @mcp.tool
    async def create_project(name: str = "New project") -> dict[str, Any]:
        """Create a project owned by the logged-in user, with one session `default`.
        Returns that session: its key opens it and every other tool takes it; anybody
        who has the key can open and change the session, so it can be shared."""
        user = require_user()
        project, session = await projects.create_owned(name, user.id)
        return session_view(session, base_url, project)

    @mcp.tool
    async def rename_project(project_id: ProjectId, name: str) -> dict[str, Any]:
        """Rename a project of the logged-in user."""
        user = require_user()
        return summary(await projects.rename_project(project_id, user.id, name))

    @mcp.tool(annotations={"destructiveHint": True})
    async def delete_project(project_id: ProjectId) -> str:
        """Delete a project of the logged-in user with all its states and sessions: their
        keys stop working."""
        user = require_user()
        project = await projects.delete_owned(project_id, user.id, lambda p: call_log.delete(p.id))
        return f"Deleted project '{project.name}'."

    # --- Sessions of a project (session key only) -----------------------------

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_sessions(session_key: SessionKey) -> dict[str, Any]:
        """The project of a session and all its sessions (key, name, color), most recently
        changed first."""
        s = await projects.session(session_key)
        return summary(await projects.ensure_session(await projects.project(s.project)))

    @mcp.tool
    async def create_session(
        session_key: SessionKey,
        name: Annotated[str | None, Field(description="Name of the new session")] = None,
        at: Annotated[
            str | None,
            Field(description="State (hash from get_history) to start at; default: where this session is"),
        ] = None,
    ) -> dict[str, Any]:
        """Branch off: a new session of the same project that starts at a state of its
        history and then goes on independently (its own undo/redo). Returns it with
        its own key."""
        return await full(await projects.branch(session_key, at, name))

    @mcp.tool
    async def rename_session(session_key: SessionKey, name: str) -> dict[str, Any]:
        """Rename a session."""
        return await full(await projects.rename_session(session_key, name))

    @mcp.tool(annotations={"destructiveHint": True})
    async def delete_session(session_key: SessionKey) -> dict[str, Any]:
        """Delete a session: its key stops working, the states of the project stay.
        Returns the session to go on with (`next`): the project's most recently changed
        one, or, if this was the last, a new session `default` on the newest state."""
        project, nxt = await projects.delete_session(session_key)
        return {"deleted": session_key, "next": session_view(nxt, base_url, project) if nxt else None}
