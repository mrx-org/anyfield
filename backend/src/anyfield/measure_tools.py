"""Measurement tools: run the session's scanner configuration (or a given state's)
through the MRX gateway's `measure` pipeline and follow it. The logic is in
measurements.py, the configurations in scanner.py."""

from __future__ import annotations

from typing import Annotated, Any

import mcp_types as mt
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from pydantic import Field, ValidationError

from .args import OptionalSessionKey
from .calllog import current_meta
from .measurements import Measurements
from .models import Measurement, State, merge_patch

MeasurementId = Annotated[str, Field(description="The measurement's `id` (from run_measurement)")]


def result(m: Measurement, rev: int | None) -> ToolResult:
    """A measurement as the tools return it: `{measurement, rev}` (rev: the session's
    revision if the call wrote to it), a line of text and, once it is done, a link
    per result file in the gateway's CAS."""
    text = f"Measurement {m.id} ({m.config}, {m.mode}): {m.status}"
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
        structured_content={"measurement": m.model_dump(mode="json"), "rev": rev},
    )


def register(mcp: FastMCP, measurements: Measurements) -> None:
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
        longer 'running'). 'mrzero', 'seq_check' and 'measure' (at a scanner) cannot run yet.
        With a session the measurement goes into its state (`measurements`, with `node`:
        the measured state in the history, its protocol) when it starts and when it ends.
        Results are files in the gateway's CAS (seq, protocol, phantom, signal, reco_*),
        returned as links."""
        meta_instance = instance()
        if session_key is not None:
            if state is not None:
                raise ToolError("With a session the session's state is measured: leave out `state`.")
            s = await projects.session(session_key)
            m, rev = await measurements.start(
                s.state,
                session_key=session_key,
                node=s.head,
                instance=meta_instance,
                config=config,
                name=name,
            )
            return result(m, rev)
        try:
            st = State.model_validate(merge_patch(State().model_dump(mode="json"), state or {}))
        except ValidationError as e:
            raise ToolError(str(e)) from e
        m, _ = await measurements.start(
            st, session_key=None, node=None, instance=meta_instance, config=config, name=name
        )
        return result(m, None)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_measurement(measurement_id: MeasurementId) -> ToolResult:
        """A measurement: `status` (running, done, failed, cancelled), its times, the
        configuration, the measured state (`node`), the result files (as links once
        done) or `error`. Poll it while it runs (every few seconds); once it ended, its
        session's state gets the end too."""
        m, rev = await measurements.get(measurement_id)
        return result(m, rev)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_measurements(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """The measurements, newest first: with a session those in its current state;
        without one those this app started (none for a caller that is no anyfield app:
        keep the ids of run_measurement). Running ones are polled (see get_measurement).
        `rev`: the session's revision if this wrote an end into it."""
        if session_key is not None:
            listed, rev = await measurements.of_session(session_key)
        else:
            listed, rev = await measurements.of_instance(instance()), None
        return {"measurements": [m.model_dump(mode="json") for m in listed], "rev": rev}

    @mcp.tool
    async def cancel_measurement(measurement_id: MeasurementId) -> ToolResult:
        """Stop a running measurement: it ends as `cancelled` (in its session's state too).
        An ended one stays as it is."""
        m, rev = await measurements.cancel(measurement_id)
        return result(m, rev)
