"""The call log of a project: every tool call made for one of its sessions (by the
website, an MCP App or an AI), with who made it, what changed, how long it took,
the MRX gateway calls it made and how it failed; plus events the UI reports
(`log_event`). For debugging: `get_session_log`, `open_log_viewer` (log_tools.py).

Not part of the session state or the history, and not durable: only in a KV (a
Modal Dict, whose entries expire after 7 days unused), at most `KEEP` chunks per
project.

Storage: chunks `lc:<project>:<n>` of up to `CHUNK` entries, `n` counting up per
project. A container claims a chunk atomically (`put(..., skip_if_exists=True)`),
is then its only writer and rewrites it at most every `FLUSH_S` while it is open
(until it is full or `OPEN_S` without a new entry). `lh:<project>` is a hint of
the newest `n`; readers look past it. Readers poll with a cursor: the oldest chunk
that may still change. An entry keeps its `id` when it changes (several of the
same call in a row are one entry, `count`); a reader replaces it by `id`.

Polls are not logged (`get_state` with `known_rev`, the UI's `get_history`, the
log itself), nor calls without a session (no project to put them in).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, Protocol

import mcp_types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult

log = logging.getLogger(__name__)

CHUNK = 100  # entries per chunk
KEEP = 100  # chunks per project (older ones are deleted)
FLUSH_S = 1.0  # a container writes its open chunks at most this often
OPEN_S = 120.0  # a chunk without a new entry for this long is closed
CLOSED_S = OPEN_S + 30.0  # readers treat a chunk as closed after this (clock skew, flush)
MERGE_S = 5.0  # the same call again within this is counted, not a new entry
MAX_ARG = 2000  # characters of one argument (JSON) in the log
MAX_GATEWAY = 20  # gateway calls listed per entry
MAX_STACK = 4000  # characters of a stack
MAX_READ = 500  # entries per read

# Not logged as calls: reading the log, and log_event (it is its own entry)
UNLOGGED = {"get_session_log", "log_event", "get_server_status"}
# Not logged when the UI calls them: it polls them
UI_POLLS = {"get_history", "get_measurement", "list_measurements"}
# Tools that are not counted together with the one before (each is a step of its own)
UNMERGED = {"create_session", "delete_session", "rename_session", "undo", "redo", "goto_state"}

_current: ContextVar[dict[str, Any] | None] = ContextVar("anyfield_calllog_entry", default=None)


# --- KV --------------------------------------------------------------------


class KV(Protocol):
    async def get(self, key: str) -> Any: ...
    async def put(self, key: str, value: Any, skip_if_exists: bool = False) -> bool: ...
    async def pop(self, key: str) -> None: ...


class MemoryKV:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.data.get(key)

    async def put(self, key: str, value: Any, skip_if_exists: bool = False) -> bool:
        if skip_if_exists and key in self.data:
            return False
        # Stored as JSON like on Modal: no shared mutable objects between writer and reader
        self.data[key] = json.loads(json.dumps(value))
        return True

    async def pop(self, key: str) -> None:
        self.data.pop(key, None)


class ModalKV:
    """A Modal Dict (`anyfield-logs`)."""

    def __init__(self, dict_) -> None:
        self.dict = dict_

    async def get(self, key: str) -> Any:
        return await self.dict.get.aio(key)

    async def put(self, key: str, value: Any, skip_if_exists: bool = False) -> bool:
        return await self.dict.put.aio(key, value, skip_if_exists=skip_if_exists)

    async def pop(self, key: str) -> None:
        await self.dict.pop.aio(key, None)


# --- What the current call adds ---------------------------------------------


def note(**fields: Any) -> None:
    """Add to the entry of the current tool call (if it is logged), e.g. the keys a
    change touched and the history node it led to (projects.py)."""
    entry = _current.get()
    if entry is not None:
        entry.update({k: v for k, v in fields.items() if v is not None})


def detach() -> None:
    """Leave the entry of the current tool call: for a task that outlives the call
    (its entry is written by then; runner.TaskRunner)."""
    _current.set(None)


def traced(call: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """`call` (the gateway's `call_tool`) with every call listed in the entry of the
    tool call it is made for: tool, arguments (secrets masked), duration, error."""

    async def wrapper(name: str, arguments: dict[str, Any] | None = None) -> Any:
        entry = _current.get()
        start = time.monotonic()
        error = None
        try:
            return await call(name, arguments)
        except Exception as e:
            error = str(e) or type(e).__name__
            raise
        finally:
            if entry is not None:
                from .scanner import gateway_secrets, mask_gateway, mask_text

                calls = entry.setdefault("gateway", [])
                if len(calls) < MAX_GATEWAY:
                    args = arguments or {}
                    sub = {"tool": name, "args": summarize(mask_gateway(name, args)), "ms": _ms(start)}
                    if error is not None:
                        sub["error"] = mask_text(error, gateway_secrets(name, args))[:MAX_ARG]
                    calls.append(sub)
                else:
                    entry["gateway_more"] = entry.get("gateway_more", 0) + 1

    return wrapper


def summarize(args: dict[str, Any]) -> dict[str, Any]:
    """The arguments for the log: without the session key, secrets masked (the
    scanner token, scanner.mask), each at most MAX_ARG characters of JSON."""
    from .scanner import mask

    out: dict[str, Any] = {}
    for k, v in mask(args).items():
        if k == "session_key":
            continue
        try:
            text = json.dumps(v, separators=(",", ":"), default=str)
        except (TypeError, ValueError):
            text = repr(v)
        out[k] = v if len(text) <= MAX_ARG else f"{text[:MAX_ARG]}…({len(text) - MAX_ARG} more)"
    return out


def _ms(start: float) -> int:
    return round((time.monotonic() - start) * 1000)


# --- The log ---------------------------------------------------------------


class _Open:
    """A chunk this container writes."""

    def __init__(self, n: int, now: float) -> None:
        self.n = n
        self.entries: list[dict[str, Any]] = []
        self.updated = now
        self.dirty = False


class CallLog:
    def __init__(self, kv: KV, clock: Callable[[], float] = time.time, flush_s: float = FLUSH_S) -> None:
        self.kv = kv
        self.clock = clock
        self.flush_s = flush_s
        self.writer = uuid.uuid4().hex[:8]
        self._count = 0
        self._open: dict[str, _Open] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._flush_task: asyncio.Task | None = None

    def _lock(self, project: str) -> asyncio.Lock:
        return self._locks.setdefault(project, asyncio.Lock())

    # --- writing ---

    async def add(self, project: str, entry: dict[str, Any]) -> dict[str, Any]:
        """Add an entry (or count it to the one before, see `mergeable`); written
        within `flush_s`. Returns the entry as logged."""
        async with self._lock(project):
            now = self.clock()
            chunk = self._open.get(project)
            if chunk is not None and chunk.entries:
                last = chunk.entries[-1]
                if now - chunk.updated < OPEN_S and mergeable(last, entry):
                    merge(last, entry)
                    chunk.updated, chunk.dirty = now, True
                    self._schedule()
                    return last
            if chunk is None or len(chunk.entries) >= CHUNK or now - chunk.updated >= OPEN_S:
                if chunk is not None and chunk.dirty:
                    await self._write(project, chunk)
                chunk = await self._claim(project, now)
                self._open[project] = chunk
            self._count += 1
            entry = {"id": f"{self.writer}-{self._count}", **entry}
            chunk.entries.append(entry)
            chunk.updated, chunk.dirty = now, True
            self._schedule()
            return entry

    async def _claim(self, project: str, now: float) -> _Open:
        n = (await self.kv.get(f"lh:{project}") or 0) + 1
        while not await self.kv.put(f"lc:{project}:{n}", self._body([], now), skip_if_exists=True):
            n += 1
        await self.kv.put(f"lh:{project}", n)
        if n > KEEP:
            await self.kv.pop(f"lc:{project}:{n - KEEP}")
        return _Open(n, now)

    def _body(self, entries: list[dict[str, Any]], updated: float) -> dict[str, Any]:
        return {"writer": self.writer, "updated": updated, "entries": entries}

    def _schedule(self) -> None:
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.get_running_loop().create_task(self._flush_later())

    async def _flush_later(self) -> None:
        await asyncio.sleep(self.flush_s)
        await self.flush()

    async def flush(self) -> None:
        """Write the open chunks that changed; forget the closed ones."""
        now = self.clock()
        for project, chunk in list(self._open.items()):
            if chunk.dirty:
                await self._write(project, chunk)
            elif now - chunk.updated >= OPEN_S:
                self._open.pop(project, None)
                self._locks.pop(project, None)

    async def _write(self, project: str, chunk: _Open) -> None:
        chunk.dirty = False
        try:
            await self.kv.put(f"lc:{project}:{chunk.n}", self._body(chunk.entries, chunk.updated))
        except Exception:
            log.warning("call log: writing %s:%s failed", project, chunk.n, exc_info=True)

    async def delete(self, project: str) -> None:
        """The project's log, gone (with the project)."""
        self._open.pop(project, None)
        head = await self._head(project)
        for n in range(max(1, head - KEEP + 1), head + 1):
            await self.kv.pop(f"lc:{project}:{n}")
        await self.kv.pop(f"lh:{project}")

    # --- reading ---

    async def _head(self, project: str) -> int:
        n = await self.kv.get(f"lh:{project}") or 0
        while await self.kv.get(f"lc:{project}:{n + 1}") is not None:
            n += 1
        return n

    async def read(
        self,
        project: str,
        *,
        cursor: str | None = None,
        before: int | None = None,
        limit: int = 100,
        keep: Callable[[dict[str, Any]], bool] = lambda e: True,
    ) -> dict[str, Any]:
        """Entries (oldest first) that pass `keep`.

        - No cursor: the newest `limit`. `cursor` in the answer: pass it to get
          what is new or changed since (entries with an `id` seen before replace it).
        - `cursor`: everything new or changed since then (at most MAX_READ).
        - `before` (the answer's `older`, None when there is nothing older): about
          `limit` entries before those (whole chunks).
        """
        # Our own open chunks first, so a read right after a call sees it
        await self.flush()
        limit = max(1, min(limit, MAX_READ))
        now = self.clock()
        head = await self._head(project)
        oldest = max(1, head - KEEP + 1)
        entries: list[dict[str, Any]] = []
        open_ns: list[int] = []
        older: int | None = None

        async def chunk(n: int) -> list[dict[str, Any]]:
            body = await self.kv.get(f"lc:{project}:{n}")
            if body is None:
                return []
            if now - body.get("updated", 0) < CLOSED_S:
                open_ns.append(n)
            return [e for e in body.get("entries", []) if keep(e)]

        if cursor is not None:
            start = max(oldest, _int(cursor))
            for n in range(start, head + 1):
                entries.extend(await chunk(n))
            entries.sort(key=lambda e: e["time"])
            entries = entries[-MAX_READ:]
        else:
            # Whole chunks, newest first, until there are `limit` (a few more at most)
            n = min(head, before - 1) if before is not None else head
            while n >= oldest and len(entries) < limit:
                entries = [*(await chunk(n)), *entries]
                n -= 1
            entries.sort(key=lambda e: e["time"])
            older = n + 1 if n >= oldest else None
        next_cursor = min(open_ns) if open_ns else head + 1
        if before is not None:
            next_cursor = None  # paging back does not move the live view
        return {
            "entries": entries,
            "cursor": None if next_cursor is None else str(next_cursor),
            "older": older,
        }


def _int(cursor: str) -> int:
    try:
        return int(cursor)
    except ValueError as e:
        raise ValueError(f"Invalid cursor {cursor!r}: pass the `cursor` of the last answer.") from e


def mergeable(last: dict[str, Any], new: dict[str, Any]) -> bool:
    """The same call again right after (e.g. dragging the FOV box, a repeated read):
    same kind, tool, session, actor and app instance, same outcome, within MERGE_S."""
    same = ("kind", "tool", "session", "actor", "instance", "error", "message")
    return (
        new.get("tool") not in UNMERGED
        and all(last.get(k) == new.get(k) for k in same)
        and new["time"] - last.get("end", last["time"]) < MERGE_S
    )


def merge(last: dict[str, Any], new: dict[str, Any]) -> None:
    last["count"] = last.get("count", 1) + 1
    last["end"] = new.get("end", new["time"])
    for k in ("args", "node", "rev", "detail"):
        if k in new:
            last[k] = new[k]
    if "ms" in new:
        last["ms"] = last.get("ms", 0) + new["ms"]
    if new.get("change"):
        last["change"] = list(dict.fromkeys([*last.get("change", []), *new["change"]]))
    if new.get("gateway"):
        calls = last.setdefault("gateway", [])
        room = MAX_GATEWAY - len(calls)
        calls.extend(new["gateway"][:room])
        extra = len(new["gateway"]) - max(room, 0) + new.get("gateway_more", 0)
        if extra > 0:
            last["gateway_more"] = last.get("gateway_more", 0) + extra


def matches(
    session: str | None, tool: str | None, actor: str | None, errors_only: bool
) -> Callable[[dict[str, Any]], bool]:
    """A filter for `CallLog.read`: this session (None: all of the project), the tool
    (or event kind), a part of the actor's name, only errors."""
    actor_lower = actor.lower() if actor else None

    def keep(e: dict[str, Any]) -> bool:
        if session is not None and e.get("session") != session:
            return False
        if tool and e.get("tool") != tool and e.get("event") != tool:
            return False
        if actor_lower and actor_lower not in str(e.get("actor", "")).lower():
            return False
        return not errors_only or "error" in e or e.get("event") == "error"

    return keep


# --- Recording every tool call ------------------------------------------------


def _skip(tool: str, args: dict[str, Any], meta: dict[str, Any]) -> bool:
    """Polls, which would bury everything else: the session's `get_state` with
    `known_rev`, the UI's `get_history` and measurement polls, reading the log."""
    if tool in UNLOGGED:
        return True
    if tool == "get_state" and args.get("known_rev") is not None:
        return True
    return tool in UI_POLLS and bool(meta.get("anyfield/client"))


class CallLogMiddleware(Middleware):
    """Logs every tool call made for a session (its `session_key`, else the session
    the calling app is bound to: `_meta["anyfield/session"]`) into its project's log.
    `project_of(key)`: the project of a session (None: unknown key). `actor()`: who
    calls (projects.current_actor)."""

    def __init__(
        self,
        calllog: CallLog,
        project_of: Callable[[str], Awaitable[str | None]],
        actor: Callable[[], str],
    ) -> None:
        self.log = calllog
        self.project_of = project_of
        self.actor = actor
        self._projects: OrderedDict[str, str] = OrderedDict()

    async def _project(self, key: str) -> str | None:
        """A session never changes its project: cached."""
        p = self._projects.get(key)
        if p is None:
            p = await self.project_of(key)
            if p is None:
                return None
            self._projects[key] = p
            if len(self._projects) > 10000:
                self._projects.popitem(last=False)
        return p

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        tool = context.message.name
        args = context.message.arguments or {}
        meta = _meta(context)
        key = args.get("session_key") or meta.get("anyfield/session")
        if _skip(tool, args, meta) or (key is not None and not isinstance(key, str)):
            return await call_next(context)
        project = None
        if key:
            try:
                project = await self._project(key)
            except Exception:
                log.debug("call log: no project for the session", exc_info=True)
        if project is None and tool != "create_project":
            return await call_next(context)

        entry: dict[str, Any] = {"kind": "call", "time": self.log.clock(), "tool": tool, "session": key}
        entry.update(_who(meta, self.actor))
        entry["args"] = summarize(args)
        token = _current.set(entry)
        start = time.monotonic()
        try:
            result = await call_next(context)
        except Exception as e:
            entry["error"] = str(e) or type(e).__name__
            if not _is_tool_error(e):
                entry["stack"] = "".join(traceback.format_exception(e))[-MAX_STACK:]
            raise
        else:
            sc = result.structured_content if isinstance(result.structured_content, dict) else {}
            if isinstance(sc.get("rev"), int):
                entry["rev"] = sc["rev"]
            if tool == "create_project" and isinstance(sc.get("key"), str):
                entry["session"] = sc["key"]
                project = (sc.get("project") or {}).get("id")
                if project:
                    self._projects[sc["key"]] = project
            elif tool == "create_session" and isinstance(sc.get("key"), str):
                entry["new_session"] = sc["key"]
            return result
        finally:
            _current.reset(token)
            entry["ms"] = _ms(start)
            entry["end"] = self.log.clock()
            if project:
                try:
                    await self.log.add(project, entry)
                except Exception:
                    log.warning("call log: adding an entry failed", exc_info=True)


def _meta(context: MiddlewareContext) -> dict[str, Any]:
    try:
        rc = context.fastmcp_context.request_context if context.fastmcp_context else None
        meta = rc.meta if rc else None
    except (RuntimeError, AttributeError):
        return {}
    if meta is None:
        return {}
    if isinstance(meta, dict):
        return meta
    return meta.model_dump() if hasattr(meta, "model_dump") else dict(meta)


def _who(meta: dict[str, Any], actor: Callable[[], str]) -> dict[str, Any]:
    """Who calls: the actor as in the history, and the anyfield app (`anyfield/tool`,
    e.g. fov_viewer) and its instance (one per page or app)."""
    out: dict[str, Any] = {"actor": actor()}
    for field, k in (("app", "anyfield/tool"), ("instance", "anyfield/instance")):
        v = meta.get(k)
        if isinstance(v, str) and v:
            out[field] = v[:100]
    return out


def _is_tool_error(e: Exception) -> bool:
    from fastmcp.exceptions import ToolError

    return isinstance(e, ToolError) or isinstance(getattr(e, "__cause__", None), ToolError)


async def record_event(
    calllog: CallLog,
    project: str,
    session: str,
    event: str,
    message: str,
    detail: Any,
    actor: Callable[[], str],
) -> dict[str, Any]:
    """An event the UI (or an AI) reports for a session: `event` error, warning, info
    or action. The `log_event` call is not logged itself: this is its entry."""
    entry: dict[str, Any] = {"kind": "event", "time": calllog.clock(), "session": session, "event": event}
    entry.update(_who(current_meta(), actor))
    entry["message"] = message
    if detail is not None:
        entry["detail"] = summarize({"detail": detail})["detail"]
    return await calllog.add(project, entry)


def current_meta() -> dict[str, Any]:
    try:
        from fastmcp.server.dependencies import get_context

        rc = get_context().request_context
        meta = rc.meta if rc else None
    except (RuntimeError, AttributeError):
        return {}
    if meta is None:
        return {}
    return meta if isinstance(meta, dict) else meta.model_dump() if hasattr(meta, "model_dump") else {}
