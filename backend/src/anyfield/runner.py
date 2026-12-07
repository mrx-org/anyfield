"""Where a measurement's gateway call (`measure`, synchronous: minutes for a
simulation) runs while the tool call that started it has long returned.

On Modal, anyfield runs several containers and stateless HTTP: the poll of a
measurement can reach another container than the one that started it, and a
container is stopped once it has no requests for a while (`scaledown_window`),
whatever asyncio tasks it still has. A task in the web container is therefore not
safe. `ModalRunner` spawns the call as a Modal function of its own (`measure_job`
in modal_app.py): it runs in its own container until it is done, and any container
can ask for its outcome by its id (`FunctionCall`). The user's gateway token is
exchanged in the request and handed to the job (the gateway checks it when the
call starts, so its short lifetime is no problem).

`TaskRunner` runs the call as an asyncio task in this process: for tests and the
local test server (one process). A handle it does not know (another process)
reports the measurement as lost.

An outcome is `{"ok": True, "result": <the pipeline's structured result>}` or
`{"ok": False, "error": <text>}`; `poll` returns None while it runs.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from . import calllog

Call = Callable[[str, dict[str, Any]], Awaitable[Any]]
Outcome = dict[str, Any]
MEASURE_TOOL = "measure"


class Runner(Protocol):
    async def start(self, args: dict[str, Any]) -> str: ...
    async def poll(self, handle: str) -> Outcome | None: ...
    async def cancel(self, handle: str) -> None: ...


async def run(call: Call, args: dict[str, Any]) -> Outcome:
    """Call the gateway's `measure` pipeline; its failure as an outcome."""
    try:
        return {"ok": True, "result": await call(MEASURE_TOOL, args)}
    except Exception as e:  # noqa: BLE001 - a failed measurement, whatever went wrong
        return {"ok": False, "error": str(e) or type(e).__name__}


class TaskRunner:
    """The call as an asyncio task of this process (tests, local test server)."""

    def __init__(self, call: Call) -> None:
        self.call = call
        self.tasks: dict[str, asyncio.Task[Outcome]] = {}

    async def start(self, args: dict[str, Any]) -> str:
        handle = uuid.uuid4().hex
        self.tasks[handle] = asyncio.get_running_loop().create_task(self._run(args))
        return handle

    async def _run(self, args: dict[str, Any]) -> Outcome:
        # Not part of the log entry of the call that started it (it is written already)
        calllog.detach()
        return await run(self.call, args)

    async def poll(self, handle: str) -> Outcome | None:
        task = self.tasks.get(handle)
        if task is None:
            return {"ok": False, "error": "Lost: the server restarted while it ran."}
        if not task.done():
            return None
        self.tasks.pop(handle, None)
        if task.cancelled():
            return {"ok": False, "error": "Cancelled."}
        return task.result()

    async def cancel(self, handle: str) -> None:
        task = self.tasks.pop(handle, None)
        if task is not None:
            task.cancel()


class ModalRunner:
    """The call as a Modal function of its own (`measure_job` in modal_app.py, which
    calls `job`): safe across containers and requests."""

    def __init__(self, function: Any, token: Callable[[], Awaitable[str]], gateway_url: str) -> None:
        self.function = function
        self.token = token
        self.gateway_url = gateway_url

    async def start(self, args: dict[str, Any]) -> str:
        call = await self.function.spawn.aio(self.gateway_url, await self.token(), args)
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


async def job(gateway_url: str, token: str, args: dict[str, Any]) -> Outcome:
    """The body of the Modal function `measure_job`: the pipeline call with the
    caller's gateway token."""
    from .gateway import GatewayClient

    client = GatewayClient(gateway_url, token)
    return await run(lambda name, a: client.call_tool_with(token, name, a), args)
