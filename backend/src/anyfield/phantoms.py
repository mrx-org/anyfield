"""BIfTI phantoms, all from the MRX gateway: the catalog (`bifti_list_collections`,
`bifti_list_phantoms`), the display maps of a phantom (`bifti_get_property_maps`) and
the phantom itself, as a bifti .zip for the browser (`bifti_get_phantom`).
The caller's phantoms in the CAS are their .zip files (file_tools.UserFiles). anyfield keeps no phantom
data of its own; it only shows what the gateway returns.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

import numpy as np

from .cache import Cached
from .calllog import KV
from .fov import rotation_matrix
from .models import CasPhantom, Fov, Int3, Phantom, PhantomChoice

# What `phantom: null` in the state stands for
DEFAULT_PHANTOM = PhantomChoice(collection="endres-brainweb-002", name="subj04-3T-1mm.json")

# Property keys of `bifti_get_property_maps`, in display order
PROPERTY_KEYS = ["density", "T1", "T2", "T2dash", "ADC", "dB0", "B1plus", "B1minus"]

_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+\- ]*$")
_SHA256 = re.compile(r"\b[0-9a-f]{64}\b")

# Voxels of the phantom a browser loads to combine its tissues itself (get_phantom_zip),
# as bifti_get_property_maps by default: BrainWeb 1 mm (7.1 M) comes whole, larger
# phantoms (e.g. 0.5 mm, ~57 M) coarsened by an integer factor
MAX_ZIP_VOXELS = 8_000_000

Call = Callable[[str, dict[str, Any]], Awaitable[Any]]


class PhantomError(ValueError):
    pass


def safe_part(s: str) -> str:
    """A registry name, or PhantomError."""
    if not _SAFE.match(s) or ".." in s:
        raise PhantomError(f"Invalid name: {s!r}")
    return s


def flatten(phantoms: list) -> list[str]:
    out: list[str] = []
    for entry in phantoms:
        out.extend([entry] if isinstance(entry, str) else flatten(entry.get("phantoms", [])))
    return out


def subtree(phantoms: list, path: list[str]) -> list:
    for group in path:
        match = [e for e in phantoms if isinstance(e, dict) and e.get("group") == group]
        if not match:
            raise PhantomError(f"No group {group!r}")
        phantoms = match[0].get("phantoms", [])
    return phantoms


class Catalog(Cached):
    """The phantom catalog. `call(tool, arguments)` calls a gateway tool, e.g.
    `GatewayClient.call_tool`. The registry changes rarely and is the same for
    every user, so answers are cached for 10 minutes; with a `store` the last
    known one outlives the container (cache.py)."""

    unavailable = PhantomError

    def __init__(self, call: Call | None, ttl_s: float = 600, store: KV | None = None) -> None:
        super().__init__(call, ttl_s, store)

    async def collections(self) -> list[dict[str, Any]]:
        """`{collection, description, phantom_count}` per collection."""
        data = await self._cached("bifti_list_collections", {})
        return [
            {
                "collection": c["name"],
                "description": c.get("description", ""),
                "phantom_count": c.get("phantom_count", 0),
            }
            for c in data.get("collections", [])
        ]

    async def phantoms(self, collection: str, path: list[str] | None = None) -> list:
        safe_part(collection)
        tree = await self._cached("bifti_list_phantoms", {"collection": collection, "path": []})
        return subtree(tree.get("phantoms", []), path or [])

    async def check(self, collection: str, name: str) -> None:
        if name not in flatten(await self.phantoms(collection)):
            raise PhantomError(f"No phantom {name!r} in {collection!r}")


# --- Display maps ---------------------------------------------------------------


def fov_affine(fov: Fov, matrix: Int3) -> np.ndarray:
    """Voxel-to-world affine (4x4) of the scan grid: `matrix` voxels filling the FOV
    box, the last column the centre of voxel (0, 0, 0)."""
    r = rotation_matrix(fov.rotation_deg)
    size = np.asarray(fov.size_mm, dtype=float)
    voxel = size / np.asarray(matrix, dtype=float)
    a = np.eye(4)
    a[:3, :3] = r * voxel  # column j: step along voxel axis j
    a[:3, 3] = np.asarray(fov.center_mm) + r @ (voxel / 2 - size / 2)
    return a


def _square(rows: list[list[float]]) -> np.ndarray:
    return np.vstack([np.asarray(rows, dtype=float), [0.0, 0.0, 0.0, 1.0]])


def to_phantom_frame(native: dict[str, Any], world: np.ndarray) -> list[list[float]]:
    """A grid in the maps' (scanner) frame, rotated back into the phantom's RAS+
    frame, which is what the gateway takes as `grid`. `native` is the maps
    result on the phantom's own grid: it has the same grid in both frames."""
    scanner, phantom = _square(native["affine"]), _square(native["affine_phantom"])
    to_scanner = scanner @ np.linalg.inv(phantom)
    rows = (np.linalg.inv(to_scanner) @ world)[:3]
    # Rounded, so that the same FOV always gives the same call (and gateway memo)
    return [[round(float(v), 6) + 0.0 for v in row] for row in rows]


