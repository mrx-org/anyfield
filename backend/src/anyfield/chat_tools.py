"""The AI chats of the web app's chat panel (agent.py), kept in anyfield so they can be
opened again from any browser.

A chat is a Cursor Cloud Agent and its transcript. Like the workspace layout, chats are
per user and per session and not part of the session state (no undo, no history): the
store keeps the user's list for a session (`c:<user>:<session>`) and each transcript
(`ct:<user>:<session>:<agent>`), overwritten on every save, deleted with the session.
The agent belongs to the user's Cursor account; others with the session do not see the
chats. The Cursor API key is not stored: reading a chat needs none, only writing in it
does (in the browser).
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from .args import SessionKey
from .auth import require_user
from .models import Session
from .store import SessionStore

# A transcript larger than this is refused: the chat panel starts a new chat
MAX_CHAT_BYTES = 1024 * 1024

AgentId = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$", description="The chat's Cursor Cloud Agent (bc-...)")
]

Chats = list[dict[str, Any]]


def register(mcp: FastMCP, store: SessionStore, *, load: Callable[[str], Awaitable[Session]]) -> None:
    # One change of a user's chat list at a time (in this container)
    locks: dict[str, asyncio.Lock] = {}

    async def chats_of(user: str, key: str) -> Chats:
        raw = await store.get_chats(user, key)
        return json.loads(raw) if raw else []

    async def change(user: str, key: str, fn: Callable[[Chats], Chats]) -> Chats:
        async with locks.setdefault(f"{user}:{key}", asyncio.Lock()):
            chats = fn(await chats_of(user, key))
            await store.put_chats(user, key, json.dumps(chats))
            return chats

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_chats(session_key: SessionKey) -> dict[str, Any]:
        """This user's AI chats in the session (the web app's chat panel), oldest first:
        `{chats: [{agent_id, title, url, updated}]}`."""
        await load(session_key)
        return {"chats": await chats_of(require_user().id, session_key)}

    @mcp.tool
    async def save_chat(
        session_key: SessionKey,
        agent_id: AgentId,
        items: Annotated[
            list[dict[str, Any]],
            Field(
                description="The transcript: the chat panel's items ({kind: user|assistant|tool|error, ...})"
            ),
        ],
        title: Annotated[str, Field(max_length=100, description="Shown in the chat list")] = "",
        url: Annotated[
            str | None, Field(max_length=500, description="The agent at Cursor; null: keep")
        ] = None,
    ) -> dict[str, Any]:
        """Store a chat's transcript (the web app's chat panel, after every answer) and
        list it among this user's chats in the session. Not for the AI's own use."""
        await load(session_key)
        user = require_user().id
        text = json.dumps({"agent_id": agent_id, "items": items}, ensure_ascii=False)
        if len(text.encode()) > MAX_CHAT_BYTES:
            raise ToolError(f"The chat is larger than {MAX_CHAT_BYTES // 1024} KB: start a new one.")
        await store.put_chat(user, session_key, agent_id, text)

        def put(chats: Chats) -> Chats:
            old = next((c for c in chats if c["agent_id"] == agent_id), None)
            keep = old.get("url") if old else None
            entry = {"agent_id": agent_id, "title": title, "url": url or keep, "updated": time.time()}
            return [entry if c is old else c for c in chats] if old else [*chats, entry]

        return {"chats": await change(user, session_key, put)}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_chat(session_key: SessionKey, agent_id: AgentId) -> dict[str, Any]:
        """One of this user's chats in the session with its transcript: `{agent_id, title,
        url, updated, items}` (user and assistant messages, tool calls, errors)."""
        await load(session_key)
        user = require_user().id
        entry = next((c for c in await chats_of(user, session_key) if c["agent_id"] == agent_id), None)
        raw = await store.get_chat(user, session_key, agent_id)
        if entry is None or raw is None:
            raise ToolError(f"No chat {agent_id} in this session.")
        return {**entry, "items": json.loads(raw).get("items", [])}

    @mcp.tool
    async def delete_chat(session_key: SessionKey, agent_id: AgentId) -> dict[str, Any]:
        """Delete one of this user's chats in the session (its transcript too; the agent
        at Cursor stays). Returns the remaining chats."""
        await load(session_key)
        user = require_user().id
        chats = await change(user, session_key, lambda cs: [c for c in cs if c["agent_id"] != agent_id])
        await store.put_chat(user, session_key, agent_id, None)
        return {"chats": chats}
