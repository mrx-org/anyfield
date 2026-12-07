"""Feedback of users and AIs (`send_feedback`, `open_feedback`): a free text, an
optional mood (1-5) and, with a session, a snapshot of what the user is doing.

Each feedback is one JSON file, written once and never changed or read by anyfield:
`<root>/<YYYY-MM>/<time>-<id>.json` on the state Volume (`/state/feedback`). Nobody
sees feedback in anyfield, not even their own; the team fetches the files from the
Volume (`modal volume get anyfield-state feedback`). Who sent it is the login (user
id, email), else `visitor` - all users without a login share that name.

The snapshot: the session (key, name, project), its state, the last steps of its
history (what changed, by whom, when; no states) and its last errors from the call
log (no stacks), cut to `MAX_SNAPSHOT` characters.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Protocol

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from pydantic import Field

from .args import OptionalSessionKey
from .auth import current_user
from .calllog import CallLog, matches
from .models import Project, Session
from .projects import Projects, current_actor
from .scanner import mask

log = logging.getLogger(__name__)

FEEDBACK_APP_URI = "ui://anyfield/feedback.html"

MAX_TEXT = 5000  # characters of the text
MAX_CONTEXT = 5000  # characters of `context` (JSON)
MAX_SNAPSHOT = 20000  # characters of the snapshot (JSON)
HISTORY_STEPS = 10  # steps of the history up to the session's state
LOG_ERRORS = 5  # newest errors of the session's call log


class FeedbackBox(Protocol):
    async def add(self, entry: dict[str, Any]) -> None: ...


class MemoryFeedback:
    """For tests and local runs: the entries in a list."""

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    async def add(self, entry: dict[str, Any]) -> None:
        self.entries.append(entry)


class VolumeFeedback:
    """One file per entry on a Modal Volume, committed right away."""

    def __init__(self, volume, root: Path) -> None:
        self.volume = volume
        self.root = root

    async def add(self, entry: dict[str, Any]) -> None:
        await asyncio.to_thread(self._write, entry)

    def _write(self, entry: dict[str, Any]) -> None:
        path = self.root / file_name(entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(entry, ensure_ascii=False, indent=2))
        self.volume.commit()


def file_name(entry: dict[str, Any]) -> str:
    """`<YYYY-MM>/<YYYY-MM-DDTHH-MM-SSZ>-<id>.json`: sorted by time."""
    t = datetime.fromtimestamp(entry["time"], UTC)
    return f"{t:%Y-%m}/{t:%Y-%m-%dT%H-%M-%SZ}-{entry['id']}.json"


def new_entry(
    text: str,
    mood: int | None,
    user: dict[str, Any],
    actor: str,
    context: Any = None,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = time.time()
    entry: dict[str, Any] = {
        "id": uuid.uuid4().hex[:12],
        "time": now,
        "date": datetime.fromtimestamp(now, UTC).isoformat(timespec="seconds"),
        "text": text,
        "mood": mood,
        "user": user,
        "actor": actor,
    }
    # Secrets (the scanner token) stay out of it
    if context is not None:
        entry["context"] = cut(mask(context), MAX_CONTEXT)
    if snapshot is not None:
        entry["snapshot"] = cut(mask(snapshot), MAX_SNAPSHOT)
    return entry


def cut(value: Any, limit: int) -> Any:
    """`value`, or its JSON cut to `limit` characters (a string) if it is longer."""
    raw = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(raw) <= limit else raw[:limit] + "…"


async def snapshot(session: Session, project: Project, call_log: CallLog) -> dict[str, Any]:
    """What the user is doing in `session` (see the module's docstring)."""
    steps: list[dict[str, Any]] = []
    h = session.head
    while h and len(steps) < HISTORY_STEPS:
        node = project.nodes.get(h)
        if node is None:
            break
        steps.append({"node": h, "change": node.change, "actor": node.actor, "time": node.time})
        h = node.parent
    steps.reverse()
    errors: list[dict[str, Any]] = []
    try:
        read = await call_log.read(
            project.id, limit=50, keep=matches(session.key, None, None, errors_only=True)
        )
        for e in read["entries"][-LOG_ERRORS:]:
            errors.append({k: e[k] for k in ("time", "tool", "event", "actor", "error", "message") if k in e})
    except Exception:  # the log is a bonus: feedback goes through without it
        log.warning("feedback: call log not readable", exc_info=True)
    return {
        "session": {"key": session.key, "name": session.name, "project": project.id, "head": session.head},
        "state": session.state.model_dump(mode="json"),
        "history": steps,
        "errors": errors,
    }


def register(
    mcp: FastMCP,
    box: FeedbackBox,
    projects: Projects,
    call_log: CallLog,
    *,
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    app_html: Callable[[str, str, str], None],
) -> None:
    @mcp.tool
    async def send_feedback(
        text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT, description="The feedback, free text")],
        mood: Annotated[
            int | None, Field(ge=1, le=5, description="Optional: how it went, 1 (bad) to 5 (great)")
        ] = None,
        session_key: Annotated[
            str | None,
            Field(description="Optional: the session it is about; a snapshot of it goes along"),
        ] = None,
        context: Annotated[
            Any, Field(description="Optional: any JSON on what it is about (cut to 5000 characters)")
        ] = None,
    ) -> dict[str, Any]:
        """Send feedback to the anyfield team: questions, ideas, wishes, problems. It is
        collected and may shape future versions; there is no answer and nobody (the
        sender neither) can read it back in anyfield. An AI may send what the user asks
        it to, or its own observations about anyfield's tools.

        Sent along: the login (or `visitor`), the client (as in the history) and, with a
        session, its name and state, its last steps (what changed, no states) and its
        last errors. Returns the feedback's `id`."""
        user = current_user()
        who = {"id": user.id, "login": user.login} if user else {"id": "visitor", "login": None}
        snap = None
        if session_key:
            session = await projects.session(session_key)
            snap = await snapshot(session, await projects.project(session.project), call_log)
        entry = new_entry(text, mood, who, current_actor(), context, snap)
        await box.add(entry)
        return {"id": entry["id"], "received": True}

    @mcp.tool(app=AppConfig(resource_uri=FEEDBACK_APP_URI), annotations={"readOnlyHint": True})
    async def open_feedback(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show a form for the user to send feedback to the anyfield team (send_feedback):
        a text and an optional mood. With a session a snapshot of it goes along. In
        clients without MCP Apps this returns the session; use send_feedback instead."""
        return await opened(session_key)

    app_html(FEEDBACK_APP_URI, "Feedback", "feedback-app.html")
