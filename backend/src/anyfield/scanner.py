"""Scanner configurations (state field `scanner`): which one is chosen, whether it can
run, what the gateway's `measure` pipeline gets for a state, and masking secrets
(the scanner token) wherever a state or arguments are logged. Pure: no I/O."""

from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter

from .models import CasSequence, PhantomChoice, Scanner, ScannerSettings, State
from .phantoms import DEFAULT_PHANTOM

# Modes the gateway's `measure` pipeline runs
RUNNABLE = {"dry_run", "simulate"}
# Keys whose values are secrets: masked in logs and feedback
SECRET_KEYS = frozenset({"token"})
MASK = "***"
_SETTINGS = TypeAdapter(ScannerSettings)


def settings_of(scanner: Scanner) -> ScannerSettings:
    """The active configuration without its name."""
    return _SETTINGS.validate_python(scanner.config.model_dump(exclude={"name"}))


def selected(scanner: Scanner) -> str | None:
    """The name of the saved configuration that is chosen: `configs[config.name]` has
    the active configuration's settings. None if it is an unsaved change."""
    saved = scanner.configs.get(scanner.config.name)
    return scanner.config.name if saved is not None and saved == settings_of(scanner) else None


def check_runnable(mode: str) -> None:
    """ToolError unless a measurement of this mode can run."""
    if mode in RUNNABLE:
        return
    if mode == "measure":
        raise ToolError("Measuring at a scanner is not yet supported.")
    raise ToolError(f"Mode {mode!r} is planned but cannot run yet. Use 'dry_run' or 'simulate'.")


def measure_args(state: State, mode: str, name: str | None = None) -> dict[str, Any]:
    """The arguments of the gateway's `measure` pipeline for a state."""
    seq = state.sequence
    if seq is None:
        raise ToolError("No sequence chosen: choose one first (select_sequence).")
    sequence: dict[str, Any] = (
        {"sha256": seq.sha256} if isinstance(seq, CasSequence) else {"source": seq.source, "url": seq.url}
    )
    if seq.func is not None:
        sequence["func"] = seq.func
    if seq.params:
        sequence["params"] = seq.params
    args: dict[str, Any] = {
        "mode": mode,
        "sequence": sequence,
        "fov": state.fov.model_dump(mode="json"),
        "matrix": list(state.matrix),
        "anyfield": mask(protocol_state(state)),
    }
    if mode == "simulate":
        phantom = state.phantom or DEFAULT_PHANTOM
        args["phantom"] = (
            {"collection": phantom.collection, "file_name": phantom.name}
            if isinstance(phantom, PhantomChoice)
            else {"sha256": phantom.sha256}
        )
        if state.tissues:
            args["tissues"] = list(state.tissues)
    if name:
        args["name"] = name
    return args


def protocol_state(state: State) -> dict[str, Any]:
    """What of a state goes into the protocol (the gateway's `anyfield` argument): the
    choices that make the measurement, not the workspace or earlier measurements."""
    d = state.model_dump(mode="json", include={"phantom", "tissues", "fov", "matrix", "sequence"})
    d["scanner"] = {"config": state.scanner.config.model_dump(mode="json")}
    return d


def mask(value: Any) -> Any:
    """`value` with every secret (a non-empty string under a key of SECRET_KEYS, at
    any depth) replaced by MASK."""
    if isinstance(value, dict):
        return {
            k: MASK if k in SECRET_KEYS and isinstance(v, str) and v else mask(v) for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [mask(v) for v in value]
    return value
