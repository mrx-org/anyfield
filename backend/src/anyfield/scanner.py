"""Scanner configurations (state field `scanner`): which one is chosen, whether it can
run, what the gateway's `measure` pipeline gets for a state, and masking secrets
(the scanner token) wherever a state or arguments are logged. Pure: no I/O."""

from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter

from .models import PhantomChoice, Scanner, ScannerSettings, State
from .phantoms import DEFAULT_PHANTOM
from .sequences import seq_args

# Modes the gateway's `measure` pipeline runs
RUNNABLE = {"dry_run", "simulate", "measure"}
# Keys whose values are secrets: masked in logs and feedback
SECRET_KEYS = frozenset({"token"})
# Arguments of gateway tools that are secrets: `measure` gets the scanner token as `scanner`
GATEWAY_SECRETS = {"measure": frozenset({"scanner"})}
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
    raise ToolError(f"Mode {mode!r} is planned but cannot run yet. Use 'dry_run', 'simulate' or 'measure'.")


def measure_args(state: State, mode: str, token: str | None = None) -> dict[str, Any]:
    """The arguments of the gateway's `measure` pipeline for a state: the sequence as
    seq_build takes it. Mode measure needs the scanner `token` (the gateway's argument
    `scanner`)."""
    seq = state.sequence
    if seq is None:
        raise ToolError("No sequence chosen: choose one first (select_sequence).")
    if seq.func is None:
        raise ToolError(
            f"{seq.name!r} is a .seq file: the gateway measures only a sequence it builds. "
            "Choose a .py/.ipynb file or a sequence of a source."
        )
    sequence: dict[str, Any] = {**seq_args(seq), "func": seq.func}
    if seq.params:
        sequence["params"] = seq.params
    args: dict[str, Any] = {
        "mode": mode,
        "sequence": sequence,
        "fov": state.fov.model_dump(mode="json"),
        "matrix": list(state.matrix),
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
    if mode == "measure":
        if not token:
            raise ToolError(
                "The scanner configuration has no token: set the scanner's token in it (open_scanner_config)."
            )
        args["scanner"] = token
    return args


# Interim, until the FOV planner and the sequence share one geometry: the names
# sequences give their FOV (in m) and matrix. anyseq has `fov` (x, y, slice) with
# n_read/n_phase, and `fov_xy` + `slice_thickness` with Nread/Nphase.
FOV_KEYS = ("fov", "fov_xy")
THICKNESS_KEYS = ("slice_thickness",)
MATRIX_KEYS = (
    ("n_read", "Nread", "n_x", "Nx"),
    ("n_phase", "Nphase", "n_y", "Ny"),
    ("n_partitions", "n_z", "Nz"),
)


def _mm(value: Any) -> float | None:
    """A length in m as mm; None unless it is a plausible one (0 < m < 2)."""
    if isinstance(value, int | float) and not isinstance(value, bool) and 0 < value < 2:
        return float(value) * 1000
    return None


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def _first(values: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((values[k] for k in keys if values.get(k) is not None), None)


def sequence_grid(
    values: dict[str, Any], fov: dict[str, Any], matrix: list[int]
) -> tuple[dict[str, Any], list[int]]:
    """The FOV (as `measure` takes it) and matrix of the sequence whose parameter
    values (defaults and choices) are `values`: its sizes and voxel counts where it
    names them (FOV_KEYS, THICKNESS_KEYS, MATRIX_KEYS), else those of `fov` and
    `matrix`; centre and rotation stay. A 2D sequence (a slice thickness, no voxel
    count along z) has one voxel along z, as thick as its slice."""
    size = [float(s) for s in fov["size_mm"]]
    out_matrix = list(matrix)
    raw = _first(values, FOV_KEYS)
    sizes = raw if isinstance(raw, list | tuple) else [raw, raw] if raw is not None else []
    for axis, v in enumerate(sizes[:3]):
        if (mm := _mm(v)) is not None:
            size[axis] = mm
    thickness = _mm(_first(values, THICKNESS_KEYS))
    if thickness is not None:
        size[2] = thickness
    for axis, keys in enumerate(MATRIX_KEYS):
        if (n := _count(_first(values, keys))) is not None:
            out_matrix[axis] = n
    two_d = thickness is not None or (len(sizes) == 3 and _mm(sizes[2]) is not None)
    if two_d and _count(_first(values, MATRIX_KEYS[2])) is None:
        out_matrix[2] = 1
    return {**fov, "size_mm": size}, out_matrix


def protocol_context(state: State, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """What of a state goes into a protocol script's `_anyfield_json` block: the
    choices that make the measurement (phantom, tissues, FOV, matrix, sequence) and
    the scanner configuration (`config`, default: the active one), secrets masked.
    Not the workspace or earlier measurements."""
    d = state.model_dump(mode="json", include={"phantom", "tissues", "fov", "matrix", "sequence"})
    d["scanner"] = {
        "config": mask(config if config is not None else state.scanner.config.model_dump(mode="json"))
    }
    return d


def gateway_secrets(tool: str, args: dict[str, Any]) -> list[str]:
    """The secrets among the arguments of a gateway call (non-empty strings)."""
    keys = GATEWAY_SECRETS.get(tool, frozenset())
    return [v for k, v in args.items() if k in keys and isinstance(v, str) and v]


def mask_gateway(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """The arguments of a gateway call with its secrets (GATEWAY_SECRETS, SECRET_KEYS) masked."""
    keys = GATEWAY_SECRETS.get(tool, frozenset())
    return mask({k: MASK if k in keys and isinstance(v, str) and v else v for k, v in args.items()})


def mask_text(text: str, secrets: list[str]) -> str:
    """`text` with every one of `secrets` replaced by MASK (an error that repeats one)."""
    for secret in secrets:
        text = text.replace(secret, MASK)
    return text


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
