"""Where a sequence measures and acts: its own FoV (base FoV), its resolution, the
Field of Effect of its RF pulses with and without the user's FoV transform, and
what a measurement's `measure` call gets from that (FoV, transform, FoC, grid).

Terms (see the design note fov_foe_foc):

- base FoV: the sequence's FoV without a transform, at the isocentre in its own
  axes; from its `[DEFINITIONS]` (FOV), else estimated from its trajectory
  (encoded_fov.py), else a default (with a warning).
- user FoV: `State.fov`, relative (a transform of the base FoV) or absolute (a box).
- FoE: rapisim_analyze_rf_foe; `roi` is the phantom's bounding box.
- FoC and grid: the simulation's crop and grid (`SimulateSettings`).

The gateway does the computing (seq_build, rapisim_analyze_rf_foe, trajex); this
module only reads its answers, with one exception that is meant to go:
encoded_fov.py estimates the FoV from the trajectory until a tool does.
"""

from __future__ import annotations

import logging
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any, Literal

import numpy as np
from pydantic import TypeAdapter

from . import encoded_fov
from . import fov as fov_ops
from .foe import FoeError, foe_boxes, obb
from .models import (
    CasSequence,
    FocFoe,
    FocFov,
    FocUser,
    Fov,
    FovChoice,
    FovTransform,
    GridSequence,
    GridUser,
    Phantom,
    Sequence,
    SimulateSettings,
    Vec3,
)
from .phantoms import DEFAULT_PHANTOM, PhantomMaps
from .sequences import FOE_TOOL, SequenceCatalog, SequenceError

log = logging.getLogger(__name__)

# The base FoV of a sequence that names none and whose trajectory tells none
DEFAULT_BASE_MM: Vec3 = (200.0, 200.0, 100.0)
# Answers kept in memory (per process): builds, analyses, trajectories
CACHE_SIZE = 64
# How much of a .seq file is read for its [DEFINITIONS] (they come first)
HEAD_BYTES = 64 * 1024

BaseSource = Literal["definitions", "trajectory", "default"]
ResolutionSource = Literal["definitions", "params", "trajectory"]

# Names sequences give their resolution and FoV, compared without case and "_"
# (anyseq, pypulseq examples, mrseq; see the design note)
DEF_FOV = ("fov",)
DEF_MATRIX = ("reconmatrix", "matrix")
DEF_THICKNESS = ("slicethickness",)
PARAM_READ = ("nread", "nreadout", "nx")
PARAM_PHASE = ("nphase", "nphaseencoding", "ny")
PARAM_SLICE = ("nslices", "npartitions", "nz")
PARAM_FOV = ("fov",)
PARAM_FOV_XY = ("fovxy",)
PARAM_FOV_AXES = (("fovx",), ("fovy",), ("fovz",))
PARAM_THICKNESS = ("slicethickness",)

_FOV_CHOICE = TypeAdapter(FovChoice)
_SEQUENCE = TypeAdapter(Sequence)
_SETTINGS = TypeAdapter(SimulateSettings)


def _norm(name: str) -> str:
    return re.sub(r"[_\s-]", "", name).lower()


def _lookup(values: dict[str, Any], names: tuple[str, ...]) -> Any:
    """The first of `names` in `values` (keys compared without case and '_')."""
    normed = {_norm(k): v for k, v in values.items()}
    return next((normed[n] for n in names if normed.get(n) is not None), None)


def _numbers(value: Any) -> list[float] | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return [float(value)]
    if (
        isinstance(value, list | tuple)
        and value
        and all(isinstance(v, int | float) and not isinstance(v, bool) for v in value)
    ):
        return [float(v) for v in value]
    return None


def _length_mm(value: Any) -> float | None:
    """A length in m as mm; None unless it is a plausible one (0 < m < 2)."""
    nums = _numbers(value)
    if nums is None or len(nums) != 1 or not 0 < nums[0] < 2:
        return None
    return nums[0] * 1000


def _count(value: Any) -> int | None:
    nums = _numbers(value)
    if nums is None or len(nums) != 1 or nums[0] < 1 or nums[0] != int(nums[0]):
        return None
    return int(nums[0])


