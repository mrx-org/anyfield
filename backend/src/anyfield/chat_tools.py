"""The AI chats of a session (the web app's chat panel, agent.py), kept in anyfield so
they can be opened again from any browser.

A chat is a Cursor Cloud Agent and its transcript. The transcript is a JSON file in the
gateway's CAS (`chat-<agent id>.json`); the state lists the chats (`chats`: agent id,
hash of the current file, title). The CAS never changes a file: saving stores a new one
and points the chat's entry at it. Being in the state, the files are linked into the
project's folder like every other file a state refers to (project_files.py): they last
as long as the project, and whoever has the session sees its chats. The Cursor API key
is not stored: reading a chat needs none, only writing in it does (in the browser).
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from .args import SessionKey
from .models import Chat, Session, State
from .sequences import MAX_TEXT_BYTES

StoreFile = Callable[[str, str], Awaitable[str]]
Read = Callable[[str], Awaitable[str]]

AgentId = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$", description="The chat's Cursor Cloud Agent (bc-...)")
]


def register(
    mcp: FastMCP,
    *,
    change: Callable[..., Awaitable[Session]],
    load: Callable[[str], Awaitable[Session]],
    store_file: StoreFile,
    read: Read,
) -> None:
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
    ) -> dict[str, Any]:
        """Store a chat's transcript (the web app's chat panel calls this after every
        answer) and list it in the session's `chats`. Not for the AI's own use."""
        text = json.dumps({"agent_id": agent_id, "title": title, "items": items}, ensure_ascii=False)
        if len(text.encode()) > MAX_TEXT_BYTES:
            raise ToolError(f"The chat is larger than {MAX_TEXT_BYTES // 1024} KB: start a new one.")
        try:
            sha256 = await store_file(f"chat-{agent_id}.json", text)
        except Exception as e:
            raise ToolError(f"Could not store the chat: {e}") from e
        entry = Chat(agent_id=agent_id, sha256=sha256, title=title)

        def put(st: State) -> State:
            chats = list(st.chats)
            at = next((i for i, c in enumerate(chats) if c.agent_id == agent_id), None)
            if at is None:
                chats.append(entry)
            else:
                chats[at] = entry
            return st.model_copy(update={"chats": chats})

        session = await change(session_key, put)
        return {"sha256": sha256, "rev": session.rev}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_chat(session_key: SessionKey, agent_id: AgentId) -> dict[str, Any]:
        """A chat of the session: `{agent_id, title, items}`, the transcript as the chat
        panel shows it (user and assistant messages, tool calls, errors)."""
        chat = next((c for c in (await load(session_key)).state.chats if c.agent_id == agent_id), None)
        if chat is None:
            raise ToolError(f"No chat {agent_id} in this session.")
        try:
            data = json.loads(await read(chat.sha256))
        except Exception as e:
            raise ToolError(f"Cannot read the chat from the CAS: {e}") from e
        return {"agent_id": agent_id, "title": chat.title, "items": data.get("items", [])}

    @mcp.tool
    async def delete_chat(session_key: SessionKey, agent_id: AgentId) -> dict[str, Any]:
        """Take a chat off the session's list (its file stays in the CAS while an older
        state refers to it; undo brings it back)."""

        def drop(st: State) -> State:
            return st.model_copy(update={"chats": [c for c in st.chats if c.agent_id != agent_id]})

        # Its own step in the history, so that undo brings it back
        session = await change(session_key, drop, mergeable=False)
        return {"rev": session.rev}
