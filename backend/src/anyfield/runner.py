"""Where a measurement's job runs (a dry run or a simulation) while the tool call that
started it has long returned, and what the job does.

`run_measurement` answers at once: the measurement is in the list, running, before
any gateway call. The job then does the rest (`run_job`):

1. preparing: the geometry (seq_geometry.SequenceGeometry.prepare): the user's FoV
   as a box and the transform the sequence is loaded with, the Field of Crop, the
   simulation grid and the phantom's bounding box,
2. the gateway's `measure` pipeline (building the sequence, simulating,
   reconstructing: its progress notifications),
3. beside it, the measurement's protocol script (protocol.py), stored in the CAS.

It reports what it got in a record of its own in the measurements' KV
(`mp:<id>`, `Report`), which only it writes: the stage, warnings, the pipeline's
outcome as soon as it is there, the protocol file once it is stored. A poll
(measurements.py) reads that record: the outcome ends the measurement while the
protocol may still be coming (`Measurement.pending`).

On Modal, anyfield runs several containers and stateless HTTP: the poll of a
measurement can reach another container than the one that started it, and a
container is stopped once it has no requests for a while (`scaledown_window`),
whatever asyncio tasks it still has. A task in the web container is therefore not
safe. `ModalRunner` spawns the job as a Modal function of its own (`measure_job`
in modal_app.py): it runs in its own container until it is done, and any container
can ask whether it is over by its id (`FunctionCall`). The user's gateway token is
exchanged in the request and handed to the job (the gateway checks it when a call
starts: the job makes its calls within a minute or two of that).

`TaskRunner` runs the job as an asyncio task in this process: for tests and the
local test server (one process). A handle it does not know (another process)
reports the measurement as lost.

An outcome is `{"ok": True, "result": <the pipeline's structured result>}` or
`{"ok": False, "error": <text>}`; `poll` returns None while the job runs.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import TypeAdapter

from . import calllog
from .calllog import KV
from .models import FileRef, Sequence

log = logging.getLogger(__name__)

Call = Callable[[str, dict[str, Any]], Awaitable[Any]]
Outcome = dict[str, Any]
# A gateway tool's progress notification: (progress, total, message)
OnProgress = Callable[[float, float | None, str | None], Awaitable[None]]
# A gateway call that passes the tool's progress notifications on
ProgressCall = Callable[[str, dict[str, Any], OnProgress | None], Awaitable[Any]]
# Completes the arguments of `measure` with the geometry (seq_geometry.SequenceGeometry.prepare):
# (spec["geometry"], args) -> warnings
Prepare = Callable[[dict[str, Any], dict[str, Any]], Awaitable[list[str]]]
# A sequence's protocol script with a context (`_anyfield_json`), stored in the CAS
ProtocolFile = Callable[[Sequence, dict[str, Any]], Awaitable[FileRef]]

MEASURE_TOOL = "measure"
_SEQUENCE = TypeAdapter(Sequence)

# The stages of a job, as the poll gives them (`progress.status`): preparing, then
# the gateway's steps, recognised by the start of its progress message
STAGES = (
    ("building", "building"),
    ("simulating", "simulating"),
    ("reconstructing", "reconstructing"),
    ("submitting", "submitting"),
)


def report_key(mid: str) -> str:
    return f"mp:{mid}"


def stage_of(message: str | None) -> str | None:
    """The stage a progress message of the gateway's `measure` names, else None."""
    text = (message or "").strip().lower()
    return next((stage for start, stage in STAGES if text.startswith(start)), None)


class Runner(Protocol):
    async def start(self, spec: dict[str, Any]) -> str: ...
    async def poll(self, handle: str) -> Outcome | None: ...
    async def cancel(self, handle: str) -> None: ...


async def run(call: Call, args: dict[str, Any]) -> Outcome:
    """Call the gateway's `measure` pipeline; its failure as an outcome."""
    try:
        return {"ok": True, "result": await call(MEASURE_TOOL, args)}
    except Exception as e:  # noqa: BLE001 - a failed measurement, whatever went wrong
        return {"ok": False, "error": str(e) or type(e).__name__}


async def protocol_ref(
    protocol_file: ProtocolFile, sequence: Sequence, context: dict[str, Any], args: dict[str, Any]
) -> FileRef:
    """The protocol script of a measurement with the geometry it runs on (`args`), stored."""
    measured = {k: args[k] for k in ("fov", "matrix", "transform", "crop", "grid") if k in args}
    return await protocol_file(sequence, {**context, "measured": measured})


@dataclass
class JobTools:
    """What a job needs: the gateway (`call`, with progress), the KV it reports into,
    the geometry of its arguments and its protocol script."""

    call: ProgressCall
    kv: KV
    prepare: Prepare | None = None
    protocol_file: ProtocolFile | None = None


