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

A simulation runs as a job of the runner (runner.py). A measurement at a scanner
(mode `measure`) is a scan job at the gateway: `measure` builds the sequence and
queues the job (the start, with `job` and the file seq),
and a poll asks the gateway `measure_result` (at most every POLL_S per measurement,
within the request; the record keeps when it last asked). Where the job is between
(queued, measuring, ...) is the poll's `progress`, not written to the state. The
scanner token goes only to the gateway's `measure` (as its argument `scanner`): it
is masked in the log and never stored in a record or a measurement.

Every measurement starts with its protocol script (file `protocol`, protocol.py):
the sequence with its parameters and the measured choices as a standalone `.py`,
written by anyfield and stored in the CAS. Without it the measurement still runs,
with a warning.

The measured state is the history node `node` (the session's head at the start):
it is the measurement's protocol. `apply_protocol` puts it onto the current state
as a new change (the choices and the configuration it ran with, named
`<configuration>@<sequence>`). Without a session the record keeps the protocol
(without the scanner token).
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter, ValidationError

from .calllog import KV
from .models import FileRef, Measurement, ScannerConfig, Sequence, Session, State
from .projects import Projects
from .runner import Call, Outcome, Runner, run
from .scanner import SECRET_KEYS, check_runnable, mask_text, measure_args, protocol_context, sequence_grid

# Measurements kept in a session's state (the oldest ended ones go first)
MAX_IN_STATE = 50
# Measurements an app instance (without a session) finds again
MAX_PER_INSTANCE = 50
# Single files of the pipeline's result, and the parts of its `reco`
FILE_ROLES = ("seq", "protocol", "phantom", "signal", "kspace")
RECO_PARTS = ("npy", "magnitude", "phase")
# A scan job (mode measure): the gateway is asked at most this often per measurement
POLL_S = 2.5
# ...and its errors in a row (an unknown job, a gateway that is down) end it as failed
MAX_POLL_ERRORS = 10
# The gateway's end states of a scan job, and the measurement's status for each
JOB_ENDS = {"done": "done", "cancelled": "cancelled", "failed": "failed", "expired": "failed"}

# What of a state a measurement's protocol is (besides the configuration)
PROTOCOL_FIELDS = ("phantom", "tissues", "fov", "matrix", "sequence")
_CONFIG = TypeAdapter(ScannerConfig)

Change = Callable[..., Awaitable[Session]]
# A sequence's parameters (sequences.SequenceCatalog.params): `{params: [{name, default}]}`
Params = Callable[[Sequence], Awaitable[dict[str, Any]]]
# A sequence's protocol script with a context (`_anyfield_json`), stored in the CAS
ProtocolFile = Callable[[Sequence, dict[str, Any]], Awaitable[FileRef]]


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
                "files": {**m.files, **files_of(result)},
                "warnings": [*m.warnings, *(str(w) for w in warnings or [] if str(w) not in m.warnings)],
            }
        )
    return m.model_copy(update={"status": "failed", "ended_at": now, "error": str(outcome.get("error"))})


def job_ended(m: Measurement, result: dict[str, Any], now: float) -> Measurement:
    """`m` after its scan job ended (`measure_result` with a status of JOB_ENDS)."""
    status = JOB_ENDS[result["status"]]
    warnings = [*m.warnings, *(str(w) for w in result.get("warnings") or [] if str(w) not in m.warnings)]
    update: dict[str, Any] = {"status": status, "ended_at": now, "warnings": warnings}
    if status == "done":
        update["files"] = {**m.files, **files_of(result)}
    elif status == "failed":
        update["error"] = str(result.get("error") or f"The scan job {result['status']}.")
    return m.model_copy(update=update)


def job_message(result: Any) -> str | None:
    """The gateway's message about a scan job (`job.message` of measure or measure_result)."""
    job = result.get("job") if isinstance(result, dict) else None
    message = job.get("message") if isinstance(job, dict) else None
    return str(message) if message else None


class Polled(NamedTuple):
    """A polled measurement, the session's revision if the poll wrote to it, and
    where its scan job is while it runs (mode measure: `{status, message}`)."""

    measurement: Measurement
    rev: int | None
    progress: dict[str, Any] | None


def ran_with(state: State, mode: str, config: str) -> dict[str, Any]:
    """The settings (with `mode`, without name) the configuration `config` had in
    `state` when it ran: the active one if it is that, else the saved one."""
    active = state.scanner.config
    if active.name == config and active.mode == mode:
        return active.model_dump(mode="json", exclude={"name"})
    saved = state.scanner.configs.get(config)
    if saved is not None and saved.mode == mode:
        return saved.model_dump(mode="json")
    return {"mode": mode}


