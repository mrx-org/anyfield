"""The gateway keeps the files a project uses, for as long as the project exists.

Every project has the folder `projects/<project id>` in the folders of its user at the
gateway (see docs/files.md and docs/anyfield-files.md in the mcp-gateway). anyfield
links every file in the CAS that any state of the project refers to - a CAS phantom,
a CAS sequence, a measurement's results, a NIfTI opened from the gateway - so that undo
and old states still find them. Only anyfield may write there: the gateway accepts
`files_link_project` and `files_remove_project` only with a token it exchanged
(`act`), so only for a logged-in user.

Linking never fails a change: a link that did not happen is made up for when the
project is next opened in a container (`reconcile`), which links every file of every
state again. Linking a file twice costs only the call.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from fastmcp.exceptions import ToolError

from .auth import current_user

log = logging.getLogger(__name__)

Call = Callable[[str, dict[str, Any]], Awaitable[Any]]

_HASH = re.compile(r"[0-9a-f]{64}")
_MISSING = re.compile(r"Not in the CAS \(any more\): ([0-9a-f, ]+)")
# Projects reconciled in this container, at most this many remembered
MAX_RECONCILED = 10_000


def hashes_of(state: Any, gateway_url: str) -> dict[str, dict[str, str]]:
    """Every file in the CAS a state (as JSON) refers to: `{sha256: {"name"?}}`. Any
    object with a `sha256` of 64 hex digits, and any URL `<gateway>/files/<sha256>`;
    the name from the object's `name`, `file_name` or `title`."""
    prefix = f"{gateway_url.rstrip('/')}/files/"
    found: dict[str, dict[str, str]] = {}

    def add(sha256: str, obj: dict[str, Any] | None) -> None:
        name = None
        if obj is not None:
            name = obj.get("file_name") or obj.get("name") or obj.get("title")
        entry = found.setdefault(sha256, {})
        if isinstance(name, str) and name.strip() and "name" not in entry:
            entry["name"] = name.strip()[:255]

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            sha256 = value.get("sha256")
            if isinstance(sha256, str) and _HASH.fullmatch(sha256):
                add(sha256, value)
            for v in value.values():
                if isinstance(v, str) and v.startswith(prefix):
                    tail = v.removeprefix(prefix).split("?", 1)[0].lower()
                    if _HASH.fullmatch(tail):
                        add(tail, value)
                else:
                    walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(state)
    return found


class ProjectFiles:
    """Keeps `projects/<id>` at the gateway in step with a project's states. `call`
    is the gateway as the caller (server.build); without a login there is nothing to
    do (the gateway would refuse)."""

    def __init__(self, call: Call, gateway_url: str) -> None:
        self.call = call
        self.gateway_url = gateway_url.rstrip("/")
        self._reconciled: set[str] = set()
        self._tasks: set[asyncio.Task[Any]] = set()

    @staticmethod
    def active() -> bool:
        return current_user() is not None

    async def link(
        self, project_id: str, files: dict[str, dict[str, str]], name: str | None = None
    ) -> int | None:
        """Make the project keep `files` (see `hashes_of`); `name` its display name.
        Files the CAS has lost are left out (and logged). How many files the project
        keeps, `None` if linking failed (logged, never raised)."""
        if not self.active() or (not files and name is None):
            return None
        wanted = dict(files)
        for _ in range(2):
            args: dict[str, Any] = {
                "project": project_id,
                "files": [
                    {"sha256": h, **({"name": f["name"]} if f.get("name") else {})} for h, f in wanted.items()
                ],
            }
            if name is not None:
                args["name"] = name
            try:
                answer = await self.call("files_link_project", args)
                return int(answer.get("files", 0)) if isinstance(answer, dict) else None
            except ToolError as e:
                missing = _MISSING.search(str(e))
                if missing is None:
                    log.warning("could not link the files of project %s: %s", project_id, e)
                    return None
                lost = {h.strip() for h in missing.group(1).split(",")}
                log.warning(
                    "project %s refers to files the CAS lost: %s", project_id, ", ".join(sorted(lost))
                )
                wanted = {h: f for h, f in wanted.items() if h not in lost}
                if not wanted and name is None:
                    return None
            except Exception:
                log.warning("could not link the files of project %s", project_id, exc_info=True)
                return None
        return None

    async def link_change(self, project_id: str, old: Any, new: Any) -> None:
        """Link what the new state refers to and the old one did not."""
        before = hashes_of(old, self.gateway_url)
        added = {h: f for h, f in hashes_of(new, self.gateway_url).items() if h not in before}
        if added:
            await self.link(project_id, added)

    def link_change_later(self, project_id: str, old: Any, new: Any) -> None:
        """`link_change` in the background (logged, never raised)."""
        if not self.active():
            return
        self._background(self.link_change(project_id, old, new))

    def _background(self, work: Awaitable[Any]) -> None:
        async def go() -> None:
            try:
                await work
            except Exception:
                log.warning("background link failed", exc_info=True)

        task = asyncio.get_running_loop().create_task(go())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def remove(self, project_id: str) -> None:
        """The project is deleted: its files go back to the user's tmp at the gateway."""
        if not self.active():
            return
        try:
            await self.call("files_remove_project", {"project": project_id})
        except Exception:
            log.warning("could not remove the files of project %s", project_id, exc_info=True)

    async def reconcile(self, project_id: str, name: str, states: Iterable[Any]) -> int | None:
        """Link every file of every state of the project again (heals a link that
        failed, adopts projects from before the folders)."""
        files: dict[str, dict[str, str]] = {}
        for state in states:
            for h, f in hashes_of(state, self.gateway_url).items():
                files.setdefault(h, f)
        return await self.link(project_id, files, name)

    def reconcile_once(self, project_id: str, run: Callable[[], Awaitable[Any]]) -> None:
        """`run` (a reconcile of the project) in the background, the first time the
        project is opened in this container by a logged-in user."""
        if not self.active() or project_id in self._reconciled:
            return
        if len(self._reconciled) >= MAX_RECONCILED:
            self._reconciled.clear()
        self._reconciled.add(project_id)

        async def go() -> None:
            try:
                await run()
            except Exception:
                log.warning("could not reconcile the files of project %s", project_id, exc_info=True)

        task = asyncio.get_running_loop().create_task(go())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def settled(self) -> None:
        """Wait for the background reconciles (tests)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks))
