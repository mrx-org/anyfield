"""Session state: a small JSON with the user's choices only, no data.

Data (phantom maps, value ranges, loading state) comes from the tools that
produce it and is never stored here. Besides `state`, a session has only
management fields.
"""

from __future__ import annotations

import secrets
import time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .migrations import SCHEMA_VERSION

# Parts of the state: no unknown fields. Every field is in a dump, so the JSON schema
# of what tools return (mode "serialization", schema.py) lists all as required.
STRICT = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)

Vec3 = tuple[float, float, float]
Int3 = tuple[int, int, int]


class Fov(BaseModel):
    """Field of view in world coordinates (RAS, mm), independent of the phantom grid.

    The box is centred on `center_mm`. Its axes are the world axes rotated by
    `rotation_deg`: first about X, then about Y, then about Z (as in v3).
    """

    model_config = STRICT

    center_mm: Vec3 = (0.0, 0.0, 0.0)
    rotation_deg: Vec3 = (0.0, 0.0, 0.0)
    size_mm: Vec3 = (200.0, 200.0, 100.0)


class PhantomChoice(BaseModel):
    """A phantom of the BIfTI registry."""

    model_config = STRICT

    collection: str
    name: str = Field(description="Phantom file name, e.g. 'subj04-3T-1mm.json'")


class CasPhantom(BaseModel):
    """A phantom in the gateway's CAS: a bifti .zip (an upload or a get_phantom
    result). The hash is the permission: whoever has it (e.g. in a shared
    session) can see the phantom, whatever their own files are."""

    model_config = STRICT

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="Hash of the phantom's .zip in the CAS")
    name: str = Field(description="File name, for display only, e.g. 'my-phantom.zip'")


Phantom = PhantomChoice | CasPhantom

SeqType = Literal["seq", "py", "ipynb", "module"]


class SeqSource(BaseModel):
    """Where sequences come from, as the gateway's sequence tools take it (a source
    object): a GitHub folder, one GitHub file, a module of a PyPI package or one
    file in the CAS."""

    model_config = STRICT

    type: Literal["folder", "file", "module", "cas"] = Field(
        description="folder (a GitHub directory), file (one GitHub file), module (a module of a "
        "PyPI package) or cas (one uploaded file)"
    )
    path: str = Field(
        description="folder: https://github.com/<owner>/<repo>/tree/<ref>/<dir>; file: raw or blob URL; "
        "module: dotted module path; cas: the file's sha256"
    )
    dependencies: list[str] = Field(
        default_factory=list, description="PEP 508 requirements, for a file without its own PEP 723 block"
    )
    python: Literal["3.11", "3.12", "3.13"] = Field(default="3.12", description="Preferred sandbox Python")


class SourceSequence(BaseModel):
    """A sequence of a sequence source (list_sequence_sources): a file of the source,
    pinned, and the sequence function in it."""

    model_config = STRICT

    source: str = Field(description="Name of the sequence source in the sources.toml, e.g. 'anyseq'")
    pinned: SeqSource = Field(
        description="The source, pinned (list_sequences `source`: a GitHub ref replaced by its commit, "
        "a package by its version): it always means the same code"
    )
    type: SeqType = Field(description="Kind of file: py, ipynb, or module (a Python package)")
    name: str = Field(description="The file in the source (list_sequences `name`), e.g. 'gre_seq.py'")
    func: str | None = Field(default=None, description="Sequence function or protocol in the file")
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Parameter values that differ from the function's defaults (name -> JSON value, "
        "names and types from get_sequence_params); {}: all defaults",
    )


class CasSequence(BaseModel):
    """A sequence file in the gateway's CAS (.seq, .py or .ipynb, e.g. an upload).
    The hash is the permission, as for a CAS phantom."""

    model_config = STRICT

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="Hash of the file in the CAS")
    type: SeqType = Field(description="Kind of file: seq, py or ipynb")
    name: str = Field(description="File name, for display only")
    func: str | None = Field(default=None, description="Sequence function in the file; none for .seq")
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Parameter values that differ from the function's defaults (name -> JSON value, "
        "names and types from get_sequence_params); {}: all defaults",
    )


