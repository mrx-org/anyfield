"""INTERIM: the FoV a sequence encodes, estimated from its trajectory.

There is no gateway tool for this yet. Until there is, anyfield asks trajex for the
k-space of the sequence (loaded with the FoV transform) and estimates the FoV
itself. Once a tool does it (planned in Rust, in the gateway), this module goes:
`SequenceGeometry.encoded` (seq_geometry.py) calls that tool instead, and nothing
else imports this file.

The estimate, per logical axis of the sequence (the k-space rotated back with the
transform's rotation):

- Cartesian (the k values lie on a lattice): FoV = 1 / Δk, matrix = extent / Δk + 1.
- Otherwise (radial, spiral): Δk is the step between consecutive samples of a
  readout, the largest FoV without folding: FoV = 1 / Δk along every encoded axis.
- An axis with no encoding (the slice of a 2D sequence) takes the extent of `slab`
  (the computed FoE) along it, else is left at 1 voxel of the base FoV's size.

The centre is the transform's position: k-space alone does not tell it.
"""

from __future__ import annotations

import io
from collections.abc import Awaitable, Callable
from typing import Any

import numpy as np

from . import fov as fov_ops
from .models import Fov, FovTransform

TRAJEX = "trajex_extract_trajectory"
# trajex has no defaults for these; the tissue only shapes its signal estimate
TRAJEX_ARGS = {"t1": 1.0, "t2": 0.1, "min_mag": 1e-3}
# A trajectory larger than this is not loaded
MAX_NPY_BYTES = 256 * 1024 * 1024
# A slab wider than this along an axis is unbounded there (the FoE analysis' roi)
UNBOUNDED_MM = 500.0


class EncodedFovError(ValueError):
    pass


def _lattice(v: np.ndarray) -> float | None:
    """The lattice step of the values `v` (1/m), or None if they lie on none."""
    extent = float(v.max() - v.min())
    if extent <= 0:
        return None
    q = np.unique(np.round(v / (extent * 1e-5)))
    if len(q) < 2 or len(q) > max(2, len(v) // 2):
        return None
    d = np.diff(q) * extent * 1e-5
    d = d[d > extent * 1e-4]
    if len(d) == 0:
        return None
    step = float(np.min(d))
    r = d / step
    if np.mean(np.abs(r - np.round(r)) < 0.05) < 0.95:
        return None
    if extent / step + 1 > 4 * len(q):
        return None
    return step


def _readout_step(k: np.ndarray, t: np.ndarray) -> float | None:
    """The median k step between consecutive samples of a readout (same dwell)."""
    if len(k) < 3:
        return None
    dt = np.diff(t)
    dk = np.linalg.norm(np.diff(k, axis=0), axis=1)
    pos = dt[dt > 0]
    if len(pos) == 0:
        return None
    dwell = float(np.median(pos))
    same = (dt > 0) & (dt < 1.5 * dwell) & (dk > 0)
    if not np.any(same):
        return None
    return float(np.median(dk[same]))


def estimate_from_kspace(
    kspace: np.ndarray, transform: FovTransform, slab: Fov | None = None
) -> dict[str, Any]:
    """The FoV box (world mm), matrix and voxel size a k-space (N, 4: kx, ky, kz in
    1/m, t in s; from the transformed sequence) encodes, and warnings."""
    k = np.asarray(kspace, dtype=float)
    valid = np.any(k[:, :3] != 0, axis=1) | (k[:, 3] != 0)
    k = k[valid]
    if len(k) == 0:
        raise EncodedFovError("The trajectory has no samples.")
    r = fov_ops.rotation_matrix(transform.rotation_deg)
    logical = k[:, :3] @ r  # row i: R^T k_i
    warnings: list[str] = []
    size = [0.0, 0.0, 0.0]
    matrix = [1, 1, 1]
    cartesian = True
    step_r: float | None = None
    for j in range(3):
        v = logical[:, j]
        extent = float(v.max() - v.min())
        if extent < 1e-6:
            continue  # not encoded
        step = _lattice(v)
        if step is None:
            cartesian = False
            if step_r is None:
                step_r = _readout_step(logical, k[:, 3])
            if step_r is None:
                raise EncodedFovError("The trajectory has neither a lattice nor readouts to tell a FOV.")
            step = step_r
        size[j] = 1000.0 / step
        matrix[j] = max(1, round(extent / step) + 1)
    for j in range(3):
        if size[j] > 0:
            continue
        width = _slab_width(slab, r[:, j]) if slab is not None else None
        if width is not None and width < UNBOUNDED_MM:
            size[j] = width
        else:
            size[j] = 1.0
            warnings.append(f"Axis {'xyz'[j]} is not encoded and no slab bounds it: its size is unknown.")
    if not cartesian:
        warnings.append(
            "Non-Cartesian trajectory: the FOV is the largest one without folding along a readout."
        )
    box = Fov(
        center_mm=tuple(round(p, 6) for p in transform.position_mm),  # type: ignore[arg-type]
        rotation_deg=tuple(transform.rotation_deg),  # type: ignore[arg-type]
        size_mm=tuple(round(s, 6) for s in size),  # type: ignore[arg-type]
    )
    voxel = [size[j] / matrix[j] for j in range(3)]
    return {
        "fov": box.model_dump(),
        "matrix": matrix,
        "voxel_mm": [round(v, 6) for v in voxel],
        "cartesian": cartesian,
        "warnings": warnings,
    }


def _slab_width(slab: Fov, axis: np.ndarray) -> float:
    """The extent of a box along a direction (mm)."""
    rs = fov_ops.rotation_matrix(slab.rotation_deg)
    return float(sum(abs(rs[:, i] @ axis) * slab.size_mm[i] for i in range(3)))


async def estimate(
    call: Callable[[str, dict[str, Any]], Awaitable[Any]],
    read: Callable[[str, int], Awaitable[bytes]],
    sha256: str,
    transform: FovTransform,
    slab: Fov | None = None,
) -> dict[str, Any]:
    """trajex on the sequence (loaded with `transform`), then `estimate_from_kspace`."""
    answer = await call(
        TRAJEX, {"sequence": sha256, **TRAJEX_ARGS, "transform": fov_ops.gateway_transform(transform)}
    )
    kspace = answer.get("kspace") if isinstance(answer, dict) else None
    if not isinstance(kspace, dict) or not isinstance(kspace.get("sha256"), str):
        raise EncodedFovError(f"{TRAJEX} answered without a k-space file.")
    data = await read(kspace["sha256"], MAX_NPY_BYTES)
    if len(data) >= MAX_NPY_BYTES:
        raise EncodedFovError("The trajectory is too large to estimate its FOV here.")
    arr = np.load(io.BytesIO(data), allow_pickle=False)
    if arr.ndim != 2 or arr.shape[1] < 4:
        raise EncodedFovError(f"{TRAJEX} answered a k-space of shape {arr.shape}, not (N, 4).")
    out = estimate_from_kspace(arr, transform, slab)
    out["warnings"] = [str(w) for w in answer.get("warnings") or []] + out["warnings"]
    return out
