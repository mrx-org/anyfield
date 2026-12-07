"""Measurement tools: run the session's scanner configuration (or a given state's)
through the MRX gateway's `measure` pipeline and follow it. The logic is in
measurements.py, the configurations in scanner.py."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

import mcp_types as mt
from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from pydantic import Field, ValidationError

from .args import OptionalSessionKey
from .calllog import current_meta
from .measurements import Measurements, Polled
from .models import Session, State, merge_patch

SCANNER_APP_URI = "ui://anyfield/scanner.html"
SCANNER_CONFIG_APP_URI = "ui://anyfield/scanner-config.html"

MeasurementId = Annotated[str, Field(description="The measurement's `id` (from run_measurement)")]


def result(polled: Polled) -> ToolResult:
    """A measurement as the tools return it: `{measurement, rev, progress}` (rev: the
    session's revision if the call wrote to it; progress: where its scan job is), a
    line of text and, once it is done, a link per result file in the gateway's CAS."""
    m, progress = polled.measurement, polled.progress
    text = f"Measurement {m.id} ({m.config}, {m.mode}): {m.status}"
    if progress is not None:
        text += f" (scan job {m.job}: {progress['status']}"
        text += f", {progress['message']})" if progress.get("message") else ")"
    if m.error:
        text += f". {m.error}"
    if m.files:
        text += ". Files: " + ", ".join(f"{role} {f.file_name} ({f.sha256})" for role, f in m.files.items())
    if m.status == "running":
        text += ". Poll get_measurement until it ends."
    links = [
        mt.ResourceLink(type="resource_link", uri=f.url, name=f.file_name, mimeType=f.mime or None)
        for f in m.files.values()
        if f.url
    ]
    return ToolResult(
        content=[mt.TextContent(type="text", text=text), *links],
        structured_content={
            "measurement": m.model_dump(mode="json"),
            "rev": polled.rev,
            "progress": progress,
        },
    )


def register(
    mcp: FastMCP,
    measurements: Measurements,
    *,
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    full: Callable[[Session], Awaitable[dict[str, Any]]],
    app_html: Callable[[str, str, str], None],
) -> None:
    projects = measurements.projects

    def instance() -> str | None:
        v = current_meta().get("anyfield/instance")
        return v if isinstance(v, str) and v else None

    @mcp.tool
    async def run_measurement(
        session_key: OptionalSessionKey = None,
        config: Annotated[
            str | None,
            Field(
                description="Name of a saved configuration (state `scanner.configs`) to run instead of "
                "the active one (`scanner.config`), e.g. 'Dry-Run'"
            ),
        ] = None,
        name: Annotated[str | None, Field(description="Name of the protocol (file prot_<name>.py)")] = None,
        state: Annotated[
            dict[str, Any] | None,
            Field(
                description="Without a session: what to measure, as the state (get_state's `state`; "
                "fields left out take their defaults; phantom, tissues, fov, matrix, sequence, scanner)"
            ),
        ] = None,
    ) -> ToolResult:
        """Measure: run the scanner configuration on the chosen phantom, FOV, matrix and
        sequence through the MRX gateway. Modes: 'dry_run' (build the sequence and its
        protocol; ends within this call), 'simulate' (rapisim simulation and
        reconstruction; runs in the background: poll get_measurement until it is no
        longer 'running'), 'measure' (at a real scanner, with the configuration's scanner
        token: queues a scan job, `job`; poll get_measurement, whose `progress` says where
        the job is: queued, measuring, ...). 'mrzero' and 'seq_check' cannot run yet.
        With a session the measurement goes into its state (`measurements`, with `node`:
        the measured state in the history, its protocol) when it starts and when it ends.
        Results are files in the gateway's CAS (seq, protocol, phantom, signal, reco_*),
        returned as links."""
        meta_instance = instance()
        if session_key is not None:
            if state is not None:
                raise ToolError("With a session the session's state is measured: leave out `state`.")
            s = await projects.session(session_key)
            return result(
                await measurements.start(
                    s.state,
                    session_key=session_key,
                    node=s.head,
                    instance=meta_instance,
                    config=config,
                    name=name,
                )
            )
        try:
            st = State.model_validate(merge_patch(State().model_dump(mode="json"), state or {}))
        except ValidationError as e:
            raise ToolError(str(e)) from e
        return result(
            await measurements.start(
                st, session_key=None, node=None, instance=meta_instance, config=config, name=name
            )
        )

    # Not read-only: the first poll that sees a measurement's end writes it into its
    # session's state (a new history node). Idempotent: written once, and only while
    # the measurement is still running in the session's current state.
    POLL = {"idempotentHint": True}

    @mcp.tool(annotations=POLL)
    async def get_measurement(measurement_id: MeasurementId) -> ToolResult:
        """A measurement: `status` (running, done, failed, cancelled), its times, the
        configuration, the measured state (`node`), the result files (as links once
        done) or `error`; while a scan job (mode measure) runs, `progress` (its status at
        the gateway: queued, measuring, ...). Poll it while it runs (every few seconds).
        Not read-only: the first call that sees the end writes it into the session's
        state (a new state in its history), once; calling again changes nothing."""
        return result(await measurements.get(measurement_id))

    @mcp.tool(annotations=POLL)
    async def list_measurements(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """The measurements, newest first: with a session those in its current state;
        without one those this app started (none for a caller that is no anyfield app:
        keep the ids of run_measurement). Running ones are polled (see get_measurement),
        so this is not read-only: an end it sees is written into the session's state.
        `rev`: the session's revision if this wrote an end into it; `progress`: where the
        scan jobs of running measurements are, by id."""
        if session_key is not None:
            listed, rev, progress = await measurements.of_session(session_key)
        else:
            (listed, progress), rev = await measurements.of_instance(instance()), None
        return {"measurements": [m.model_dump(mode="json") for m in listed], "rev": rev, "progress": progress}

    @mcp.tool
    async def cancel_measurement(measurement_id: MeasurementId) -> ToolResult:
        """Stop a running measurement: it ends as `cancelled` (in its session's state too;
        a scan job is cancelled at the gateway). An ended one stays as it is."""
        return result(await measurements.cancel(measurement_id))

    @mcp.tool
    async def apply_measurement_protocol(
        measurement_id: MeasurementId,
        session_key: OptionalSessionKey = None,
    ) -> dict[str, Any]:
        """Take over what a measurement measured (its protocol): phantom, tissues, FOV,
        matrix, sequence (with its parameters) and the configuration it ran with, the
        latter named '<configuration>@<sequence>' (unsaved: save it in the scanner
        configuration). With a session this is a new change of its current state (not a
        jump back in the history: use goto_state with the measurement's `node` for that);
        returns `protocol` and the `session`. Without one (a measurement started without
        a session) only `protocol`, for the caller's own state."""
        protocol, s = await measurements.apply_protocol(measurement_id, session_key)
        return {"protocol": protocol, "session": await full(s) if s else None}

    @mcp.tool(app=AppConfig(resource_uri=SCANNER_APP_URI), annotations={"readOnlyHint": True})
    async def open_scanner(
        session_key: OptionalSessionKey = None,
        state: Annotated[
            dict[str, Any] | None,
            Field(
                description="Without a session: what to measure, as for run_measurement (fields left "
                "out take their defaults). With a session leave it out"
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Show the scanner: run a measurement (run_measurement) with a preset of the
        saved configurations, follow the measurements (newest first, status, cancel),
        download their results (.seq, protocol .py, image .nii.gz) and take a
        measurement's protocol over (apply_measurement_protocol). With a session it
        measures the session's state; without one `state`. In clients without MCP Apps
        this returns the state and the web link."""
        if session_key is not None or state is None:
            if state is not None:
                raise ToolError("With a session the session's state is measured: leave out `state`.")
            return await opened(session_key)
        try:
            st = State.model_validate(merge_patch(State().model_dump(mode="json"), state))
        except ValidationError as e:
            raise ToolError(str(e)) from e
        return {"key": None, "state": st.model_dump()}

    @mcp.tool(app=AppConfig(resource_uri=SCANNER_CONFIG_APP_URI), annotations={"readOnlyHint": True})
    async def open_scanner_config(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show the scanner configurations (state field `scanner`): the active one first,
        then the saved ones (`configs`) to choose; edit the active one per mode (dry_run,
        simulate, measure with a scanner name and the scanner's token; mrzero and seq_check are planned), save
        it under a name (overwriting one of that name), rename or delete saved ones. With a
        session it edits the session's; without one the user configures locally and sends
        the result back to the chat. In clients without MCP Apps this returns the state
        and the web link."""
        return await opened(session_key)

    app_html(SCANNER_APP_URI, "Scanner", "scanner-app.html")
    app_html(SCANNER_CONFIG_APP_URI, "Scanner configuration", "scanner-config-app.html")
