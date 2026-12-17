"""The chat panel's transcripts (chat_tools.py): files in the CAS, listed in the state."""

import hashlib
import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from anyfield.sequences import SequenceCatalog
from anyfield.server import build
from anyfield.store import MemoryStore


class Cas:
    """The gateway's files_upload and its CAS (nothing else is needed here)."""

    def __init__(self):
        self.stored: dict[str, tuple[str, str]] = {}

    async def __call__(self, tool, arguments):
        if tool != "files_upload":
            raise ToolError(f"not faked: {tool}")
        h = hashlib.sha256(arguments["content"].encode()).hexdigest()
        self.stored[h] = (arguments["name"], arguments["content"])
        return {"sha256": h, "name": arguments["name"], "path": f"tmp/{h}"}

    async def read(self, sha256):
        return self.stored[sha256][1]


@pytest.fixture
def cas():
    return Cas()


@pytest.fixture
async def client(as_user, cas):
    as_user("alice")
    mcp = build(MemoryStore(), "https://anyfield.test", sequences=SequenceCatalog(cas, read=cas.read))
    async with Client(mcp) as c:
        c.key = (await c.call_tool("create_project", {})).structured_content["key"]
        yield c


async def call(c, tool, **args):
    return (await c.call_tool(tool, args)).structured_content


async def chats(c):
    return (await call(c, "get_state", session_key=c.key))["state"]["chats"]


ITEMS = [{"kind": "user", "text": "Hallo"}, {"kind": "assistant", "text": "Hi **du**"}]


async def test_a_saved_chat_is_a_file_in_the_cas_listed_in_the_state(client, cas):
    saved = await call(
        client, "save_chat", session_key=client.key, agent_id="bc-1", items=ITEMS, title="Hallo"
    )
    name, text = cas.stored[saved["sha256"]]
    assert name == "chat-bc-1.json"
    assert json.loads(text) == {"agent_id": "bc-1", "title": "Hallo", "items": ITEMS}
    assert await chats(client) == [{"agent_id": "bc-1", "sha256": saved["sha256"], "title": "Hallo"}]
    got = await call(client, "get_chat", session_key=client.key, agent_id="bc-1")
    assert got == {"agent_id": "bc-1", "title": "Hallo", "items": ITEMS}


async def test_saving_again_points_the_chat_at_its_new_file_in_place(client):
    await call(client, "save_chat", session_key=client.key, agent_id="bc-1", items=ITEMS[:1])
    await call(client, "save_chat", session_key=client.key, agent_id="bc-2", items=ITEMS)
    last = await call(client, "save_chat", session_key=client.key, agent_id="bc-1", items=ITEMS, title="t")
    listed = await chats(client)
    assert [c["agent_id"] for c in listed] == ["bc-1", "bc-2"]
    assert listed[0] == {"agent_id": "bc-1", "sha256": last["sha256"], "title": "t"}
    got = await call(client, "get_chat", session_key=client.key, agent_id="bc-1")
    assert got["items"] == ITEMS


async def test_delete_takes_it_off_the_list_and_undo_brings_it_back(client):
    await call(client, "save_chat", session_key=client.key, agent_id="bc-1", items=ITEMS)
    await call(client, "delete_chat", session_key=client.key, agent_id="bc-1")
    assert await chats(client) == []
    with pytest.raises(ToolError, match="No chat bc-1"):
        await call(client, "get_chat", session_key=client.key, agent_id="bc-1")
    await call(client, "undo", session_key=client.key)
    assert [c["agent_id"] for c in await chats(client)] == ["bc-1"]


async def test_bad_agent_ids_and_huge_chats_are_refused(client):
    with pytest.raises(ToolError):
        await call(client, "save_chat", session_key=client.key, agent_id="../x", items=ITEMS)
    huge = [{"kind": "assistant", "text": "x" * (1024 * 1024)}]
    with pytest.raises(ToolError, match="larger than"):
        await call(client, "save_chat", session_key=client.key, agent_id="bc-1", items=huge)
    assert await chats(client) == []