class PhantomMaps(Cached):
    """Display maps of a phantom from the gateway: one NIfTI per property (tissues
    combined), with label, unit, value range and a URL any browser may load. The
    gateway remembers computed maps; answers are cached here for 10 minutes, in
    memory only (their URLs point into the CAS, which evicts)."""

    unavailable = PhantomError

    def __init__(self, call: Call | None, ttl_s: float = 600) -> None:
        super().__init__(call, ttl_s)

    async def get(
        self,
        choice: Phantom,
        grid: list[list[float]] | None = None,
        matrix=None,
        tissues: list[str] | None = None,
    ):
        """Maps of all tissues combined, or of `tissues` only."""
        args = phantom_args(choice)
        if grid is not None:
            args["grid"] = {"affine": grid, "resolution": list(matrix)}
        if tissues is not None:
            args["tissues"] = sorted(set(tissues))
        return await self._cached("bifti_get_property_maps", args)

    async def on_fov(
        self, choice: Phantom, fov: Fov, matrix: Int3, tissues: list[str] | None = None
    ) -> dict[str, Any]:
        """The maps resampled onto the planned scan grid (FOV and matrix)."""
        native = await self.get(choice)
        return await self.get(choice, to_phantom_frame(native, fov_affine(fov, matrix)), matrix, tissues)

    async def zip(self, choice: Phantom) -> tuple[str, dict[str, Any]]:
        """The phantom as a bifti .zip with all its tissues, resliced by the gateway onto
        its `reslice_to` if it has one (else as it is), coarsened by an integer factor if
        that has more than MAX_ZIP_VOXELS voxels: its hash in the CAS and the grid it
        is on (`shape`, `spacing_mm`, `coarsening`; empty if the gateway names none).
        The tissues stay apart: whoever loads it combines them."""
        args = {**phantom_args(choice), "reslice": True, "max_voxels": MAX_ZIP_VOXELS}
        answer = await self._cached("bifti_get_phantom", args)
        # The archive is a resource link (or named in the text), the rest its grid
        text = answer if isinstance(answer, str) else json.dumps(answer)
        found = _SHA256.search(text)
        if found is None:
            raise PhantomError(f"The MRX gateway returned no phantom file: {text[:200]}")
        grid = (
            {k: answer[k] for k in ("shape", "spacing_mm", "coarsening") if k in answer}
            if isinstance(answer, dict)
            else {}
        )
        return found.group(0), grid

    async def tissues(self, choice: Phantom) -> list[str]:
        """The tissue names of a phantom (sorted), to choose which the maps combine."""
        answer = await self._cached("bifti_list_tissues", phantom_args(choice))
        return list(answer.get("tissues", []))


def phantom_args(choice: Phantom) -> dict[str, Any]:
    """How the bifti tools name a phantom: registry file name or CAS hash."""
    if isinstance(choice, CasPhantom):
        return {"phantom": {"sha256": choice.sha256}}
    return {"collection": choice.collection, "phantom": {"file_name": choice.name}}


def public_zip(
    sha256: str, url: str, grid: dict[str, Any], tissues: list[str], choice: Phantom, default: bool
) -> dict[str, Any]:
    """What `get_phantom_zip` returns: where the .zip is, its grid and the phantom's tissues."""
    return {
        "phantom": choice.model_dump(),
        "default": default,
        "sha256": sha256,
        "url": url,
        "shape": grid.get("shape"),
        "spacing_mm": grid.get("spacing_mm"),
        # Integer factor the grid was coarsened by to fit MAX_ZIP_VOXELS (1: not at all)
        "coarsening": grid.get("coarsening", 1),
        "tissues": tissues,
    }


def public_maps(raw: dict[str, Any], choice: Phantom, default: bool) -> dict[str, Any]:
    """What `get_phantom_maps` returns: the grid and per property what a viewer needs."""
    keep = ("key", "label", "unit", "range", "url")
    return {
        "phantom": choice.model_dump(),
        "default": default,
        "shape": raw.get("shape"),
        "spacing_mm": raw.get("spacing_mm"),
        "affine": raw.get("affine"),
        "coarsening": raw.get("coarsening", 1),
        # The tissues combined (all of them unless some were chosen)
        "tissues": raw.get("tissues"),
        "properties": [{k: p.get(k) for k in keep} for p in raw.get("properties", [])],
    }
