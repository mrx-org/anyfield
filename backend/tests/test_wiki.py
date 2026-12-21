"""The wiki: the gateway's knowledge_* tools passed on to the UI, cached."""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from anyfield.server import build
from anyfield.wiki_tools import Wiki

BASE_URL = "https://anyfield.test"
NOTE = {
    "path": "Sequences/TSE.md",
    "title": "TSE",
    "status": "ai-draft",
    "properties": {"status": "ai-draft"},
    "content": "# TSE",
    "links": [],
    "backlinks": [],
    "link_map": {},
}
ANSWERS = {
    "knowledge_list": {"folder": "", "folders": [], "notes": [], "files": []},
    "knowledge_graph": {"nodes": [], "edges": [], "missing": []},
    "knowledge_read": NOTE,
}


@pytest.fixture
def calls():
    return []


@pytest.fixture
async def wiki_client(store, calls):
    async def call(tool, arguments):
        calls.append((tool, arguments))
        return ANSWERS[tool]

    async with Client(build(store, BASE_URL, wiki=Wiki(call))) as c:
        yield c


async def call(c, tool, **args):
    return (await c.call_tool(tool, args)).structured_content


async def test_the_ui_gets_the_gateways_answers_cached(wiki_client, calls):
    assert await call(wiki_client, "list_wiki") == ANSWERS["knowledge_list"]
    assert await call(wiki_client, "get_wiki_graph") == ANSWERS["knowledge_graph"]
    for _ in range(2):
        assert await call(wiki_client, "read_wiki", path="Sequences/TSE.md") == NOTE
    assert calls == [
        ("knowledge_list", {"recursive": True}),
        ("knowledge_graph", {}),
        # The whole note with its link map, whatever its length
        ("knowledge_read", {"path": "Sequences/TSE.md", "full": True}),
    ]


async def test_open_wiki_is_an_app_and_a_panel(wiki_client, calls):
    tools = {t.name: t for t in await wiki_client.list_tools()}
    assert tools["open_wiki"].meta["ui"]["resourceUri"] == "ui://anyfield/wiki.html"
    assert (await call(wiki_client, "open_wiki", path="Sequences/TSE.md"))["key"] is None
    tab = {"tool": "wiki", "options": {"path": "Sequences/TSE.md"}}
    opened = await call(wiki_client, "open_workspace", layout={"root": {"tabs": [tab]}})
    assert opened["layout"]["root"]["tabs"][0]["options"] == tab["options"]
    assert calls == []


async def test_without_a_gateway_the_wiki_says_so(client):
    with pytest.raises(ToolError, match="gateway is not available"):
        await client.call_tool("list_wiki", {})
