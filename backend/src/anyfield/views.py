"""Shapes of tool results the frontend reads: the tools build plain dicts (their
output schema stays `object`), these models describe them for the generated
TypeScript types (schema.py). tests/test_views.py checks the tools against them."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .models import Fov, Int3, Measurement, Phantom, ScannerConfig, Sequence, State


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectRef(_View):
    id: str
    name: str | None = Field(default=None, description="Left out if the project is unknown")


class SessionView(_View):
    """A session: a named pointer (`head`) into its project's history, with the state there
    (get_state, patch_state, create_session, every open_* tool with a session, ...)."""

    key: str
    name: str
    color: str = Field(description="Its marker colour in the history")
    project: ProjectRef
    head: str = Field(description="Hash of the state it is at")
    rev: int
    updated_at: float
    state: State
    web_url: str


class SessionSummary(_View):
    """A session as its project lists it."""

    key: str
    name: str
    color: str
    updated_at: float
    web_url: str


class ProjectSummary(_View):
    """A project with its sessions, most recently changed first (list_projects, list_sessions)."""

    id: str
    name: str
    updated_at: float
    sessions: list[SessionSummary]


class HistoryState(_View):
    """A state in a project's history: what changed (keys), by whom, when."""

    hash: str
    parent: str | None
    change: list[str]
    actor: str
    time: float


class HistoryProject(_View):
    id: str
    name: str


class HistorySession(_View):
    key: str
    name: str
    color: str
    head: str


class History(_View):
    """The history of a session's project (get_history), newest first."""

    project: HistoryProject
    session: str
    head: str
    states: list[HistoryState]
    total: int
    leaves: list[str]
    sessions: list[HistorySession]


class FovChange(_View):
    """What set_fov, move_fov and rotate_fov return."""

    rev: int
    fov: Fov
    summary: str


class ComputedFov(_View):
    """What compute_fov returns: the FOV the sequence plays at (with a session also set
    in its state, `rev`), from the FoE analysis of its RF pulses."""

    rev: int | None = Field(default=None, description="With a session: its revision after the change")
    fov: Fov
    summary: str
    notes: list[str] = Field(description="Where the FOV is not from the pulses, and the analysis' warnings")
    seq: str = Field(description="sha256 of the .seq file that was analysed")
    foe: dict[str, Any] = Field(description="The analysis' total_foe and seq_fov (world RAS, m)")


class JobProgress(_View):
    """Where a running measurement is: not written into the state. A dry run or a
    simulation: its job's stage; a scan job (mode measure): as the gateway last said."""

    status: str = Field(
        description="A job: preparing, building, simulating, reconstructing. A scan job: queued, "
        "downloading, ready, scheduled, measuring, converting, uploading (or an end)"
    )
    message: str | None = None


class MeasurementResult(_View):
    """What run_measurement, get_measurement and cancel_measurement return (besides
    text and a link per result file)."""

    measurement: Measurement
    rev: int | None = Field(description="The session's revision if the call wrote to it, else null")
    progress: JobProgress | None = Field(
        default=None, description="Where it is while it runs (its job's stage, or its scan job), else null"
    )


class MeasurementList(_View):
    """What list_measurements returns: newest first."""

    measurements: list[Measurement]
    rev: int | None = Field(description="The session's revision if the call wrote an end into it, else null")
    progress: dict[str, JobProgress] = Field(
        default_factory=dict,
        description="Where running measurements are (stage or scan job), by measurement id",
    )


class MeasuredProtocol(_View):
    """What a measurement measured (its protocol), as apply_measurement_protocol puts it
    onto the state: the choices and the configuration it ran with, named
    `<configuration>@<sequence>`."""

    phantom: Phantom | None
    tissues: list[str] | None
    fov: Fov
    matrix: Int3
    sequence: Sequence | None
    config: ScannerConfig


class AppliedProtocol(_View):
    """What apply_measurement_protocol returns: the protocol and, with a session, the
    session after the change (else null: the caller applies it to its own state)."""

    protocol: MeasuredProtocol
    session: SessionView | None


class ChatEntry(_View):
    """An AI chat of the user in a session (the web app's chat panel): a Cursor Cloud Agent."""

    agent_id: str = Field(description="The Cursor Cloud Agent (bc-...)")
    title: str
    url: str | None = Field(description="The agent at Cursor (opens it there); null if not known")
    updated: float = Field(description="When it was last saved (Unix time, s)")


class ChatList(_View):
    """The user's chats in a session, oldest first (list_chats, save_chat, delete_chat)."""

    chats: list[ChatEntry]


class ChatTranscript(ChatEntry):
    """A chat with its transcript as the chat panel shows it (get_chat)."""

    items: list[dict] = Field(description="{kind: user|assistant|tool|error, ...}")
