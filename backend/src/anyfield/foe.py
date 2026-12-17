"""The FOV a sequence plays at: from the gateway's `rapisim_analyze_rf_foe` (the Field
of Effect of its RF pulses) as a `Fov`. Pure: no I/O.

The analysis runs on the untransformed sequence (no `transform`): its answer is where
the sequence's pulses act at the scanner's isocentre in its own axes. Its `total_foe`
is a box (centre, three orthonormal axes, half extents; world RAS in m) around the
pulses that may excite, cropped to the roi (default: half extents of 1 m). An axis
no pulse limits (the plane of a slice) reaches across the roi there: its size is
taken from the FOV the sequence declares (`seq_fov`), else the current one stays.

The box's axes come in any order and sign. Each is put onto the world axis it is
closest to, so that an unrotated sequence gives an unrotated FOV with its sizes on
the right axes; the rotation is what is left, as `Fov.rotation_deg` (Rz·Ry·Rx).
"""

from __future__ import annotations

import math
from itertools import permutations
from typing import Any

import numpy as np

from .fov import MAX_SIZE_MM, normalize_angle
from .models import Fov

# A half extent past this is not bounded by a pulse but by the roi (or 1000 m)
UNBOUNDED_MM = MAX_SIZE_MM / 2


class FoeError(ValueError):
    pass


def _vec(d: Any) -> np.ndarray:
    try:
        return np.array([float(d["x"]), float(d["y"]), float(d["z"])])
    except (KeyError, TypeError, ValueError) as e:
        raise FoeError(f"The FoE analysis answered a vector anyfield does not know: {d!r}") from e


def euler_deg(r: np.ndarray) -> tuple[float, float, float]:
    """The angles (about x, then y, then z; degrees) of a rotation matrix R = Rz·Ry·Rx
    (fov.rotation_matrix)."""
    ay = math.asin(max(-1.0, min(1.0, -r[2, 0])))
    if abs(math.cos(ay)) > 1e-9:
        ax = math.atan2(r[2, 1], r[2, 2])
        az = math.atan2(r[1, 0], r[0, 0])
    else:  # gimbal lock: only ax ± az is fixed
        ax = 0.0
        az = math.atan2(-r[0, 1], r[1, 1])
    return tuple(normalize_angle(round(math.degrees(a), 6)) + 0.0 for a in (ax, ay, az))  # type: ignore[return-value]


def fov_of_foe(answer: dict[str, Any], current: Fov) -> tuple[Fov, list[str]]:
    """The FOV of a `rapisim_analyze_rf_foe` answer and notes about it. `current`
    gives the size of an axis that neither a pulse nor the sequence's FOV bounds."""
    box = answer.get("total_foe") if isinstance(answer, dict) else None
    if not isinstance(box, dict):
        raise FoeError("The FoE analysis answered without a total_foe.")
    axes = [_vec(a) for a in box.get("axes", [])]
    if len(axes) != 3:
        raise FoeError("The FoE analysis answered a total_foe without three axes.")
    half_mm = _vec(box.get("half_extents")) * 1000
    center_mm = _vec(box.get("center")) * 1000
    if np.all(half_mm <= 0):
        raise FoeError("No RF pulse of the sequence reaches the phantom: its Field of Effect is empty.")
    seq_fov = answer.get("seq_fov")
    seq_mm = _vec(seq_fov) * 1000 if isinstance(seq_fov, dict) else None

    # The box's axes onto the world axes they are closest to (column j of R: world axis j)
    a = np.array(axes)  # rows: box axes
    best = max(permutations(range(3)), key=lambda p: sum(abs(a[i] @ np.eye(3)[p[i]]) for i in range(3)))
    r = np.zeros((3, 3))
    half = np.zeros(3)
    for i, j in enumerate(best):
        sign = 1.0 if a[i][j] >= 0 else -1.0
        r[:, j] = sign * a[i]
        half[j] = half_mm[i]
    if np.linalg.det(r) < 0:
        # Left-handed: turn the least aligned axis round (its size is the same)
        j = int(np.argmin(np.abs(np.diag(r))))
        r[:, j] = -r[:, j]

    notes: list[str] = []
    size = list(current.size_mm)
    open_axes = []
    for j in range(3):
        if half[j] <= UNBOUNDED_MM:
            size[j] = max(2 * half[j], 1e-3)
            continue
        open_axes.append("xyz"[j])
        declared = float(np.abs(r[:, j]) @ seq_mm) if seq_mm is not None else math.inf
        if 0 < declared <= MAX_SIZE_MM:
            size[j] = declared
    if len(open_axes) == 3:
        notes.append(
            "No RF pulse limits the excited volume (no slice or slab selection): only the "
            "size the sequence declares is used, centred at the isocentre."
        )
    elif open_axes:
        notes.append(
            f"Along {', '.join(open_axes)} no RF pulse limits the volume: the size there is the "
            "FOV the sequence declares (or the current one)."
        )
    fov = Fov(
        center_mm=tuple(round(float(c), 6) + 0.0 for c in center_mm),  # type: ignore[arg-type]
        rotation_deg=euler_deg(r),
        size_mm=tuple(round(min(float(s), MAX_SIZE_MM), 6) for s in size),  # type: ignore[arg-type]
    )
    return fov, notes
