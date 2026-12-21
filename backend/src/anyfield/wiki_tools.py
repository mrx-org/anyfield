"""The wiki: the Anyfield knowledge base (notes in Markdown that link to each other),
read from the MRX gateway's `knowledge_*` tools and shown to the user as a file tree, a
reading view and a link graph (`open_wiki`, also a workspace panel). anyfield keeps no
notes of its own; it only shows what the gateway returns. An AI reads the knowledge base
with the gateway's tools (search, sections), these are for the UI."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from fastmcp.exceptions import ToolError
from pydantic import Field

from .args import OptionalSessionKey
from .cache import Cached
from .calllog import KV
from .layout import WikiOptions
from .phantoms import Call

WIKI_APP_URI = "ui://anyfield/wiki.html"


class Wiki(Cached):
    """The knowledge base. `call(tool, arguments)` calls a gateway tool and gives the
    images of its answer too (`GatewayClient.call_tool` with `images`). The same for
    every user, so answers are cached (cache.py)."""

    unavailable = ToolError

    def __init__(self, call: Call | None, ttl_s: float = 600, store: KV | None = None) -> None:
        super().__init__(call, ttl_s, store)

    async def files(self) -> dict[str, Any]:
        return await self._cached("knowledge_list", {"recursive": True})

    async def graph(self) -> dict[str, Any]:
        return await self._cached("knowledge_graph", {})

    async def read(self, path: str) -> dict[str, Any]:
        return await self._cached("knowledge_read", {"path": path, "full": True})


def register(
    mcp: FastMCP,
    wiki: Wiki,
    *,
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    app_html: Callable[[str, str, str], None],
) -> None:
    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_wiki() -> dict[str, Any]:
        """Every file of the Anyfield wiki (the knowledge base on MR physics, the scanner,
        sequences and anyfield), for the UI's file tree: `folders`, `notes` (path, title,
        `status`) and `files` (images). To find something, an AI uses the MRX gateway's
        knowledge_search."""
        return await wiki.files()

    @mcp.tool(annotations={"readOnlyHint": True})
    async def read_wiki(
        path: Annotated[str, Field(min_length=1, description="Path from list_wiki, e.g. 'Sequences/TSE.md'")],
    ) -> dict[str, Any]:
        """A whole note of the wiki, for the UI's reading view: `content` (Markdown without
        its YAML header), the header as `properties`, `links`, `backlinks` and `link_map`
        (each link as written -> the path it leads to); an image as a data: URL in
        `images`. An AI uses the MRX gateway's knowledge_read, which also gives single
        sections."""
        return await wiki.read(path)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_wiki_graph() -> dict[str, Any]:
        """The wiki's link graph, for the UI: `nodes` (notes, and the files they link to)
        and `edges` from the linking to the linked one."""
        return await wiki.graph()

    @mcp.tool(app=AppConfig(resource_uri=WIKI_APP_URI), annotations={"readOnlyHint": True})
    async def open_wiki(
        path: Annotated[str | None, Field(description=WikiOptions.model_fields["path"].description)] = None,
        session_key: OptionalSessionKey = None,
    ) -> dict[str, Any]:
        """Show the user the Anyfield wiki (the knowledge base the MRX gateway's knowledge_*
        tools read): its files as a tree, a note to read with its links and backlinks, and
        the graph of all links. With `path` it opens on that note, e.g. to show the user the
        source of an explanation. What the user reads does not change a session. In clients
        without MCP Apps this returns the session or the state; use knowledge_read instead."""
        return await opened(session_key)

    app_html(WIKI_APP_URI, "Wiki", "wiki-app.html")
