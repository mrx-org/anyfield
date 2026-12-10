"""What the gateway's `files_list` and `files_info` answer, built from short file
lists (tests)."""

from typing import Any


def _entries(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "path": f"{f.get('folder', 'tmp')}/{f['hash']}",
            "folder": f.get("folder", "tmp"),
            "sha256": f["hash"],
            "name": f["name"],
            "source": f.get("source", "upload"),
            "mime": f.get("type"),
            "size": f.get("size"),
            "added": f.get("uploaded_at"),
            "used": f.get("uploaded_at"),
        }
        for f in files
    ]


def _matches(f: dict[str, Any], query: str | None, type: str | None) -> bool:
    if query and query.lower() not in f["name"].lower() and query.lower() not in f["path"]:
        return False
    if type:
        mime, name = (f["mime"] or "").lower(), f["name"].lower()
        return any(mime.startswith(t) or mime.endswith(t) or name.endswith(f".{t}") for t in type.split(","))
    return True


def files_list(files: list[dict[str, Any]], arguments: dict[str, Any]) -> dict[str, Any]:
    """`files`: `{name, hash, type?, size?, uploaded_at?, folder?}` each (folder default
    `tmp`). Answers `files_list` for `arguments` (folder, recursive, query, type) as the
    gateway does, in one page."""
    folder = arguments.get("folder", "")
    recursive = arguments.get("recursive", False)
    listed = _entries(files)
    if folder:
        below = [
            f for f in listed if f["folder"] == folder or (recursive and f["folder"].startswith(f"{folder}/"))
        ]
        subfolders = sorted({f["folder"] for f in listed if f["folder"].startswith(f"{folder}/")})
        subfolders = [p for p in subfolders if recursive or p.count("/") == folder.count("/") + 1]
    else:
        below = listed if recursive else []
        subfolders = ["my_files", "projects", "tmp"]
    query, type = arguments.get("query"), arguments.get("type")
    return {
        "folder": folder,
        "folders": [
            {"path": p, "name": p.rsplit("/", 1)[-1]}
            for p in subfolders
            if not query or query.lower() in p.rsplit("/", 1)[-1].lower()
        ],
        "files": sorted((f for f in below if _matches(f, query, type)), key=lambda f: f["path"]),
        "next_cursor": None,
    }


def files_info(files: list[dict[str, Any]], arguments: dict[str, Any]) -> dict[str, Any]:
    """`files_info` for a sha256 (every place of it)."""
    return {"files": [f for f in _entries(files) if f["sha256"] == arguments["item"]]}