Sequence = SourceSequence | CasSequence


class Panel(BaseModel):
    """A tab of the workspace: one tool (its name without `open_`) with its display options."""

    model_config = STRICT

    id: str | None = Field(default=None, description="Unique short id; given by the server if left out")
    tool: str = Field(description="e.g. 'phantom_browser', 'fov_viewer', 'file_explorer'")
    options: dict[str, Any] = Field(
        default_factory=dict, description="Its options, e.g. {'mode': 'sequence'}"
    )


class Stack(BaseModel):
    """An area of the workspace with tabs (one tab: just the tool)."""

    model_config = STRICT

    tabs: list[Panel] = Field(min_length=1)
    active: int = Field(default=0, description="Index of the tab in front")


class Split(BaseModel):
    """Areas side by side (`row`) or one above the other (`column`)."""

    model_config = STRICT

    split: Literal["row", "column"]
    children: list[Split | Stack] = Field(min_length=2)
    sizes: list[float] | None = Field(default=None, description="Fraction per child (sum 1); default: equal")


class Layout(BaseModel):
    """The workspace: a tree of splits and stacks of tabs (`root: null`: empty)."""

    model_config = STRICT

    root: Split | Stack | None = None


class View(BaseModel):
    """How the viewers show the phantom (each viewer picks its plane itself)."""

    model_config = STRICT

    property: str = Field(default="density", description="Shown property: density, T1, T2, ...")


class DryRunSettings(BaseModel):
    """Build the sequence, nothing else (no phantom, no image)."""

    model_config = STRICT

    mode: Literal["dry_run"]


class SimulateSettings(BaseModel):
    """Simulate the sequence on the phantom (rapisim) and reconstruct the image."""

    model_config = STRICT

    mode: Literal["simulate"]


class MrzeroSettings(BaseModel):
    """Simulation with MRzero (planned: shown, not runnable yet)."""

    model_config = STRICT

    mode: Literal["mrzero"]


class SeqCheckSettings(BaseModel):
    """Check of the sequence against the scanner's limits (planned: shown, not runnable yet)."""

    model_config = STRICT

    mode: Literal["seq_check"]


class MeasureSettings(BaseModel):
    """Measure at a real scanner: the MRX gateway queues a scan job for the scanner the
    token stands for."""

    model_config = STRICT

    mode: Literal["measure"]
    scanner: str = Field(
        default="", description="A name for the scanner, only shown (the token chooses the scanner)"
    )
    token: str = Field(
        default="",
        description="The scanner's access token (scn_...) at the MRX gateway; a secret, masked in every log",
    )


ScanMode = Literal["dry_run", "simulate", "mrzero", "seq_check", "measure"]
ScannerSettings = Annotated[
    DryRunSettings | SimulateSettings | MrzeroSettings | SeqCheckSettings | MeasureSettings,
    Field(discriminator="mode"),
]


class _Named(BaseModel):
    name: str = Field(description="Its name: the entry of `scanner.configs` it came from (or is saved as)")


class DryRunConfig(DryRunSettings, _Named):
    pass


class SimulateConfig(SimulateSettings, _Named):
    pass


class MrzeroConfig(MrzeroSettings, _Named):
    pass


class SeqCheckConfig(SeqCheckSettings, _Named):
    pass


class MeasureConfig(MeasureSettings, _Named):
    pass


ScannerConfig = Annotated[
    DryRunConfig | SimulateConfig | MrzeroConfig | SeqCheckConfig | MeasureConfig,
    Field(discriminator="mode"),
]

DEFAULT_CONFIG = "Simulation"


def default_configs() -> dict[str, Any]:
    """The configurations every state starts with."""
    return {"Dry-Run": DryRunSettings(mode="dry_run"), "Simulation": SimulateSettings(mode="simulate")}