async def run_job(tools: JobTools, spec: dict[str, Any]) -> Outcome:
    """A measurement's job. `spec`: `id`, `args` (of `measure`, on the planned
    grid), `sequence` (the state's, JSON) and `context` (of its protocol script,
    without fov and matrix; none: no protocol). Reports into `mp:<id>` (see the
    module's docstring); returns the pipeline's outcome once the protocol is done too."""
    key = report_key(spec["id"])
    report: dict[str, Any] = {"stage": "preparing", "message": None, "warnings": []}
    lock = asyncio.Lock()

    async def put(**update: Any) -> None:
        async with lock:
            report.update(update)
            try:
                await tools.kv.put(key, report)
            except Exception:  # the poll sees the end through the runner
                log.warning("measurement %s: could not report", spec["id"], exc_info=True)

    await put()
    args = dict(spec["args"])
    raw = spec.get("sequence")
    sequence = _SEQUENCE.validate_python(raw) if raw else None
    geometry = spec.get("geometry")
    if geometry is not None and tools.prepare is not None:
        await put(warnings=await tools.prepare(geometry, args))

    context = spec.get("context")
    protocol: asyncio.Task[None] | None = None
    if context is not None and sequence is not None and tools.protocol_file is not None:
        make = tools.protocol_file

        async def stored() -> None:
            try:
                ref = await protocol_ref(make, sequence, context, args)
            except Exception as e:  # noqa: BLE001 - the measurement goes on without it
                await put(protocol={"error": str(e) or type(e).__name__})
            else:
                await put(protocol={"file": ref.model_dump(mode="json")})

        protocol = asyncio.create_task(stored())

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        stage = stage_of(message)
        if stage is not None and (stage, message) != (report.get("stage"), report.get("message")):
            await put(stage=stage, message=message)

    await put(stage="building")
    outcome = await run(lambda name, a: tools.call(name, a, on_progress), args)
    await put(outcome=outcome)
    if protocol is not None:
        await protocol
    return outcome


class TaskRunner:
    """The job as an asyncio task of this process (tests, local test server)."""

    def __init__(self, tools: JobTools) -> None:
        self.tools = tools
        self.tasks: dict[str, asyncio.Task[Outcome]] = {}

    async def start(self, spec: dict[str, Any]) -> str:
        handle = uuid.uuid4().hex
        self.tasks[handle] = asyncio.get_running_loop().create_task(self._run(spec))
        return handle

    async def _run(self, spec: dict[str, Any]) -> Outcome:
        # Not part of the log entry of the call that started it (it is written already)
        calllog.detach()
        return await run_job(self.tools, spec)

    async def poll(self, handle: str) -> Outcome | None:
        task = self.tasks.get(handle)
        if task is None:
            return {"ok": False, "error": "Lost: the server restarted while it ran."}
        if not task.done():
            return None
        if task.cancelled():
            return {"ok": False, "error": "Cancelled."}
        if task.exception() is not None:
            return {"ok": False, "error": str(task.exception()) or type(task.exception()).__name__}
        return task.result()

    async def cancel(self, handle: str) -> None:
        task = self.tasks.pop(handle, None)
        if task is not None:
            task.cancel()


class ModalRunner:
    """The job as a Modal function of its own (`measure_job` in modal_app.py, which
    calls `modal_job`): safe across containers and requests."""

    def __init__(self, function: Any, token: Callable[[], Awaitable[str]], gateway_url: str) -> None:
        self.function = function
        self.token = token
        self.gateway_url = gateway_url

    async def start(self, spec: dict[str, Any]) -> str:
        call = await self.function.spawn.aio(self.gateway_url, await self.token(), spec)
        return call.object_id

    async def poll(self, handle: str) -> Outcome | None:
        import modal
        import modal.exception

        fc = modal.FunctionCall.from_id(handle)
        try:
            return await fc.get.aio(timeout=0)
        except (TimeoutError, modal.exception.TimeoutError):
            return None
        except Exception as e:  # noqa: BLE001 - the job died (timeout, lost) or its output expired
            return {"ok": False, "error": str(e) or type(e).__name__}

    async def cancel(self, handle: str) -> None:
        import modal

        await modal.FunctionCall.from_id(handle).cancel.aio()


async def modal_job(gateway_url: str, token: str, spec: dict[str, Any], kv: KV, cache: KV) -> Outcome:
    """The body of the Modal function `measure_job`: the job with the caller's
    gateway token, the measurements' KV and the gateway cache (for `seq_describe`
    and `seq_get_code`, which the web containers have asked already)."""
    from .gateway import GatewayClient
    from .phantoms import PhantomMaps
    from .protocol import PY_MIME
    from .seq_geometry import SequenceGeometry
    from .sequences import SequenceCatalog, read_cas, read_cas_bytes

    client = GatewayClient(gateway_url)

    async def call(name: str, args: dict[str, Any], on_progress: OnProgress | None = None) -> Any:
        return await client.call_tool_with(token, name, args, progress=on_progress)

    sequences = SequenceCatalog(lambda name, args: call(name, args), store=cache, read=read_cas(gateway_url))
    geometry = SequenceGeometry(
        sequences, PhantomMaps(lambda name, args: call(name, args)), call, read_cas_bytes(gateway_url)
    )

    async def protocol_file(seq: Sequence, context: dict[str, Any]) -> FileRef:
        prot, sha = await sequences.protocol(seq, context)
        return FileRef(sha256=sha, url=f"{gateway_url}/files/{sha}", file_name=prot.file_name, mime=PY_MIME)

    try:
        return await run_job(JobTools(call, kv, geometry.prepare, protocol_file), spec)
    finally:
        await client.aclose()