def protocol_name(config: str, sequence: Sequence | None) -> str:
    """`<configuration>@<sequence>` (its function, else its file); a name that is one
    already keeps only its configuration part."""
    base = config.split("@", 1)[0] or config
    if sequence is None:
        return base
    return f"{base}@{sequence.func or sequence.name}"


def protocol_of(state: State, m: Measurement, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """The protocol of `m`, measured on `state`: its choices and the configuration it
    ran with (`settings`, default: as `state` had it), named after it and the sequence."""
    out = state.model_dump(mode="json", include=set(PROTOCOL_FIELDS))
    settings = settings if settings is not None else ran_with(state, m.mode, m.config)
    out["config"] = {"name": protocol_name(m.config, state.sequence), **settings}
    return out


def with_protocol(current: State, protocol: dict[str, Any]) -> State:
    """`current` with a measurement's protocol (protocol_of) in place of its choices
    and its active configuration; measurements, view and saved configurations stay."""
    picked = State.model_validate({k: protocol[k] for k in PROTOCOL_FIELDS})
    update: dict[str, Any] = {k: getattr(picked, k) for k in PROTOCOL_FIELDS}
    update["scanner"] = current.scanner.model_copy(
        update={"config": _CONFIG.validate_python(protocol["config"])}
    )
    return current.model_copy(update=update)


def without_secrets(settings: dict[str, Any]) -> dict[str, Any]:
    """Settings with every secret (the scanner token) emptied."""
    return {k: ("" if k in SECRET_KEYS else v) for k, v in settings.items()}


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
    of a session's state (server.change). `params`: a sequence's parameters, for
    the grid a measurement runs on (use_sequence_grid). `protocol_file`: a sequence's
    protocol script, stored (the file `protocol` of every measurement)."""

    def __init__(
        self,
        kv: KV,
        runner: Runner | None,
        call: Call | None,
        projects: Projects,
        change: Change,
        params: Params | None = None,
        protocol_file: ProtocolFile | None = None,
    ) -> None:
        self.kv = kv
        self.params = params
        self.protocol_file = protocol_file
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
    ) -> Polled:
        """Run the active configuration (or the saved one named `config`) on `state`.
        Returns the measurement, with a session its revision after the write, and
        the progress of its scan job (mode measure)."""
        if self.call is None or self.runner is None:
            raise ToolError("The MRX gateway is not available on this server.")
        scanner = state.scanner
        if config is None:
            mode, config_name = scanner.config.mode, scanner.config.name
            settings = scanner.config.model_dump(exclude={"name"})
        else:
            saved = scanner.configs.get(config)
            if saved is None:
                known = ", ".join(scanner.configs) or "none"
                raise ToolError(f"No configuration {config!r}. Saved: {known}")
            mode, config_name, settings = saved.mode, config, saved.model_dump()
        check_runnable(mode)
        token = settings.get("token") if mode == "measure" else None
        args = measure_args(state, mode, token)
        note = await self.use_sequence_grid(state, args)
        m = Measurement(
            id=new_id(),
            mode=mode,
            config=config_name,
            status="running",
            started_at=time.time(),
            node=node,
            warnings=[note] if note else [],
        )
        m = await self.with_protocol(m, state, args, without_secrets(ran_with(state, mode, config_name)))
        handle = job = None
        if mode == "dry_run":
            m = ended(m, await run(self.call, args))
        elif mode == "measure":
            m, job = self._job_started(m, await run(self.call, args), args, token or "")
        else:
            handle = await self.runner.start(args)
        # Without a session there is no node: the record keeps the protocol
        protocol = None
        if node is None:
            protocol = protocol_of(state, m, without_secrets(ran_with(state, mode, config_name)))
        await self._save(m, session_key, instance, handle, protocol, job)
        rev = None
        if session_key is not None:
            s = await self.change(session_key, lambda st: put_in(st, m), mergeable=False)
            rev = s.rev
        if instance and session_key is None:
            await self._index(instance, m.id)
        return Polled(m, rev, _progress(m, job))

    async def with_protocol(
        self, m: Measurement, state: State, args: dict[str, Any], settings: dict[str, Any]
    ) -> Measurement:
        """`m` with its protocol script (file `protocol`): the state's sequence and
        choices, with the FOV and matrix it runs on (`args`) and the configuration
        (`settings`, without secrets). A failure is a warning, not the measurement's."""
        if self.protocol_file is None or state.sequence is None:
            return m
        context = protocol_context(state, {"name": m.config, **settings})
        context["fov"], context["matrix"] = args["fov"], args["matrix"]
        try:
            ref = await self.protocol_file(state.sequence, context)
        except Exception as e:  # noqa: BLE001 - the measurement runs without it
            return m.model_copy(update={"warnings": [*m.warnings, f"No protocol script: {e}"]})
        return m.model_copy(update={"files": {**m.files, "protocol": ref}})

    async def use_sequence_grid(self, state: State, args: dict[str, Any]) -> str | None:
        """Interim, until the FOV planner and the sequence share one geometry: the
        `fov` size and `matrix` of `args` become the sequence's own (sequence_grid),
        so the simulation grid fits what the sequence encodes (a FOV much thicker
        than its slice leaves rapisim no sample). The FOV's centre stays. Returns a
        warning if that changed the planned grid; unchanged if the parameters cannot
        be read."""
        if self.params is None or state.sequence is None:
            return None
        try:
            answer = await self.params(state.sequence)
        except Exception:  # noqa: BLE001 - without them the planned grid stays
            return None
        values = {
            p["name"]: p.get("default")
            for p in answer.get("params", [])
            if isinstance(p, dict) and isinstance(p.get("name"), str)
        } | dict(state.sequence.params)
        fov, matrix = sequence_grid(values, args["fov"], args["matrix"])
        if fov["size_mm"] == list(args["fov"]["size_mm"]) and matrix == list(args["matrix"]):
            return None
        args["fov"], args["matrix"] = fov, matrix
        size = " x ".join(f"{s:g}" for s in fov["size_mm"])
        return (
            f"FOV and matrix taken from the sequence: {size} mm, {'x'.join(map(str, matrix))} "
            "(the planned FOV's size and matrix are not used yet, only its centre)"
        )

    def _job_started(
        self, m: Measurement, outcome: Outcome, args: dict[str, Any], token: str
    ) -> tuple[Measurement, dict[str, Any] | None]:
        """`m` after `measure` queued its scan job (running, with `job`, seq and
        protocol), or failed; and what the record keeps to follow the job."""
        now = time.time()
        if not outcome.get("ok"):
            error = mask_text(str(outcome.get("error")), [token])
            return m.model_copy(update={"status": "failed", "ended_at": now, "error": error}), None
        result = outcome.get("result")
        job = result.get("job") if isinstance(result, dict) else None
        if not isinstance(job, dict) or not job.get("id"):
            error = "The MRX gateway queued no scan job."
            return m.model_copy(update={"status": "failed", "ended_at": now, "error": error}), None
        m = ended(m, outcome).model_copy(
            update={"status": "running", "ended_at": None, "job": str(job["id"])}
        )
        follow = {
            "fov": args["fov"],
            "matrix": args["matrix"],
            "status": str(job.get("status") or "queued"),
            "message": job_message(result),
            "polled_at": now,
            "errors": 0,
        }
        return m, follow

    # --- following -------------------------------------------------------------

    async def get(self, mid: str) -> Polled:
        """The measurement, polled: if its call (or scan job) ended, the end is
        recorded (and written to its session's state if it is still running there)."""
        record = await self._record(mid)
        m = Measurement.model_validate(record["measurement"])
        if m.status == "running" and record.get("handle"):
            outcome = await self.runner.poll(record["handle"]) if self.runner else None
            if outcome is not None:
                m = ended(m, outcome)
                record["measurement"] = m.model_dump(mode="json")
                await self.kv.put(_key(mid), record)
        elif m.status == "running" and m.job and isinstance(record.get("job"), dict):
            m = await self._poll_job(m, record)
        rev = await self._sync(record.get("session"), m) if m.status != "running" else None
        return Polled(m, rev, _progress(m, record.get("job")))

    async def _poll_job(self, m: Measurement, record: dict[str, Any]) -> Measurement:
        """Ask the gateway where the scan job of `m` is (at most every POLL_S): its end,
        or its progress in the record."""
        follow = record["job"]
        now = time.time()
        if self.call is None or now - float(follow.get("polled_at") or 0) < POLL_S:
            return m
        follow["polled_at"] = now
        args = {"job": m.job, "fov": follow["fov"], "matrix": follow["matrix"], "wait": 0}
        try:
            result = await self.call("measure_result", args)
        except Exception as e:  # noqa: BLE001 - a gateway that is down or a job it does not know
            follow["errors"] = int(follow.get("errors") or 0) + 1
            if follow["errors"] >= MAX_POLL_ERRORS:
                error = f"The scan job could not be followed: {str(e) or type(e).__name__}"
                m = m.model_copy(update={"status": "failed", "ended_at": now, "error": error})
        else:
            follow["errors"] = 0
            status = result.get("status") if isinstance(result, dict) else None
            if isinstance(status, str) and status:
                follow["status"] = status
                follow["message"] = job_message(result)
                if status in JOB_ENDS:
                    m = job_ended(m, result, now)
        record["measurement"] = m.model_dump(mode="json")
        await self.kv.put(_key(m.id), record)
        return m

    async def cancel(self, mid: str) -> Polled:
        """Stop a running measurement (`cancelled`; a scan job is cancelled at the
        gateway); an ended one stays as it is."""
        polled = await self.get(mid)
        m = polled.measurement
        if m.status != "running":
            return polled
        record = await self._record(mid)
        if record.get("handle") and self.runner is not None:
            await self.runner.cancel(record["handle"])
        elif m.job and self.call is not None:
            try:
                await self.call("scan_cancel", {"job": m.job})
            except Exception as e:
                raise ToolError(f"The scan job could not be cancelled: {str(e) or type(e).__name__}") from e
            if isinstance(record.get("job"), dict):
                record["job"].update({"status": "cancelled", "message": None})
        m = m.model_copy(update={"status": "cancelled", "ended_at": time.time()})
        record["measurement"] = m.model_dump(mode="json")
        await self.kv.put(_key(mid), record)
        return Polled(m, await self._sync(record.get("session"), m), None)

    async def protocol(self, mid: str, session_key: str | None) -> dict[str, Any]:
        """The protocol of a measurement (protocol_of): with a session from its node in
        the session's project, else from the record."""
        if session_key is not None:
            s = await self.projects.session(session_key)
            m = next((x for x in s.state.measurements if x.id == mid), None)
            if m is None:
                m = Measurement.model_validate((await self._record(mid))["measurement"])
            if m.node is None:
                raise ToolError(f"Measurement {mid!r} has no measured state in this session's history.")
            node = await self.projects.node(s.project, m.node)
            return protocol_of(node.state, m)
        record = await self._record(mid)
        if not isinstance(record.get("protocol"), dict):
            raise ToolError(f"The measured state of {mid!r} is not known: give the session_key it ran in.")
        return record["protocol"]

    async def apply_protocol(
        self, mid: str, session_key: str | None
    ) -> tuple[dict[str, Any], Session | None]:
        """The protocol of a measurement and, with a session, the session after putting it
        onto its current state as a new change (not a jump back: the history goes on)."""
        protocol = await self.protocol(mid, session_key)
        if session_key is None:
            return protocol, None
        s = await self.change(session_key, lambda st: with_protocol(st, protocol), mergeable=False)
        return protocol, s

    async def of_session(
        self, session_key: str
    ) -> tuple[list[Measurement], int | None, dict[str, dict[str, Any]]]:
        """The measurements in the session's current state, newest first, polled; the
        session's revision if a poll wrote to it; the progress of running scan jobs by id."""
        s = await self.projects.session(session_key)
        out, rev, progress = [], None, {}
        for m in reversed(s.state.measurements):
            if m.status == "running":
                try:
                    polled = await self.get(m.id)
                except ToolError:  # no record (e.g. expired): as it is in the state
                    pass
                else:
                    m, rev = polled.measurement, polled.rev or rev
                    if polled.progress is not None:
                        progress[m.id] = polled.progress
            out.append(m)
        return out, rev, progress

    async def of_instance(self, instance: str | None) -> tuple[list[Measurement], dict[str, dict[str, Any]]]:
        """The measurements an app instance started without a session, newest first,
        polled; the progress of running scan jobs by id."""
        if not instance:
            return [], {}
        out, progress = [], {}
        for mid in reversed(await self.kv.get(_index_key(instance)) or []):
            try:
                polled = await self.get(mid)
            except ToolError:
                continue
            out.append(polled.measurement)
            if polled.progress is not None:
                progress[mid] = polled.progress
        return out, progress

    # --- the records -----------------------------------------------------------

    async def _record(self, mid: str) -> dict[str, Any]:
        record = await self.kv.get(_key(mid)) if mid.startswith("m_") else None
        if not isinstance(record, dict):
            raise ToolError(f"Unknown measurement {mid!r}.")
        return record

    async def _save(
        self,
        m: Measurement,
        session: str | None,
        instance: str | None,
        handle: str | None,
        protocol: dict[str, Any] | None = None,
        job: dict[str, Any] | None = None,
    ) -> None:
        record = {
            "measurement": m.model_dump(mode="json"),
            "session": session,
            "instance": instance,
            "handle": handle,
        }
        if protocol is not None:
            record["protocol"] = protocol
        if job is not None:
            record["job"] = job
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


def _progress(m: Measurement, job: Any) -> dict[str, Any] | None:
    """Where the scan job of a running measurement is (`{status, message}`), else None."""
    if m.status != "running" or not isinstance(job, dict):
        return None
    return {"status": job.get("status") or "queued", "message": job.get("message")}


def _key(mid: str) -> str:
    return f"mr:{mid}"


def _index_key(instance: str) -> str:
    return f"mi:{instance[:100]}"