class Scanner(BaseModel):
    """How a measurement runs: the active configuration (`config`, with its name) and
    the saved ones (`configs`, name -> settings). An entry is the chosen one if
    `configs[config.name]` has the same settings as `config`; otherwise `config` is an
    unsaved change of it."""

    model_config = STRICT

    config: ScannerConfig = Field(
        default_factory=lambda: SimulateConfig(name=DEFAULT_CONFIG, mode="simulate"),
        description="The active configuration: run_measurement uses it",
    )
    configs: dict[str, ScannerSettings] = Field(
        default_factory=default_configs, description="Saved configurations by name"
    )


class FileRef(BaseModel):
    """A file in the gateway's CAS (a result of a measurement)."""

    model_config = STRICT

    sha256: str
    url: str = Field(description="Where to download it (no login needed: the hash is the permission)")
    file_name: str
    mime: str = ""


MeasurementStatus = Literal["running", "done", "cancelled", "failed"]


class Measurement(BaseModel):
    """A run of a configuration on a state. The state it measured is the node `node`
    of the history (its protocol); the results are files in the gateway's CAS."""

    model_config = STRICT

    id: str
    mode: ScanMode
    config: str = Field(description="Name of the configuration it ran with")
    status: MeasurementStatus
    started_at: float
    ended_at: float | None = None
    node: str | None = Field(
        default=None, description="Hash of the state it measured (get_state `at`); none without a session"
    )
    files: dict[str, FileRef] = Field(
        default_factory=dict,
        description="Results by role: seq, protocol (the protocol script, export_protocol), phantom, "
        "signal, kspace, reco_npy, reco_magnitude, reco_phase",
    )
    warnings: list[str] = Field(default_factory=list)
    error: str | None = Field(default=None, description="Why it failed")
    job: str | None = Field(default=None, description="The scan job at the MRX gateway (mode measure)")
    pending: list[str] = Field(
        default_factory=list,
        description="Roles of files still being made, also after its end (protocol: its protocol script)",
    )


# NIfTIs kept in `State.niftis` (the oldest go first)
MAX_RECENT_NIFTIS = 20


class RecentNifti(BaseModel):
    """A volume shown in the NIfTI viewer: a NIfTI (e.g. a reconstruction in the
    gateway's CAS) or, with `url` null, the session's phantom."""

    model_config = STRICT

    url: str | None = Field(
        pattern=r"^https?://",
        max_length=2000,
        description="Where the NIfTI is (e.g. <gateway>/files/<sha256>); null: the session's phantom "
        "(`phantom`, tissues combined)",
    )
    title: str = Field(default="", max_length=200, description="Its name in the viewer's list")


class SourcesFile(BaseModel):
    """A sources.toml in the gateway's CAS: the sequence sources a session offers."""

    model_config = STRICT

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="Hash of the sources.toml in the CAS")


class Chat(BaseModel):
    """An AI chat of the session (the web app's chat panel): a Cursor Cloud Agent and
    its transcript, a JSON file in the gateway's CAS (save_chat, get_chat)."""

    model_config = STRICT

    agent_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$", description="The Cursor Cloud Agent (bc-...)")
    sha256: str = Field(
        pattern=r"^[0-9a-f]{64}$", description="Hash of the chat's current transcript in the CAS"
    )
    title: str = Field(default="", max_length=100, description="Shown in the chat list")


