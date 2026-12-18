"""FOV operations: pure functions on `Fov`, used by the tools."""

from __future__ import annotations

import math

import numpy as np

from .models import AbsoluteFov, Fov, FovChoice, FovTransform, RelativeFov, Vec3

# Room for the FoE of a sequence: across the analysis' roi (2 m), tilted
MAX_SIZE_MM = 4000.0
# What a FoV transform may scale the sequence's FoV by
MIN_SCALE, MAX_SCALE = 0.01, 100.0
# Scales per axis that differ by less than this count as one (uniform)
UNIFORM_TOL = 1e-6


def rotation_matrix(rotation_deg: Vec3) -> np.ndarray:
    """Rotation about x first, then y, then z: R = Rz·Ry·Rx (as in the frontend and v3)."""
    ax, ay, az = (math.radians(a) for a in rotation_deg)
    cx, sx, cy, sy, cz, sz = (
        math.cos(ax),
        math.sin(ax),
        math.cos(ay),
        math.sin(ay),
        math.cos(az),
        math.sin(az),
    )
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def normalize_angle(deg: float) -> float:
    """To (-180, 180]."""
    a = (deg + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def _vec(v: Vec3 | list[float]) -> Vec3:
    if len(v) != 3:
        raise ValueError("expected 3 values (x, y, z)")
    return (float(v[0]), float(v[1]), float(v[2]))


def set_fov(
    fov: Fov,
    center_mm: Vec3 | None = None,
    rotation_deg: Vec3 | None = None,
    size_mm: Vec3 | None = None,
) -> Fov:
    size = _vec(size_mm) if size_mm is not None else fov.size_mm
    if any(not (0 < s <= MAX_SIZE_MM) for s in size):
        raise ValueError(f"size_mm must be in (0, {MAX_SIZE_MM:g}] mm")
    rot = _vec(rotation_deg) if rotation_deg is not None else fov.rotation_deg
    return Fov(
        center_mm=_vec(center_mm) if center_mm is not None else fov.center_mm,
        rotation_deg=tuple(normalize_angle(a) for a in rot),
        size_mm=size,
    )


def move_fov(fov: Fov, delta_mm: Vec3) -> Fov:
    d = _vec(delta_mm)
    c = fov.center_mm
    return set_fov(fov, center_mm=(c[0] + d[0], c[1] + d[1], c[2] + d[2]))


def rotate_fov(fov: Fov, delta_deg: Vec3) -> Fov:
    d = _vec(delta_deg)
    r = fov.rotation_deg
    return set_fov(fov, rotation_deg=(r[0] + d[0], r[1] + d[1], r[2] + d[2]))


def describe(fov: Fov) -> str:
    def f(v: Vec3) -> str:
        return "(" + ", ".join(f"{x:g}" for x in v) + ")"

    return f"FOV center {f(fov.center_mm)} mm, rotation {f(fov.rotation_deg)}°, size {f(fov.size_mm)} mm"


def euler_deg(r: np.ndarray) -> Vec3:
    """The angles (about x, then y, then z; degrees) of a rotation matrix R = Rz·Ry·Rx."""
    ay = math.asin(max(-1.0, min(1.0, -r[2, 0])))
    if abs(math.cos(ay)) > 1e-9:
        ax = math.atan2(r[2, 1], r[2, 2])
        az = math.atan2(r[1, 0], r[0, 0])
    else:  # gimbal lock: only ax ± az is fixed
        ax = 0.0
        az = math.atan2(-r[0, 1], r[1, 1])
    return tuple(normalize_angle(round(math.degrees(a), 6)) + 0.0 for a in (ax, ay, az))  # type: ignore[return-value]


def quaternion(rotation_deg: Vec3) -> list[float]:
    """The unit quaternion [w, x, y, z] of a rotation (as Pulseq's transform takes it).
    Not rounded: the tools check that its norm is 1."""
    r = rotation_matrix(rotation_deg)
    t = r[0, 0] + r[1, 1] + r[2, 2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s]
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        q = [(r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s]
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        q = [(r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s]
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        q = [(r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s]
    if q[0] < 0:
        q = [-v for v in q]
    n = math.sqrt(sum(v * v for v in q))
    return [float(v / n) for v in q]


def check_transform(t: FovTransform) -> FovTransform:
    """The transform with its angles normalized; ValueError if its scale is out of range."""
    if not (MIN_SCALE <= t.scale <= MAX_SCALE):
        raise ValueError(f"scale must be in [{MIN_SCALE:g}, {MAX_SCALE:g}]")
    return FovTransform(
        position_mm=_vec(t.position_mm),
        rotation_deg=tuple(normalize_angle(a) for a in t.rotation_deg),  # type: ignore[arg-type]
        scale=float(t.scale),
    )


def check_choice(choice: FovChoice) -> FovChoice:
    """The user's FoV checked (sizes, scale) and normalized (angles)."""
    if isinstance(choice, RelativeFov):
        return RelativeFov(transform=check_transform(choice.transform))
    b = choice.box
    return AbsoluteFov(box=set_fov(b, b.center_mm, b.rotation_deg, b.size_mm))


def base_box(base_size_mm: Vec3) -> Fov:
    """The sequence's own FoV: at the isocentre, in its own axes."""
    return Fov(center_mm=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), size_mm=_vec(base_size_mm))


def apply(t: FovTransform, box: Fov) -> Fov:
    """T(box): a box of the untransformed sequence (a base FoV or FoE) as the transform
    moves it - an estimate: the interpreter keeps blocks flagged NOROT/NOPOS/NOSCL as
    they are."""
    r = rotation_matrix(t.rotation_deg)
    center = t.scale * (r @ np.asarray(box.center_mm, dtype=float)) + np.asarray(t.position_mm, dtype=float)
    rot = euler_deg(r @ rotation_matrix(box.rotation_deg))
    return Fov(
        center_mm=tuple(round(float(c), 6) + 0.0 for c in center),  # type: ignore[arg-type]
        rotation_deg=rot,
        size_mm=tuple(round(t.scale * s, 6) for s in box.size_mm),  # type: ignore[arg-type]
    )


def scale_of(size_mm: Vec3, base_size_mm: Vec3) -> tuple[float, bool]:
    """The uniform scale from a base FoV's size to `size_mm`: their geometric mean, and
    whether the ratios differ per axis (then the mean stands in for them)."""
    ratios = [s / b for s, b in zip(size_mm, base_size_mm, strict=True)]
    mean = math.prod(ratios) ** (1 / 3)
    return mean, max(ratios) / min(ratios) - 1 > UNIFORM_TOL


def transform_of(choice: FovChoice, base_size_mm: Vec3) -> tuple[FovTransform, bool]:
    """The transform the sequence is loaded with for the user's FoV, and whether its
    scale is the geometric mean of a non-uniform one (absolute box)."""
    if isinstance(choice, RelativeFov):
        return choice.transform, False
    b = choice.box
    scale, non_uniform = scale_of(b.size_mm, base_size_mm)
    return FovTransform(position_mm=b.center_mm, rotation_deg=b.rotation_deg, scale=scale), non_uniform


def box_of(choice: FovChoice, base_size_mm: Vec3) -> Fov:
    """The user's FoV as a box: an absolute one as it is, a relative one T(base FoV)."""
    if isinstance(choice, AbsoluteFov):
        return choice.box
    return apply(choice.transform, base_box(base_size_mm))


def with_mode(choice: FovChoice, mode: str, base_size_mm: Vec3) -> tuple[FovChoice, bool]:
    """The user's FoV in another mode, the same box where it can be: absolute starts
    as T(base FoV); relative takes the transform of the box (geometric mean of a
    non-uniform scale: then True)."""
    if mode == choice.mode:
        return choice, False
    if mode == "absolute":
        return AbsoluteFov(box=box_of(choice, base_size_mm)), False
    t, non_uniform = transform_of(choice, base_size_mm)
    return RelativeFov(transform=check_transform(t)), non_uniform


def gateway_transform(t: FovTransform) -> dict[str, object]:
    """The transform as rapisim, trajex and the FoE analysis take it (metres, quaternion)."""
    return {
        "position": [p / 1000 for p in t.position_mm],
        "rotation": quaternion(t.rotation_deg),
        "scale": t.scale,
    }


def describe_choice(choice: FovChoice) -> str:
    if isinstance(choice, AbsoluteFov):
        return f"absolute {describe(choice.box)}"
    t = choice.transform
    f = lambda v: "(" + ", ".join(f"{x:g}" for x in v) + ")"
    return (
        f"FOV relative to the sequence's: shift {f(t.position_mm)} mm, "
        f"rotation {f(t.rotation_deg)}°, scale {t.scale:g}"
    )


def move_choice(choice: FovChoice, delta_mm: Vec3) -> FovChoice:
    """The user's FoV shifted (a box's centre, a transform's position)."""
    d = _vec(delta_mm)
    if isinstance(choice, AbsoluteFov):
        return AbsoluteFov(box=move_fov(choice.box, d))
    p = choice.transform.position_mm
    t = choice.transform.model_copy(update={"position_mm": (p[0] + d[0], p[1] + d[1], p[2] + d[2])})
    return RelativeFov(transform=t)


def rotate_choice(choice: FovChoice, delta_deg: Vec3) -> FovChoice:
    """The user's FoV with angles added to its rotation."""
    d = _vec(delta_deg)
    if isinstance(choice, AbsoluteFov):
        return AbsoluteFov(box=rotate_fov(choice.box, d))
    r = choice.transform.rotation_deg
    rot = tuple(normalize_angle(a + b) for a, b in zip(r, d, strict=True))
    return RelativeFov(transform=choice.transform.model_copy(update={"rotation_deg": rot}))
