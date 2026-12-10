"""The caller's files in the gateway: upload, list, sort into folders, download. A
tool of its own (three UI tools: upload, list, both as file manager). anyfield keeps
no files; the bytes go straight between the browser and the gateway:

- upload: `create_file_upload_url` hands out the gateway's short-lived upload URL
  (`create_upload_url`, with the file name appended), the browser PUTs the file
  there and gets its sha256 back; the gateway puts it into the user's `tmp`;
- list: the gateway's `files_list`, one folder at a time (`list_user_folder`) or
  every file at once (`list_user_files`);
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
EditAction = Literal["move", "copy", "delete", "rename", "make_folder"]

UPLOAD_APP_URI = "ui://anyfield/file-upload.html"
LIST_APP_URI = "ui://anyfield/file-list.html"
MANAGER_APP_URI = "ui://anyfield/file-manager.html"

# The gateway's tool per action of `edit_user_files`
EDIT_TOOLS: dict[str, str] = {
    "move": "files_move",
    "copy": "files_copy",
    "delete": "files_delete",
    "rename": "files_rename",
    "make_folder": "files_make_folder",
}
# Which copy of a file the flat list shows, when it is in several folders
ROOT_ORDER = {"my_files": 0, "projects": 1, "tmp": 2}


def is_bifti(f: dict[str, Any]) -> bool:
    """A bifti phantom as far as a listing can tell: a .zip (as `CasFiles`)."""
    return str(f.get("name", "")).lower().endswith(".zip") or "zip" in str(f.get("type") or "")


SEQUENCE_EXTENSIONS = (".seq", ".py", ".ipynb")


def is_sequence(f: dict[str, Any]) -> bool:
    """A sequence file as far as its name tells: .seq, .py or .ipynb."""
    return str(f.get("name", "")).lower().endswith(SEQUENCE_EXTENSIONS)


FILTERS = {"bifti": is_bifti, "sequence": is_sequence}


def _root(f: dict[str, Any]) -> str:
    return str(f.get("folder") or "").split("/", 1)[0]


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

    async def folder(self, folder: str = "", mode: FileMode = "all") -> dict[str, Any]:
        """One folder: `{folder, folders: [{path, name}], files}`, the files newest
        first; `mode` keeps only the bifti phantoms or the sequence files."""
        listed = await self._need()("files_list", {"folder": folder})
        if not isinstance(listed, dict):
            raise ToolError("The MRX gateway returned no folder.")
        keep = FILTERS.get(mode)
        files = [self._file(f) for f in listed.get("files") or []]
        files = [f for f in files if keep(f)] if keep else files
        return {
            "folder": str(listed.get("folder", folder)),
            "folders": [
                {"path": str(d.get("path", "")), "name": str(d.get("name", ""))}
                for d in listed.get("folders") or []
            ],
            "files": sorted(files, key=lambda f: f["uploaded_at"] or "", reverse=True),
        }

    async def list(self, mode: FileMode = "all") -> list[dict[str, Any]]:
        """Every file in every folder, once per hash (from my_files before a project
        before tmp), newest first; `mode` as in `folder`."""
        listed = await self._need()("files_list", {"folder": "", "recursive": True})
        files = [self._file(f) for f in (listed or {}).get("files") or []]
        best: dict[str, dict[str, Any]] = {}
        for f in sorted(files, key=lambda f: f["uploaded_at"] or "", reverse=True):
            old = best.get(f["sha256"])
            if f["sha256"] and (old is None or ROOT_ORDER.get(_root(f), 3) < ROOT_ORDER.get(_root(old), 3)):
                best[f["sha256"]] = f
        keep = FILTERS.get(mode)
        result = [f for f in best.values() if keep(f)] if keep else list(best.values())
        return sorted(result, key=lambda f: f["uploaded_at"] or "", reverse=True)

    async def edit(
        self, action: EditAction, items: list[str], to: str | None = None, name: str | None = None
    ) -> dict[str, Any]:
        """Sort the user's files (see `EDIT_TOOLS`); the gateway refuses what the
        folder does not allow, with a message that says why."""
        tool = EDIT_TOOLS[action]
        if action in ("move", "copy"):
            if not to:
                raise ToolError(f"{action} needs `to`: a folder in my_files.")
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
            args = {"path": items[0]}
        return await self._need()(tool, args)

    async def upload_url(self, file_name: str) -> dict[str, Any]:
        # The gateway's URL names no file: the last path segment does
        r = await self._need()("create_upload_url", {})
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
    async def list_user_files(mode: ModeArg = None) -> list[dict[str, Any]]:
        """Every file in the caller's folders in the MRX gateway, once each, newest
        first: `sha256` (pass it to tools), `name`, `type`, `size` (bytes),
        `uploaded_at`, `url` to download it, `folder` and `path` (for
        edit_user_files). Files in `tmp` (uploads, tool results) go a day after their
        last use (`expires`), those in `my_files` and in projects stay.
        `mode='bifti'` for the phantoms (pass one to select_phantom as `sha256`),
        `mode='sequence'` for sequence files (select_sequence `sha256`). One folder
        with its subfolders: list_user_folder."""
        return await files.list(mode or "all")

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_user_folder(folder: FolderArg = "", mode: ModeArg = None) -> dict[str, Any]:
        """One of the caller's folders: `folders` ({path, name}) and `files` (as in
        list_user_files). The top has three: `tmp` (uploads and tool results, gone a
        day after their last use unless moved to my_files), `my_files` (the user's
        own, in folders of their own) and `projects` (one per anyfield project, with
        the files it uses; kept by anyfield)."""
        return await files.folder(folder, mode or "all")

    @mcp.tool
    async def edit_user_files(
        action: Annotated[
            EditAction,
            Field(
                description="'move' (out of tmp, or within my_files, into `to`), 'copy' (from anywhere "
                "into `to`), 'delete' (from tmp or my_files), 'rename' (one file or folder in my_files, "
                "to `name`), 'make_folder' (items: the new folder in my_files)"
            ),
        ],
        items: Annotated[
            list[str],
            Field(
                description="Paths of files (`<folder>/<sha256>`) or folders, as the listings give them",
                min_length=1,
            ),
        ],
        to: Annotated[str | None, Field(description="move, copy: a folder in my_files")] = None,
        name: Annotated[str | None, Field(description="rename: the new name")] = None,
    ) -> dict[str, Any]:
        """Sort the caller's files. Everything the user changes is in my_files: tmp only
        empties (delete, or move a file out to keep it), a project is anyfield's (copy
        files out of it). The data is never copied: every folder links to the same
        stored file."""
        return await files.edit(action, items, to, name)

    @mcp.tool
    async def create_file_upload_url(
        file_name: Annotated[str, Field(description="Name to store the file under, e.g. 'brain.zip'")],
    ) -> dict[str, Any]:
        """A short-lived URL (`url`, valid `expires_in` seconds) to upload one file to
        the caller's files: PUT the bytes there, the response body is its sha256. The
        file upload tool uses it; an agent with a shell can too (`curl -T <path> <url>`)."""
        return await files.upload_url(file_name)

    @mcp.tool(app=AppConfig(resource_uri=UPLOAD_APP_URI), annotations={"readOnlyHint": True})
    async def open_file_upload() -> dict[str, Any]:
        """Show the file upload: the user drops files (or picks them) to store them in
        their files; each upload's name and sha256 come back to the chat. In clients
        without MCP Apps: use create_file_upload_url."""
        return await opened(None)

    @mcp.tool(app=AppConfig(resource_uri=LIST_APP_URI), annotations={"readOnlyHint": True})
    async def open_file_list(
        session_key: OptionalSessionKey = None,
        mode: Annotated[
            FileMode | None,
            Field(
                description="Fix what the list shows: 'all' files, only 'bifti' phantoms (the type "
                "column is left out) or only 'sequence' files. Omit to let the user switch."
            ),
        ] = None,
        download: Annotated[bool, Field(description="Show the download buttons")] = True,
        folder: Annotated[
            str | None, Field(description="The folder to open, e.g. `my_files/phantoms` (default: the top)")
        ] = None,
    ) -> dict[str, Any]:
        """Show the user's files by folder (tmp, my_files, projects; see
        list_user_folder) as a sortable table (name, type, size, uploaded) with
        download buttons; the search finds files in every folder. Clicking a name:
        without a session it sends `"name": <sha256>` to the chat; with a session it
        depends on the mode - in 'bifti' mode it makes the file the session's phantom,
        in 'sequence' mode its sequence, in 'all' mode nothing.
        E.g. mode='bifti' to let the user pick one of their phantoms. Returns every
        file (as list_user_files; with a session the session too)."""
        listed = await files.list(mode=mode or "all")
        return {**await opened(session_key), "files": listed, **({"folder": folder} if folder else {})}

    @mcp.tool(app=AppConfig(resource_uri=MANAGER_APP_URI), annotations={"readOnlyHint": True})
    async def open_file_manager() -> dict[str, Any]:
        """Show the file manager: the file upload above the file list (see
        open_file_upload and open_file_list), where the user also keeps files (moves
        them from tmp to my_files), sorts them into folders, renames and deletes them.
        Returns the files too."""
        return {**await opened(None), "files": await files.list()}

    app_html(mcp, UPLOAD_APP_URI, "File upload", "file-upload-app.html", base_url, static_dir)
    app_html(mcp, LIST_APP_URI, "File list", "file-list-app.html", base_url, static_dir)
    app_html(mcp, MANAGER_APP_URI, "File manager", "file-manager-app.html", base_url, static_dir)