class State(BaseModel):
    """What the user (or the AI) chose. `phantom` is a registry phantom
    ({collection, name}) or one in the CAS ({sha256, name}); `None` is the default
    phantom (`phantoms.DEFAULT_PHANTOM`, from the gateway like every other)."""

    model_config = STRICT

    phantom: Phantom | None = None
    tissues: list[str] | None = Field(
        default=None,
        description="The phantom's tissues that are viewed (and later simulated), names from "
        "list_phantom_tissues; null: all",
    )
    view: View = Field(default_factory=View)
    fov: Fov = Field(default_factory=Fov)
    matrix: Int3 = Field(default=(128, 128, 1), description="Resolution (x, y, z) of the planned scan")
    sources: SourcesFile | None = Field(
        default=None,
        description="The sequence sources (a sources.toml in the CAS; save_sequence_sources); "
        "null: the default ones",
    )
    sequence: Sequence | None = Field(
        default=None, description="Chosen sequence (select_sequence); null: none yet"
    )
    scanner: Scanner = Field(default_factory=Scanner)  # how measurements run (run_measurement)
    measurements: list[Measurement] = Field(
        default_factory=list, description="Measurements of this session, oldest first (run_measurement)"
    )
    chats: list[Chat] = Field(
        default_factory=list, description="AI chats of this session, oldest first (save_chat, get_chat)"
    )
    niftis: list[RecentNifti] = Field(
        default_factory=list,
        description=f"What the NIfTI viewer showed (NIfTIs, url null: the phantom), newest first "
        f"(at most {MAX_RECENT_NIFTIS}); the viewer shows the first, none: the phantom",
    )

    @field_validator("tissues")
    @classmethod
    def _tissues(cls, v: list[str] | None) -> list[str] | None:
        # Sorted, each once; none at all means all (the gateway refuses an empty list)
        return sorted(set(v)) or None if v is not None else None

    @field_validator("niftis")
    @classmethod
    def _niftis(cls, v: list[RecentNifti]) -> list[RecentNifti]:
        # Each URL once (its newest entry; the phantom too), the newest MAX_RECENT_NIFTIS
        seen: set[str | None] = set()
        out = [n for n in v if not (n.url in seen or seen.add(n.url))]
        return out[:MAX_RECENT_NIFTIS]


# Colours of the sessions of a project (markers in the history), in this order
SESSION_COLORS = ["#3b82f6", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6", "#84cc16"]


class Node(BaseModel):
    """A state in a project's tree of changes: immutable, addressed by its hash over
    everything else (history.node_hash). Stored as `n:<project>:<hash>`."""

    version: int = SCHEMA_VERSION
    hash: str
    parent: str | None = None
    state: State
    change: list[str] = Field(
        default_factory=list, description="What changed from the parent, e.g. ['fov.center_mm']"
    )
    actor: str = ""
    time: float = Field(default_factory=time.time)


class NodeInfo(BaseModel):
    """A node without its state: the project's index of its tree."""

    parent: str | None = None
    change: list[str] = Field(default_factory=list)
    actor: str = ""
    time: float = 0.0


class SessionRef(BaseModel):
    """A session as its project lists it (the session itself is `s:<key>`)."""

    name: str
    color: str
    head: str
    updated_at: float = 0.0


class Project(BaseModel):
    """What a user owns: a name, the tree of states (`nodes`, without their states)
    with its ends (`leaves`), and the sessions that point into it. Stored as `p:<id>`."""

    version: int = SCHEMA_VERSION
    id: str
    name: str
    owner: str | None = Field(default=None, description="User id (WorkOS `sub`) of the creator")
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    nodes: dict[str, NodeInfo] = Field(default_factory=dict)
    leaves: list[str] = Field(default_factory=list)
    sessions: dict[str, SessionRef] = Field(default_factory=dict, description="Its sessions by key")


class Session(BaseModel):
    """A named pointer into its project's tree (like a branch). `state` is the state of
    `head`, kept here so that reading a session is one lookup. Whoever has the key may
    use it. Stored as `s:<key>`."""

    version: int = Field(
        default=SCHEMA_VERSION, description="Schema version of the stored session (migrations.py)"
    )
    key: str
    project: str
    name: str
    color: str = SESSION_COLORS[0]
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    rev: int = 0
    head: str
    state: State = Field(default_factory=State)
    redo: dict[str, str] = Field(
        default_factory=dict, description="Per node the child this session last came back from (redo)"
    )


def merge_patch(target: Any, patch: Any) -> Any:
    """RFC 7386 JSON Merge Patch: objects merge, `null` removes, the rest replaces."""
    if not isinstance(patch, dict):
        return patch
    result = dict(target) if isinstance(target, dict) else {}
    for k, v in patch.items():
        if v is None:
            result.pop(k, None)
        else:
            result[k] = merge_patch(result.get(k), v)
    return result


def new_key() -> str:
    """Random session key (128 bit). Whoever knows it may read and change the session."""
    return secrets.token_urlsafe(16)
