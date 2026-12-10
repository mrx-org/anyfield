"""What the gateway's `files_list` answers, built from short file lists (tests)."""

from typing import Any


def files_list(files: list[dict[str, Any]], arguments: dict[str, Any]) -> dict[str, Any]:
    """`files`: `{name, hash, type?, size?, uploaded_at?, folder?}` each (folder default
    `tmp`). Answers `files_list` for `arguments` (folder, recursive) as the gateway does."""
    folder = arguments.get("folder", "")
    listed = [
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
    if folder:
        below = [
            f
            for f in listed
            if f["folder"] == folder or (arguments.get("recursive") and f["folder"].startswith(f"{folder}/"))
        ]
        subfolders = sorted({f["folder"] for f in listed if f["folder"].startswith(f"{folder}/")})
        subfolders = [
            p for p in subfolders if arguments.get("recursive") or p.count("/") == folder.count("/") + 1
        ]
    else:
        below = listed if arguments.get("recursive") else []
        subfolders = ["my_files", "projects", "tmp"]
    return {
        "folder": folder,
        "folders": [{"path": p, "name": p.rsplit("/", 1)[-1]} for p in subfolders],
        "files": below,
    }
