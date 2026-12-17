"""The chat panel's chats (chat_tools.py): per user and session in the store, like the layout."""

import pytest
from fastmcp.exceptions import ToolError

from anyfield.views import ChatList, ChatTranscript

ITEMS = [{"kind": "user", "text": "Hallo"}, {"kind": "assistant", "text": "Hi **du**"}]
URL = "https://cursor.com/agents?id=bc-1"


async def call(c, tool, **args):
    return (await c.call_tool(tool, args)).structured_content


@pytest.fixture
async def key(client, as_user):
    as_user("alice")
    return (await call(client, "create_project", name="P"))["key"]


async def test_a_saved_chat_is_listed_and_read_back(client, key):
    saved = await call(
        client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS, title="Hallo", url=URL
    )
    ChatList.model_validate(saved)
    [entry] = saved["chats"]
    assert entry["agent_id"] == "bc-1" and entry["title"] == "Hallo" and entry["url"] == URL
    assert (await call(client, "list_chats", session_key=key)) == saved
    got = ChatTranscript.model_validate(await call(client, "get_chat", session_key=key, agent_id="bc-1"))
    assert got.items == ITEMS and got.url == URL


async def test_saving_again_replaces_it_in_place_and_keeps_the_url(client, key):
    await call(client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS[:1], url=URL)
    await call(client, "save_chat", session_key=key, agent_id="bc-2", items=ITEMS)
    saved = await call(client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS, title="t")
    assert [(c["agent_id"], c["title"], c["url"]) for c in saved["chats"]] == [
        ("bc-1", "t", URL),
        ("bc-2", "", None),
    ]
    assert (await call(client, "get_chat", session_key=key, agent_id="bc-1"))["items"] == ITEMS


async def test_chats_are_not_in_the_state_and_undo_leaves_them(client, key):
    await call(client, "move_fov", session_key=key, delta_mm=[1, 0, 0])
    await call(client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS)
    state = (await call(client, "get_state", session_key=key))["state"]
    assert "chats" not in state
    await call(client, "undo", session_key=key)
    assert len((await call(client, "list_chats", session_key=key))["chats"]) == 1


async def test_each_user_has_their_own_chats(client, key, as_user):
    await call(client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS)
    as_user("bob")
    assert (await call(client, "list_chats", session_key=key))["chats"] == []
    with pytest.raises(ToolError, match="No chat bc-1"):
        await call(client, "get_chat", session_key=key, agent_id="bc-1")


async def test_delete_removes_the_chat_and_its_transcript(client, key, store):
    await call(client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS)
    await call(client, "save_chat", session_key=key, agent_id="bc-2", items=ITEMS)
    left = await call(client, "delete_chat", session_key=key, agent_id="bc-1")
    assert [c["agent_id"] for c in left["chats"]] == ["bc-2"]
    assert await store.get_chat("alice", key, "bc-1") is None
    with pytest.raises(ToolError, match="No chat bc-1"):
        await call(client, "get_chat", session_key=key, agent_id="bc-1")


async def test_deleting_the_session_deletes_its_chats(client, key, store):
    await call(client, "create_session", session_key=key)  # a session must remain in the project
    await call(client, "save_chat", session_key=key, agent_id="bc-1", items=ITEMS)
    await call(client, "delete_session", session_key=key)
    assert await store.get_chats("alice", key) is None
    assert await store.get_chat("alice", key, "bc-1") is None


async def test_bad_agent_ids_and_huge_chats_are_refused(client, key):
    with pytest.raises(ToolError):
        await call(client, "save_chat", session_key=key, agent_id="../x", items=ITEMS)
    huge = [{"kind": "assistant", "text": "x" * (1024 * 1024)}]
    with pytest.raises(ToolError, match="larger than"):
        await call(client, "save_chat", session_key=key, agent_id="bc-1", items=huge)
    assert (await call(client, "list_chats", session_key=key))["chats"] == []


async def test_a_session_is_needed(client, as_user):
    as_user("alice")
    with pytest.raises(ToolError):
        await call(client, "list_chats", session_key="nope")
