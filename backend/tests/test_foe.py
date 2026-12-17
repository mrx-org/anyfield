"""The FOV a sequence plays at: the FoE box of rapisim_analyze_rf_foe as a Fov (foe.py)
and the tool compute_fov, with a fake gateway."""

import numpy as np
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from anyfield.foe import FoeError, euler_deg, fov_of_foe
from anyfield.fov import rotation_matrix
from anyfield.models import Fov
from anyfield.sequences import SequenceCatalog
from anyfield.server import build
from anyfield.store import MemoryStore
from anyfield.views import ComputedFov

SEQ_HASH = "b" * 64
PY_HASH = "c" * 64


def xyz(v):
    return {"x": float(v[0]), "y": float(v[1]), "z": float(v[2])}


def box(center_m, axes, half_m):
    return {"center": xyz(center_m), "axes": [xyz(a) for a in axes], "half_extents": xyz(half_m)}


# What the gateway answered for mrseq's epi2d_se (one 8 mm slice, FOV 200 mm): the box's
# axes permuted and flipped, the plane of the slice cropped to the roi (1 m)
EPI = {
    "seq_fov": xyz((0.2, 0.2, 0.008)),
    "total_foe": box((0, 0, -1.4e-17), [(0, -1, 0), (-1, 0, 0), (0, 0, -1)], (1, 1, 0.004004)),
    "warnings": [],
}


def test_a_slice_takes_its_thickness_from_the_pulses_and_its_plane_from_the_sequence():
    fov, notes = fov_of_foe(EPI, Fov())
    assert fov.center_mm == pytest.approx((0, 0, 0))
    assert fov.rotation_deg == pytest.approx((0, 0, 0))
    assert fov.size_mm == pytest.approx((200, 200, 8.008))
    assert "x, y" in notes[0]


@pytest.mark.parametrize("rotation", [(0, 0, 0), (20, 0, 0), (10, -30, 45), (-60, 15, 170)])
def test_a_tilted_slab_gives_its_centre_rotation_and_size(rotation):
    r = rotation_matrix(rotation)
    # Columns of r are the FOV's axes; the analysis gives them in another order, one flipped
    answer = {
        "seq_fov": xyz((0.3, 0.3, 0.3)),
        "total_foe": box((0.01, -0.02, 0.03), [r[:, 2], -r[:, 0], r[:, 1]], (0.02, 0.1, 0.15)),
    }
    fov, notes = fov_of_foe(answer, Fov())
    assert notes == []
    assert fov.center_mm == pytest.approx((10, -20, 30))
    # The same box: each of its edges (axis and length) is one of the FOV's
    got = rotation_matrix(fov.rotation_deg)
    for axis, size in zip(r.T, (200, 300, 40), strict=True):
        j = int(np.argmax(np.abs(got.T @ axis)))
        assert abs(got[:, j] @ axis) == pytest.approx(1)
        assert fov.size_mm[j] == pytest.approx(size)
    if rotation == (0, 0, 0):
        assert fov.rotation_deg == pytest.approx((0, 0, 0))
        assert fov.size_mm == pytest.approx((200, 300, 40))


def test_axes_nothing_bounds_keep_the_current_size_without_a_declared_fov():
    answer = {
        "seq_fov": xyz((1, 1, 1)),  # the analysis' stand-in when the .seq declares none
        "total_foe": box((0, 0, 0.05), np.eye(3), (1, 1, 0.0025)),
    }
    fov, _ = fov_of_foe(answer, Fov(size_mm=(220, 180, 100)))
    assert fov.size_mm == pytest.approx((220, 180, 5))
    assert fov.center_mm == pytest.approx((0, 0, 50))


def test_without_any_selective_pulse_only_the_declared_fov_is_used():
    answer = {"seq_fov": xyz((0.25, 0.25, 0.1)), "total_foe": box((0, 0, 0), np.eye(3), (1, 1, 1))}
    fov, notes = fov_of_foe(answer, Fov())
    assert fov.size_mm == pytest.approx((250, 250, 100))
    assert "no slice or slab" in notes[0]


@pytest.mark.parametrize("answer", [{}, {"total_foe": box((0, 0, 0), np.eye(3), (0, 0, 0))}])
def test_no_box_or_an_empty_one_is_an_error(answer):
    with pytest.raises(FoeError):
        fov_of_foe(answer, Fov())


def test_euler_at_gimbal_lock_still_gives_the_matrix():
    r = rotation_matrix((30, 90, 10))
    assert rotation_matrix(euler_deg(r)) == pytest.approx(r, abs=1e-9)


class FakeGateway:
    def __init__(self, foe=EPI):
        self.calls = []
        self.foe = foe

    async def __call__(self, tool, args):
        self.calls.append((tool, args))
        if tool == "seq_describe":
            return {
                "func": args["func"],
                "doc": "",
                "summary": "",
                "params": [{"name": "fov", "default": 0.2}],
            }
        if tool == "seq_build":
            return {"sha256": SEQ_HASH, "duration_s": 1.0}
        if tool == "rapisim_analyze_rf_foe":
            return self.foe
        raise ToolError(tool)


@pytest.fixture
def gateway():
    return FakeGateway()


@pytest.fixture
async def client(as_user, gateway):
    as_user("alice")
    mcp = build(MemoryStore(), "https://anyfield.test", sequences=SequenceCatalog(gateway))
    async with Client(mcp) as c:
        c.key = (await c.call_tool("create_project", {})).structured_content["key"]
        yield c


PY_SEQ = {"sha256": PY_HASH, "type": "py", "name": "epi.py", "func": "main", "params": {"fov": 0.25}}


async def test_with_a_session_the_sequence_is_built_analysed_without_transform_and_its_fov_set(
    client, gateway
):
    await client.call_tool("patch_state", {"session_key": client.key, "patch": {"sequence": PY_SEQ}})
    got = (await client.call_tool("compute_fov", {"session_key": client.key})).structured_content
    ComputedFov.model_validate(got)
    assert got["seq"] == SEQ_HASH
    assert got["fov"]["size_mm"] == pytest.approx([200, 200, 8.008])
    built = next(a for t, a in gateway.calls if t == "seq_build")
    assert built["func"] == "main" and built["params"] == {"fov": 0.25}
    assert built["source"] == {"type": "cas", "path": PY_HASH}
    assert ("rapisim_analyze_rf_foe", {"sequence": SEQ_HASH}) in gateway.calls
    state = (await client.call_tool("get_state", {"session_key": client.key})).structured_content["state"]
    assert state["fov"]["size_mm"] == pytest.approx([200, 200, 8.008])
    # A change of its own: undo brings the old FOV back
    undone = (await client.call_tool("undo", {"session_key": client.key})).structured_content
    assert undone["state"]["fov"] == Fov().model_dump(mode="json")


async def test_a_seq_file_is_analysed_as_it_is(client, gateway):
    seq = {"sha256": SEQ_HASH, "type": "seq", "name": "epi.seq"}
    got = (await client.call_tool("compute_fov", {"sequence": seq})).structured_content
    assert ComputedFov.model_validate(got).rev is None
    assert got["fov"]["size_mm"] == pytest.approx([200, 200, 8.008])
    assert not any(t == "seq_build" for t, _ in gateway.calls)
    assert ("rapisim_analyze_rf_foe", {"sequence": SEQ_HASH}) in gateway.calls


async def test_without_a_sequence_it_fails(client):
    with pytest.raises(ToolError, match="No sequence"):
        await client.call_tool("compute_fov", {"session_key": client.key})