def parse_definitions(text: str) -> dict[str, Any]:
    """The [DEFINITIONS] of a .seq file's text: name -> number, list of numbers or text."""
    out: dict[str, Any] = {}
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            if inside:
                break
            inside = line.upper() == "[DEFINITIONS]"
            continue
        if not inside or not line or line.startswith("#"):
            continue
        key, _, rest = line.partition(" ")
        parts = rest.split()
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            out[key] = rest.strip()
            continue
        out[key] = nums[0] if len(nums) == 1 else nums
    return out


def definitions_fov(defs: dict[str, Any]) -> Vec3 | None:
    """The FoV (mm) a sequence's definitions give: three lengths, or two in-plane
    ones and the slice thickness."""
    nums = _numbers(_lookup(defs, DEF_FOV))
    if nums is None or not all(0 < n < 2 for n in nums):
        return None
    if len(nums) == 3:
        return (nums[0] * 1000, nums[1] * 1000, nums[2] * 1000)
    thickness = _length_mm(_lookup(defs, DEF_THICKNESS))
    if len(nums) == 2 and thickness is not None:
        return (nums[0] * 1000, nums[1] * 1000, thickness)
    return None


def _voxel(fov_mm: Vec3, matrix: tuple[int, int, int], thickness_mm: float | None) -> Vec3:
    """Voxel size from a FoV and a matrix; along z a 2D (multi-slice) sequence's slice
    thickness (gaps between slices would make FoV_z / n_z wrong)."""
    vox = [fov_mm[i] / matrix[i] for i in range(3)]
    if thickness_mm is not None:
        vox[2] = thickness_mm
    return (vox[0], vox[1], vox[2])


def definitions_resolution(defs: dict[str, Any], fov_mm: Vec3 | None) -> dict[str, Any] | None:
    nums = _numbers(_lookup(defs, DEF_MATRIX))
    if nums is None or fov_mm is None or len(nums) not in (2, 3) or any(n < 1 for n in nums):
        return None
    matrix = (int(nums[0]), int(nums[1]), int(nums[2]) if len(nums) == 3 else 1)
    thickness = _length_mm(_lookup(defs, DEF_THICKNESS))
    if thickness is None and matrix[2] == 1:
        thickness = fov_mm[2]
    return {"matrix": matrix, "voxel_mm": _voxel(fov_mm, matrix, thickness), "source": "definitions"}


def params_fov(values: dict[str, Any]) -> Vec3 | None:
    """The FoV (mm) a sequence's parameter values name (fov, fov_xy, fov_x/y/z, slice_thickness)."""
    size: list[float | None] = [None, None, None]
    raw = _numbers(_lookup(values, PARAM_FOV)) or _numbers(_lookup(values, PARAM_FOV_XY))
    if raw is not None:
        if len(raw) == 1:
            raw = [raw[0], raw[0]]
        for i, v in enumerate(raw[:3]):
            if 0 < v < 2:
                size[i] = v * 1000
    for i, names in enumerate(PARAM_FOV_AXES):
        mm = _length_mm(_lookup(values, names))
        if mm is not None:
            size[i] = mm
    thickness = _length_mm(_lookup(values, PARAM_THICKNESS))
    if size[2] is None and thickness is not None:
        size[2] = thickness
    if any(s is None for s in size):
        return None
    return (size[0], size[1], size[2])  # type: ignore[return-value]


def params_resolution(values: dict[str, Any], fov_mm: Vec3 | None) -> dict[str, Any] | None:
    """Resolution from parameter values: read, phase (radial/spiral: as read) and
    slices/partitions (none: one, a 2D sequence)."""
    fov_mm = fov_mm or params_fov(values)
    n_read = _count(_lookup(values, PARAM_READ))
    if n_read is None or fov_mm is None:
        return None
    n_phase = _count(_lookup(values, PARAM_PHASE)) or n_read
    thickness = _length_mm(_lookup(values, PARAM_THICKNESS))
    n_slice = _count(_lookup(values, PARAM_SLICE))
    matrix = (n_read, n_phase, n_slice or 1)
    if thickness is None and matrix[2] == 1:
        thickness = fov_mm[2]
    return {"matrix": matrix, "voxel_mm": _voxel(fov_mm, matrix, thickness), "source": "params"}


class _Lru(OrderedDict[Any, Any]):
    def put(self, key: Any, value: Any) -> Any:
        self[key] = value
        self.move_to_end(key)
        while len(self) > CACHE_SIZE:
            self.popitem(last=False)
        return value


