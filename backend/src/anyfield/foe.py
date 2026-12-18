"""The Field of Effect (FoE) of a sequence's RF pulses: the boxes of the gateway's
`rapisim_analyze_rf_foe` as `Fov`s. Pure: no I/O.

`total_foe` is a box (centre, three orthonormal axes, half extents; world RAS in m)
around the pulses that may excite, cropped to the roi (default: half extents of
1 m; anyfield passes the phantom's bounding box). `total_foe_set` has one such box
per group of overlapping pulses (e.g. one per slice). Along an axis no pulse limits
(the plane of a slice) a box reaches across the roi.

The box's axes come in any order and sign. Each is put onto the world axis it is
closest to, so that an unrotated sequence gives an unrotated FOV with its sizes on
the right axes; the rotation is what is left, as `Fov.rotation_deg` (Rz·Ry·Rx).
"""

from __future__ import annotations

from itertools import permutations
from typing import Any

import numpy as np

from .fov import euler_deg
from .models import Fov

# A half extent past this is not bounded by a pulse but by the roi (default 1 m)
UNBOUNDED_MM = 500.0


class FoeError(ValueError):
    pass


def _vec(d: Any) -> np.ndarray:
    try:
        return np.array([float(d["x"]), float(d["y"]), float(d["z"])])
    except (KeyError, TypeError, ValueError) as e:
        raise FoeError(f"The FoE analysis answered a vector anyfield does not know: {d!r}") from e


def box_of(obb: Any) -> Fov:
    """A box of the analysis (centre, axes, half extents; m) as a `Fov` (mm): its axes
    onto the world axes they are closest to, the rest as the rotation."""
    if not isinstance(obb, dict):
        raise FoeError(f"The FoE analysis answered a box anyfield does not know: {obb!r}")
    axes = [_vec(a) for a in obb.get("axes", [])]
    if len(axes) != 3:
        raise FoeError("The FoE analysis answered a box without three axes.")
    half_mm = _vec(obb.get("half_extents")) * 1000
    center_mm = _vec(obb.get("center")) * 1000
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
    return Fov(
        center_mm=tuple(round(float(c), 6) + 0.0 for c in center_mm),  # type: ignore[arg-type]
        rotation_deg=euler_deg(r),
        size_mm=tuple(round(max(2 * float(h), 1e-3), 6) for h in half),  # type: ignore[arg-type]
    )


def empty(obb: Any) -> bool:
    try:
        return bool(np.all(_vec(obb.get("half_extents")) <= 0))
    except (AttributeError, FoeError):
        return True


def open_axes(box: Fov) -> list[str]:
    """The axes along which no pulse limits the box (it reaches across the roi)."""
    return ["xyz"[j] for j in range(3) if box.size_mm[j] / 2 > UNBOUNDED_MM]


def foe_boxes(answer: dict[str, Any]) -> tuple[Fov | None, list[Fov], list[str]]:
    """`total_foe` and `total_foe_set` of a `rapisim_analyze_rf_foe` answer as boxes
    (none: no pulse reaches the roi), and notes about them."""
    total = answer.get("total_foe") if isinstance(answer, dict) else None
    if not isinstance(total, dict):
        raise FoeError("The FoE analysis answered without a total_foe.")
    notes: list[str] = []
    if empty(total):
        notes.append("No RF pulse of the sequence reaches the phantom: its Field of Effect is empty.")
        return None, [], notes
    box = box_of(total)
    groups = [box_of(g) for g in answer.get("total_foe_set") or [] if not empty(g)]
    axes = open_axes(box)
    if len(axes) == 3:
        notes.append("No RF pulse limits the excited volume (no slice or slab selection).")
    elif axes:
        notes.append(f"Along {', '.join(axes)} no RF pulse limits the volume.")
    return box, groups, notes


def obb(box: Fov) -> dict[str, Any]:
    """A box as the FoE analysis takes it (`roi`): centre, axes, half extents in m."""
    from .fov import rotation_matrix

    r = rotation_matrix(box.rotation_deg)

    def xyz(v: Any) -> dict[str, float]:
        return {"x": float(v[0]), "y": float(v[1]), "z": float(v[2])}

    return {
        "center": xyz([c / 1000 for c in box.center_mm]),
        "axes": [xyz(r[:, j]) for j in range(3)],
        "half_extents": xyz([s / 2000 for s in box.size_mm]),
    }
