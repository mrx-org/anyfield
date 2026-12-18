"""The Field of Effect of a sequence: the boxes of rapisim_analyze_rf_foe as Fovs (foe.py)."""

import numpy as np
import pytest

from anyfield.foe import FoeError, foe_boxes, obb
from anyfield.fov import euler_deg, rotation_matrix
from anyfield.models import Fov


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


def test_a_slice_is_the_box_as_returned_across_the_roi_in_its_plane():
    fov, groups, notes = foe_boxes(EPI)
    assert groups == []
    assert fov.center_mm == pytest.approx((0, 0, 0))
    assert fov.rotation_deg == pytest.approx((0, 0, 0))
    # Nothing clamped and not the declared 200 mm: the roi's 2 m, as the analysis gives it
    assert fov.size_mm == pytest.approx((2000, 2000, 8.008))
    assert "x, y" in notes[0]


@pytest.mark.parametrize("rotation", [(0, 0, 0), (20, 0, 0), (10, -30, 45), (-60, 15, 170)])
def test_a_tilted_slab_gives_its_centre_rotation_and_size(rotation):
    r = rotation_matrix(rotation)
    # Columns of r are the FOV's axes; the analysis gives them in another order, one flipped
    answer = {
        "seq_fov": xyz((0.3, 0.3, 0.3)),
        "total_foe": box((0.01, -0.02, 0.03), [r[:, 2], -r[:, 0], r[:, 1]], (0.02, 0.1, 0.15)),
    }
    fov, _, notes = foe_boxes(answer)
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


def test_without_any_selective_pulse_the_fov_is_the_whole_roi():
    answer = {"seq_fov": xyz((0.25, 0.25, 0.1)), "total_foe": box((0, 0, 0), np.eye(3), (1, 1, 1))}
    fov, _, notes = foe_boxes(answer)
    assert fov.size_mm == pytest.approx((2000, 2000, 2000))
    assert "no slice or slab" in notes[0]


def test_no_box_is_an_error():
    with pytest.raises(FoeError):
        foe_boxes({})


def test_an_empty_box_is_none():
    total, groups, notes = foe_boxes({"total_foe": box((0, 0, 0), np.eye(3), (0, 0, 0))})
    assert total is None and groups == [] and "empty" in notes[0]


def test_the_groups_are_boxes_too():
    slices = [box((0, 0, z), np.eye(3), (0.1, 0.1, 0.002)) for z in (-0.01, 0.01)]
    answer = {"total_foe": box((0, 0, 0), np.eye(3), (0.1, 0.1, 0.012)), "total_foe_set": slices}
    total, groups, _ = foe_boxes(answer)
    assert total.size_mm == pytest.approx((200, 200, 24))
    assert [g.center_mm[2] for g in groups] == pytest.approx([-10, 10])


def test_obb_round_trips():
    b = Fov(center_mm=(10, -20, 30), rotation_deg=(10, 20, 30), size_mm=(100, 50, 4))
    again, _, _ = foe_boxes({"total_foe": obb(b)})
    assert again.center_mm == pytest.approx(b.center_mm)
    assert again.size_mm == pytest.approx(b.size_mm)
    assert rotation_matrix(again.rotation_deg) == pytest.approx(rotation_matrix(b.rotation_deg), abs=1e-9)


def test_euler_at_gimbal_lock_still_gives_the_matrix():
    r = rotation_matrix((30, 90, 10))
    assert rotation_matrix(euler_deg(r)) == pytest.approx(r, abs=1e-9)