ReadBytes = Callable[[str, int], Awaitable[bytes]]
Call = Callable[[str, dict[str, Any]], Awaitable[Any]]


def _key(*parts: Any) -> str:
    return repr(parts)


class SequenceGeometry:
    """`catalog` builds sequences and knows their parameters, `maps` the phantom's
    grid, `call` calls a gateway tool and `read(sha256, max_bytes)` reads a file of
    the CAS (at most that many bytes)."""

    def __init__(
        self, catalog: SequenceCatalog, maps: PhantomMaps | None, call: Call | None, read: ReadBytes | None
    ) -> None:
        self.catalog = catalog
        self.maps = maps
        self.call = call
        self.read = read
        self._builds = _Lru()
        self._foes = _Lru()
        self._encoded = _Lru()

    # --- the sequence as built ----------------------------------------------------

    async def build(self, seq: Sequence) -> tuple[str, dict[str, Any]]:
        """The .seq hash and its [DEFINITIONS] (seq_build answers them; a .seq file
        in the CAS is read)."""
        key = _key(seq.model_dump(mode="json"))
        if key in self._builds:
            return self._builds[key]
        if isinstance(seq, CasSequence) and seq.type == "seq":
            sha, defs = seq.sha256, await self._head_definitions(seq.sha256)
        else:
            sha, answer = await self.catalog.build_answer(seq)
            defs = answer.get("definitions") if isinstance(answer.get("definitions"), dict) else {}
        return self._builds.put(key, (sha, defs))

    async def _head_definitions(self, sha256: str) -> dict[str, Any]:
        if self.read is None:
            return {}
        try:
            head = await self.read(sha256, HEAD_BYTES)
        except Exception:
            log.warning("could not read the head of %s", sha256, exc_info=True)
            return {}
        return parse_definitions(head.decode("utf-8", errors="replace"))

    async def param_values(self, seq: Sequence) -> dict[str, Any]:
        """The function's parameter values: defaults and the chosen ones."""
        if seq.func is None:
            return {}
        try:
            answer = await self.catalog.params(seq, "none")
        except SequenceError:
            return dict(seq.params)
        return {
            p["name"]: p.get("default")
            for p in answer.get("params", [])
            if isinstance(p, dict) and isinstance(p.get("name"), str)
        } | dict(seq.params)

    # --- FoE --------------------------------------------------------------------

    async def foe(
        self,
        sha256: str,
        transform: FovTransform | None,
        roi: dict[str, Any] | None,
        foe_fraction: float = 0.95,
    ) -> dict[str, Any]:
        """`{total, groups, notes}` of the FoE analysis (boxes as `Fov`, world mm)."""
        args: dict[str, Any] = {"sequence": sha256, "foe_fraction": foe_fraction}
        if transform is not None:
            args["transform"] = fov_ops.gateway_transform(transform)
        if roi is not None:
            args["roi"] = roi
        key = _key(args)
        if key in self._foes:
            return self._foes[key]
        if self.call is None:
            raise SequenceError("The MRX gateway is not available.")
        try:
            answer = await self.call(FOE_TOOL, args)
        except Exception as e:
            raise SequenceError(str(e) or type(e).__name__) from e
        try:
            total, groups, notes = foe_boxes(answer)
        except FoeError as e:
            raise SequenceError(str(e)) from e
        notes += [str(w) for w in (answer.get("warnings") or [])]
        out = {
            "total": total.model_dump() if total else None,
            "groups": [g.model_dump() for g in groups],
            "notes": notes,
        }
        return self._foes.put(key, out)

    # --- the encoded FoV (trajectory; until a tool does it) --------------------------

    async def encoded(
        self, sha256: str, transform: FovTransform | None, slab: Fov | None = None
    ) -> dict[str, Any]:
        """The FoV the sequence encodes, estimated from its trajectory
        (encoded_fov.py): `{fov, matrix, voxel_mm, cartesian, warnings}`."""
        t = transform or FovTransform()
        key = _key(sha256, t.rotation_deg, t.scale, t.position_mm, slab.model_dump() if slab else None)
        if key in self._encoded:
            return self._encoded[key]
        if self.call is None or self.read is None:
            raise SequenceError("The MRX gateway is not available.")
        out = await encoded_fov.estimate(self.call, self.read, sha256, t, slab)
        return self._encoded.put(key, out)

    # --- base FoV and resolution ------------------------------------------------------

    async def base(self, seq: Sequence | None) -> dict[str, Any]:
        """The sequence's own FoV (`size_mm`, `source`), its .seq hash and
        definitions, and warnings."""
        if seq is None:
            return {
                "size_mm": DEFAULT_BASE_MM,
                "source": "default",
                "seq": None,
                "definitions": {},
                "warnings": ["No sequence chosen: the FoV is relative to a default box."],
            }
        sha, defs = await self.build(seq)
        size = definitions_fov(defs)
        if size is not None:
            return {"size_mm": size, "source": "definitions", "seq": sha, "definitions": defs, "warnings": []}
        try:
            enc = await self.encoded(sha, None)
            return {
                "size_mm": tuple(enc["fov"]["size_mm"]),
                "source": "trajectory",
                "seq": sha,
                "definitions": defs,
                "warnings": [
                    "The sequence names no FOV in its definitions: estimated from its trajectory.",
                    *enc["warnings"],
                ],
            }
        except Exception as e:  # noqa: BLE001 - then the default
            return {
                "size_mm": DEFAULT_BASE_MM,
                "source": "default",
                "seq": sha,
                "definitions": defs,
                "warnings": [
                    (
                        "The sequence names no FOV in its definitions and its trajectory gave none "
                        f"({e}): the base FOV is a default box."
                    )
                ],
            }

    async def resolution(
        self, seq: Sequence, sha: str, defs: dict[str, Any], base_mm: Vec3, trajectory: bool = True
    ) -> dict[str, Any] | None:
        """The sequence's resolution (`matrix`, `voxel_mm` of the untransformed
        sequence, `source`): from its definitions, else its parameters, else
        (`trajectory`) estimated from its trajectory. None if none of them tells."""
        found = definitions_resolution(defs, definitions_fov(defs) or base_mm)
        if found is None:
            values = await self.param_values(seq)
            found = params_resolution(values, definitions_fov(defs))
        if found is None and trajectory:
            try:
                enc = await self.encoded(sha, None)
                found = {
                    "matrix": tuple(enc["matrix"]),
                    "voxel_mm": tuple(enc["voxel_mm"]),
                    "source": "trajectory",
                }
            except Exception:
                log.warning("no resolution from the trajectory of %s", sha, exc_info=True)
        if found is None:
            return None
        return {
            "matrix": list(found["matrix"]),
            "voxel_mm": [round(float(v), 6) for v in found["voxel_mm"]],
            "source": found["source"],
        }

    # --- the phantom -----------------------------------------------------------------

    async def phantom_grid(self, phantom: Phantom | None) -> dict[str, Any] | None:
        """The phantom's bounding box (an OBB as the FoE analysis takes it, `roi`), as a
        box (`box`, world mm) and its voxel size (`spacing_mm`). None if unknown."""
        if self.maps is None:
            return None
        try:
            native = await self.maps.get(phantom or DEFAULT_PHANTOM)
        except Exception:
            log.warning("no grid of the phantom", exc_info=True)
            return None
        affine, shape = native.get("affine"), native.get("shape")
        if not isinstance(affine, list) or not isinstance(shape, list) or len(shape) < 3:
            return None
        a = np.asarray(affine, dtype=float)[:3]
        cols = a[:, :3]
        spacing = np.linalg.norm(cols, axis=0)
        r = cols / spacing
        if np.linalg.det(r) < 0:
            r[:, 2] = -r[:, 2]
        n = np.asarray(shape[:3], dtype=float)
        center = a[:, :3] @ ((n - 1) / 2) + a[:, 3]
        size = spacing * n
        box = Fov(
            center_mm=tuple(round(float(c), 6) for c in center),  # type: ignore[arg-type]
            rotation_deg=fov_ops.euler_deg(r),
            size_mm=tuple(round(float(s), 6) for s in size),  # type: ignore[arg-type]
        )
        return {"box": box, "roi": obb(box), "spacing_mm": [float(s) for s in spacing]}

    # --- for a measurement -------------------------------------------------------------

    async def prepare(self, spec: dict[str, Any], args: dict[str, Any]) -> list[str]:
        """Complete the arguments of the gateway's `measure` with the geometry: `fov`
        (the user's FoV as a box, for the reco), `transform` and, for a simulation,
        `roi`, `crop` and `grid`. `spec`: the state's `fov`, `sequence`, `phantom` and
        the simulation `settings` (JSON). Returns warnings."""
        warnings: list[str] = []
        seq = _SEQUENCE.validate_python(spec["sequence"]) if spec.get("sequence") else None
        choice = _FOV_CHOICE.validate_python(spec["fov"])
        try:
            base = await self.base(seq)
        except Exception as e:  # noqa: BLE001 - the pipeline's build says what is wrong
            base = {
                "size_mm": DEFAULT_BASE_MM,
                "source": "default",
                "seq": None,
                "definitions": {},
                "warnings": [f"The sequence's own FOV is unknown ({e}): taken as a default box."],
            }
        warnings += base["warnings"]
        base_mm: Vec3 = tuple(base["size_mm"])  # type: ignore[assignment]
        t, non_uniform = fov_ops.transform_of(choice, base_mm)
        if non_uniform:
            warnings.append(
                "The FoV's scale differs per axis: the Pulseq interpreter scales uniformly, so the "
                f"geometric mean {t.scale:.4g} is used."
            )
        box = fov_ops.box_of(choice, base_mm)
        args["fov"] = box.model_dump(mode="json")
        args["transform"] = fov_ops.gateway_transform(t)
        if any(abs(a) > 1e-9 for a in t.rotation_deg):
            warnings.append(
                "The reconstruction ignores the FoV's rotation for now: it reconstructs on an "
                "axis-aligned grid around the FoV's centre."
            )
        if args.get("mode") == "measure" and (t != FovTransform()):
            warnings.append(
                "The scanner gets no FoV transform yet: it measures the sequence as built (at the "
                "isocentre, unrotated, unscaled)."
            )
        if args.get("mode") != "simulate":
            return warnings

        settings = _SETTINGS.validate_python(spec.get("settings") or {"mode": "simulate"})
        phantom = spec.get("phantom")
        grid_info = await self.phantom_grid(_phantom(phantom))
        if grid_info is not None:
            args["roi"] = grid_info["roi"]

        foc = settings.foc
        if isinstance(foc, FocFoe):
            args["crop"] = {"foe_fraction": foc.foe_fraction}
        elif isinstance(foc, FocFov):
            base_box = fov_ops.base_box(base_mm)
            enlarged = base_box.model_copy(
                update={"size_mm": tuple(s * f for s, f in zip(base_mm, foc.factor, strict=True))}
            )
            args["crop"] = {"box": fov_ops.apply(t, enlarged).model_dump(mode="json")}
        elif isinstance(foc, FocUser):
            args["crop"] = {"box": foc.box.model_dump(mode="json")}

        grid = settings.grid
        if isinstance(grid, GridUser):
            args["grid"] = {"matrix": list(grid.matrix)}
        elif isinstance(grid, GridSequence) and seq is not None and base["seq"] is not None:
            res = await self.resolution(seq, base["seq"], base["definitions"], base_mm)
            if res is None:
                warnings.append(
                    "The sequence's resolution is unknown (definitions, parameters, trajectory): "
                    "simulated at the phantom's voxel size."
                )
            else:
                args["grid"] = {"voxel_mm": [v * t.scale for v in res["voxel_mm"]]}
        if "grid" not in args:
            if grid_info is not None:
                args["grid"] = {"voxel_mm": grid_info["spacing_mm"]}
            else:
                warnings.append("The phantom's voxel size is unknown: simulated on the FoV's matrix.")
                args["grid"] = {"matrix": list(args.get("matrix") or [128, 128, 1])}
        warnings.append(
            "The reconstruction ignores the Field of Crop and the simulation grid for now: it "
            "reconstructs the FoV on the planned matrix."
        )
        return warnings


def _phantom(raw: Any) -> Phantom | None:
    if raw is None:
        return None
    from .models import CasPhantom, PhantomChoice

    if isinstance(raw, dict) and "sha256" in raw:
        return CasPhantom.model_validate(raw)
    return PhantomChoice.model_validate(raw)


def geometry_spec(fov: Any, sequence: Any, phantom: Any, settings: dict[str, Any] | None) -> dict[str, Any]:
    """What `SequenceGeometry.prepare` needs of a state and configuration, as JSON."""
    dump = lambda v: v.model_dump(mode="json") if hasattr(v, "model_dump") else v
    return {
        "fov": dump(fov),
        "sequence": dump(sequence),
        "phantom": dump(phantom),
        "settings": settings,
    }
