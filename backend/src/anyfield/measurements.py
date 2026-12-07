"""Measurements: run a scanner configuration on a state through the gateway's
`measure` pipeline, and follow it to its end.

Every measurement has a record in a KV (`mr:<id>`, a Modal Dict, seen by every
container): the `Measurement`, the session it belongs to (if any), the app
instance that started it and the runner's handle (runner.py). With a session the
measurement is also in the session's state (`measurements`), written twice: when
it starts (`running`) and when it ends (`done`, `failed`, `cancelled`). In between
it is polled without writing. The end is written by the first poll that sees it
(`get_measurement`, `list_measurements`, from the UI or an AI), and only if the
measurement is still `running` in the session's current state: after an undo to
before its start nothing is written. A dry run is quick and runs within the call:
one write, already ended. Without a session only the record exists; the app
instance that started it finds it with `list_measurements`.

The measured state is the history node `node` (the session's head at the start):
it is the measurement's protocol.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastmcp.exceptions import ToolError
from pydantic import ValidationError

from .calllog import KV
from .models import FileRef, Measurement, Session, State
from .projects import Projects
from .runner import Call, Outcome, Runner, run
from .scanner import check_runnable, measure_args

# Measurements kept in a session's state (the oldest ended ones go first)
MAX_IN_STATE = 50
# Measurements an app instance (without a session) finds again
MAX_PER_INSTANCE = 50
# Single files of the pipeline's result, and the parts of its `reco`
FILE_ROLES = ("seq", "protocol", "phantom", "signal")
RECO_PARTS = ("npy", "magnitude", "phase")

Change = Callable[..., Awaitable[Session]]


def new_id() -> str:
    return "m_" + secrets.token_urlsafe(9)


def files_of(result: Any) -> dict[str, FileRef]:
    """The files of the pipeline's structured result by role (`reco` flattened to
    reco_npy, reco_magnitude, reco_phase). Entries that are no file are left out."""
    if not isinstance(result, dict):
        return {}
    found: dict[str, Any] = {k: result.get(k) for k in FILE_ROLES}
    reco = result.get("reco")
    if isinstance(reco, dict):
        found.update({f"reco_{k}": reco.get(k) for k in RECO_PARTS})
    out: dict[str, FileRef] = {}
    for role, f in found.items():
        if isinstance(f, dict):
            try:
                out[role] = FileRef.model_validate({k: f.get(k, "") for k in FileRef.model_fields})
            except ValidationError:
                continue
    return out


def ended(m: Measurement, outcome: Outcome, now: float | None = None) -> Measurement:
    """`m` after its call ended with `outcome`."""
    now = now or time.time()
    if outcome.get("ok"):
        result = outcome.get("result")
        warnings = result.get("warnings", []) if isinstance(result, dict) else []
        return m.model_copy(
            update={
                "status": "done",
                "ended_at": now,
                "files": files_of(result),
                "warnings": [str(w) for w in warnings or []],
            }
        )
    return m.model_copy(update={"status": "failed", "ended_at": now, "error": str(outcome.get("error"))})


def put_in(state: State, m: Measurement) -> State:
    """The state with `m` added (at most MAX_IN_STATE: the oldest ended ones go)."""
    ms = [*state.measurements, m]
    while len(ms) > MAX_IN_STATE:
        i = next((i for i, x in enumerate(ms) if x.status != "running"), 0)
        ms.pop(i)
    return state.model_copy(update={"measurements": ms})


def replace_running(state: State, m: Measurement) -> State:
    """The state with `m` instead of its entry, if that is still running; else unchanged."""
    ms = list(state.measurements)
    for i, x in enumerate(ms):
        if x.id == m.id and x.status == "running":
            ms[i] = m
            return state.model_copy(update={"measurements": ms})
    return state


class Measurements:
    """`kv`: the records. `runner`: where a long call runs. `call`: the gateway (for
    the dry run, within the request). `change(key, fn, mergeable=False)`: a change
    of a session's state (server.change)."""

    def __init__(
        self,
        kv: KV,
        runner: Runner | None,
        call: Call | None,
        projects: Projects,
        change: Change,
    ) -> None:
        self.kv = kv
        self.runner = runner
        self.call = call
        self.projects = projects
        self.change = change

    # --- starting ---------------------------------------------------------------

    async def start(
        self,
        state: State,
        *,
        session_key: str | None,
        node: str | None,
        instance: str | None,
        config: str | None = None,
        name: str | None = None,
    ) -> tuple[Measurement, int | None]:
        """Run the active configuration (or the saved one named `config`) on `state`.
        Returns the measurement and, with a session, its revision after the write."""
        if self.call is None or self.runner is None:
            raise ToolError("The MRX gateway is not available on this server.")
        scanner = state.scanner
        if config is None:
            mode, config_name = scanner.config.mode, scanner.config.name
        else:
            saved = scanner.configs.get(config)
            if saved is None:
                known = ", ".join(scanner.configs) or "none"
                raise ToolError(f"No configuration {config!r}. Saved: {known}")
            mode, config_name = saved.mode, config
        check_runnable(mode)
        args = measure_args(state, mode, name)
        m = Measurement(
            id=new_id(), mode=mode, config=config_name, status="running", started_at=time.time(), node=node
        )
        handle = None
        if mode == "dry_run":
            m = ended(m, await run(self.call, args))
        else:
            handle = await self.runner.start(args)
        await self._save(m, session_key, instance, handle)
        rev = None
        if session_key is not None:
            s = await self.change(session_key, lambda st: put_in(st, m), mergeable=False)
            rev = s.rev
        if instance and session_key is None:
            await self._index(instance, m.id)
        return m, rev

    # --- following -------------------------------------------------------------

    async def get(self, mid: str) -> tuple[Measurement, int | None]:
        """The measurement, polled: if its call ended, the end is recorded (and
        written to its session's state if it is still running there). Returns it
        and the session's revision if this wrote to it."""
        record = await self._record(mid)
        m = Measurement.model_validate(record["measurement"])
        if m.status == "running" and record.get("handle"):
            outcome = await self.runner.poll(record["handle"]) if self.runner else None
            if outcome is not None:
                m = ended(m, outcome)
                record["measurement"] = m.model_dump(mode="json")
                await self.kv.put(_key(mid), record)
        rev = await self._sync(record.get("session"), m) if m.status != "running" else None
        return m, rev

    async def cancel(self, mid: str) -> tuple[Measurement, int | None]:
        """Stop a running measurement (`cancelled`); an ended one stays as it is."""
        m, rev = await self.get(mid)
        if m.status != "running":
            return m, rev
        record = await self._record(mid)
        if record.get("handle") and self.runner is not None:
            await self.runner.cancel(record["handle"])
        m = m.model_copy(update={"status": "cancelled", "ended_at": time.time()})
        record["measurement"] = m.model_dump(mode="json")
        await self.kv.put(_key(mid), record)
        return m, await self._sync(record.get("session"), m)

    async def of_session(self, session_key: str) -> tuple[list[Measurement], int | None]:
        """The measurements in the session's current state, newest first, polled."""
        s = await self.projects.session(session_key)
        out, rev = [], None
        for m in reversed(s.state.measurements):
            if m.status == "running":
                try:
                    m, r = await self.get(m.id)
                    rev = r or rev
                except ToolError:  # no record (e.g. expired): as it is in the state
                    pass
            out.append(m)
        return out, rev

    async def of_instance(self, instance: str | None) -> list[Measurement]:
        """The measurements an app instance started without a session, newest first, polled."""
        if not instance:
            return []
        out = []
        for mid in reversed(await self.kv.get(_index_key(instance)) or []):
            try:
                out.append((await self.get(mid))[0])
            except ToolError:
                continue
        return out

    # --- the records -----------------------------------------------------------

    async def _record(self, mid: str) -> dict[str, Any]:
        record = await self.kv.get(_key(mid)) if mid.startswith("m_") else None
        if not isinstance(record, dict):
            raise ToolError(f"Unknown measurement {mid!r}.")
        return record

    async def _save(
        self, m: Measurement, session: str | None, instance: str | None, handle: str | None
    ) -> None:
        record = {
            "measurement": m.model_dump(mode="json"),
            "session": session,
            "instance": instance,
            "handle": handle,
        }
        await self.kv.put(_key(m.id), record)

    async def _index(self, instance: str, mid: str) -> None:
        ids = [*(await self.kv.get(_index_key(instance)) or []), mid][-MAX_PER_INSTANCE:]
        await self.kv.put(_index_key(instance), ids)

    async def _sync(self, session_key: str | None, m: Measurement) -> int | None:
        """Write the end of `m` into its session, if it is running in its current state.
        Returns the new revision if it wrote."""
        if session_key is None:
            return None
        s = await self.projects.store.get(session_key)
        if s is None or not any(x.id == m.id and x.status == "running" for x in s.state.measurements):
            return None
        s = await self.change(session_key, lambda st: replace_running(st, m), mergeable=False)
        return s.rev


def _key(mid: str) -> str:
    return f"mr:{mid}"


def _index_key(instance: str) -> str:
    return f"mi:{instance[:100]}"
