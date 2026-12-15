"""The caller's files in the gateway: upload, list, sort into folders, download. A
tool of its own (one UI tool: the file explorer). anyfield keeps
no files; the bytes go straight between the browser and the gateway:

- upload: `create_file_upload_url` hands out the gateway's short-lived upload URL
  (`files_upload_url`, with the file name appended), the browser PUTs the file
  there and gets its sha256 back; the gateway puts it into the user's `tmp`;
- list and search: the gateway's `files_list` (`list_user_files`): one folder, or
  everything below it, filtered and in pages;
- sort: the gateway's `files_move`, `files_copy`, `files_delete`, `files_rename`,
  `files_make_folder` (`edit_user_files`);
- download: `<gateway>/files/<sha256>`, no login needed (the hash is the permission).

The gateway's folders (see docs/files.md in the mcp-gateway): `tmp` (uploads and tool
outputs, gone a day after their last use), `my_files` (the user's own, kept),
`projects/<id>` (what a project uses, kept by anyfield, see project_files.py).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from fastmcp.exceptions import ToolError
from pydantic import Field

from .args import OptionalSessionKey

Call = Callable[[str, dict[str, Any]], Awaitable[Any]]
FileMode = Literal["all", "bifti", "sequence"]
ModeArg = Annotated[
    FileMode | None,
    Field(
        description="'all' files, only 'bifti' phantoms (.zip; whether one really is a phantom shows "
        "when its maps load) or only 'sequence' files (.seq, .py, .ipynb)"
    ),
]
FolderArg = Annotated[
    str,
    Field(description="`tmp`, `my_files[/…]` or `projects[/<id>]`; empty for the top (the three folders)"),
]
# The gateway's `type` filter per mode
MODE_TYPES: dict[str, str] = {"bifti": "zip", "sequence": "seq,py,ipynb"}
LIMIT = 200
EditAction = Literal["move", "copy", "delete", "rename", "make_folder"]

EXPLORER_APP_URI = "ui://anyfield/file-explorer.html"

# The gateway's tool per action of `edit_user_files`
EDIT_TOOLS: dict[str, str] = {
    "move": "files_move",
    "copy": "files_copy",
    "delete": "files_delete",
    "rename": "files_rename",
    "make_folder": "files_make_folder",
}


class UserFiles:
    def __init__(self, call: Call | None, gateway_url: str) -> None:
        self._call = call
        self.gateway_url = gateway_url.rstrip("/")

    def _need(self) -> Call:
        if self._call is None:
            raise ToolError("The MRX gateway is not available on this server.")
        return self._call

    def _file(self, f: dict[str, Any]) -> dict[str, Any]:
        """A file of `files_list` as anyfield shows it."""
        sha = str(f.get("sha256", ""))
        return {
            "sha256": sha,
            "name": str(f.get("name", "")),
            "type": f.get("mime"),
            "size": f.get("size"),
            "uploaded_at": f.get("added"),
            "url": self.download_url(sha),
            "folder": str(f.get("folder", "")),
            "path": str(f.get("path", "")),
            "source": f.get("source") or None,
            "expires": f.get("expires"),
        }

    async def list(
        self,
        folder: str = "",
        recursive: bool = False,
        query: str | None = None,
        mode: FileMode = "all",
        limit: int = LIMIT,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """A folder (the top by default) from the gateway's `files_list`: `{folder,
        folders: [{path, name}], files, next_cursor}`, with `recursive` everything
        below it; `query` and `mode` filter, in pages of `limit`."""
        args: dict[str, Any] = {"folder": folder, "recursive": recursive, "limit": limit}
        if query:
            args["query"] = query
        if mode in MODE_TYPES:
            args["type"] = MODE_TYPES[mode]
        if cursor:
            args["cursor"] = cursor
        listed = await self._need()("files_list", args)
        if not isinstance(listed, dict):
            raise ToolError("The MRX gateway returned no folder.")
        return {
            "folder": str(listed.get("folder", folder)),
            "folders": [
                {"path": str(d.get("path", "")), "name": str(d.get("name", ""))}
                for d in listed.get("folders") or []
            ],
            "files": [self._file(f) for f in listed.get("files") or []],
            "next_cursor": listed.get("next_cursor"),
        }

    async def name_of(self, sha256: str) -> str | None:
        """The name the caller gave a file (its first place, `files_info`); `None`
        if it is in none of their folders."""
        try:
            info = await self._need()("files_info", {"item": sha256})
        except ToolError:
            return None
        found = info.get("files") if isinstance(info, dict) else None
        if not found:
            return None
        return str(found[0].get("name") or "") or None

    async def edit(
        self, action: EditAction, items: list[str], to: str | None = None, name: str | None = None
    ) -> dict[str, Any]:
        """Sort the user's files (see `EDIT_TOOLS`); the gateway refuses what the
        folder does not allow, with a message that says why."""
        tool = EDIT_TOOLS[action]
        if action in ("move", "copy"):
            if not to:
                raise ToolError(f"{action} needs `to`: a folder in my_files (move: or tmp).")
            args: dict[str, Any] = {"items": items, "to": to}
        elif action == "delete":
            args = {"items": items}
        elif action == "rename":
            if len(items) != 1 or not name:
                raise ToolError("rename needs one item and `name`.")
            args = {"item": items[0], "name": name}
        else:
            if len(items) != 1:
                raise ToolError("make_folder needs one item: the folder to create.")
            args = {"folder": items[0]}
        return await self._need()(tool, args)

    async def upload_url(self, file_name: str) -> dict[str, Any]:
        # The gateway's URL names no file: the last path segment does
        r = await self._need()("files_upload_url", {})
        if not isinstance(r, dict) or "url" not in r:
            raise ToolError("The MRX gateway returned no upload URL.")
        url = r["url"].rstrip("/") + "/" + quote(file_name, safe="")
        return {"url": url, "expires_in": r.get("expires_in")}

    def download_url(self, sha256: str) -> str:
        return f"{self.gateway_url}/files/{sha256}"


def register(
    mcp: FastMCP,
    files: UserFiles,
    *,
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    base_url: str,
    static_dir: Path | None,
) -> None:
    from .server import app_html

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_user_files(
        folder: FolderArg = "",
        recursive: Annotated[
            bool, Field(description="Everything below the folder, not only its children")
        ] = False,
        query: Annotated[
            str | None,
            Field(description="Only what has this in its name or path (a sha256: every place of it)"),
        ] = None,
        mode: ModeArg = None,
        limit: Annotated[int, Field(description="Files per page", ge=1, le=1000)] = LIMIT,
        cursor: Annotated[str | None, Field(description="`next_cursor` of the page before")] = None,
    ) -> dict[str, Any]:
        """The caller's files in the MRX gateway, by folder: `folders` ({path, name})
        and `files` ({sha256 - pass it to tools, name, type, size, uploaded_at, url to
        download it, folder, path - for edit_user_files, source, expires}). The top has
        three: `tmp` (uploads and tool results, gone a day after their last use unless
        moved to my_files), `my_files` (the user's own, in folders of their own) and
        `projects` (one per anyfield project, with the files it uses; kept by
        anyfield). To search, list the top `recursive` with a `query`; a file in two
        places is listed twice. `mode='bifti'` for the phantoms (pass one to
        select_phantom as `sha256`), `mode='sequence'` for sequence files
        (select_sequence `sha256`). In pages: `next_cursor` is null on the last."""
        return await files.list(folder, recursive, query, mode or "all", limit, cursor)

    @mcp.tool
    async def edit_user_files(
        action: Annotated[
            EditAction,
            Field(
                description="'move' (out of tmp, or within my_files, into `to`; with `to` 'tmp' files and "
                "folders of my_files back into tmp, a bin: gone a day later unless moved out again, a "
                "folder's files flat), 'copy' (from anywhere into `to`), 'delete' (from tmp or my_files, "
                "at once), 'rename' (one file or folder in my_files, to `name`), 'make_folder' (items: "
                "the new folder in my_files)"
            ),
        ],
        items: Annotated[
            list[str],
            Field(
                description="Paths of files (`<folder>/<sha256>`) or folders, as the listings give them",
                min_length=1,
            ),
        ],
        to: Annotated[
            str | None, Field(description="move, copy: a folder in my_files; move: or 'tmp' (the bin)")
        ] = None,
        name: Annotated[str | None, Field(description="rename: the new name")] = None,
    ) -> dict[str, Any]:
        """Sort the caller's files. Everything the user changes is in my_files: tmp only
        empties (delete, or move a file out to keep it) and takes back what my_files
        throws away (move to 'tmp'), a project is anyfield's (copy files out of it). The data is never copied: every folder links to the same
        stored file."""
        return await files.edit(action, items, to, name)

    @mcp.tool
    async def create_file_upload_url(
        file_name: Annotated[str, Field(description="Name to store the file under, e.g. 'brain.zip'")],
    ) -> dict[str, Any]:
        """A short-lived URL (`url`, valid `expires_in` seconds) to upload one file to
        the caller's files: PUT the bytes there, the response body is its sha256. The
        file explorer uses it; an agent with a shell can too (`curl -T <path> <url>`)."""
        return await files.upload_url(file_name)

    @mcp.tool(app=AppConfig(resource_uri=EXPLORER_APP_URI), annotations={"readOnlyHint": True})
    async def open_file_explorer(
        session_key: OptionalSessionKey = None,
        mode: Annotated[
            FileMode | None,
            Field(
                description="Fix what it shows: 'all' files, only 'bifti' phantoms (the type "
                "column is left out) or only 'sequence' files. Omit to let the user filter the search."
            ),
        ] = None,
        download: Annotated[bool, Field(description="Offer the download")] = True,
        folder: Annotated[
            str | None, Field(description="The folder to open, e.g. `my_files/phantoms` (default: tmp)")
        ] = None,
    ) -> dict[str, Any]:
        """Show the file explorer: the user's files (see list_user_files) by section
        (tmp, projects, my_files) as a sortable table, with a search over all of them.
        The user uploads files (button, or drop them anywhere on it: into the open
        my_files folder, else into tmp; in a chat the model learns each upload's name
        and sha256), keeps, renames, moves, downloads and deletes them (context menu).
        Clicking a file: with a session in 'bifti' mode it becomes the session's phantom,
        in 'sequence' mode its sequence; in a chat without a session it marks the file
        (the model learns which); else a NIfTI opens in the NIfTI viewer.
        E.g. mode='bifti' to let the user pick one of their phantoms. In clients
        without MCP Apps: create_file_upload_url to upload. Returns the folder it opens
        (as list_user_files; with a session the session too)."""
        listed = await files.list(folder or "tmp", mode=mode or "all")
        return {**await opened(session_key), **listed}

    app_html(mcp, EXPLORER_APP_URI, "File explorer", "file-explorer-app.html", base_url, static_dir)
