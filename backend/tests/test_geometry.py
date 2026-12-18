"""The sequence's geometry: the user's FoV (relative/absolute), the transform the
sequence is loaded with, the base FoV and resolution from definitions or parameters,
and the interim FoV estimate from a k-space."""

import numpy as np
import pytest

from anyfield import encoded_fov
from anyfield import fov as fov_ops
from anyfield import seq_geometry as g
from anyfield.models import AbsoluteFov, Fov, FovTransform, RelativeFov

BASE = (200.0, 200.0, 100.0)


def box(center=(0, 0, 0), rotation=(0, 0, 0), size=BASE):
    return Fov(center_mm=center, rotation_deg=rotation, size_mm=size)


def test_quaternion_is_unit_length_and_unrounded():
    q = fov_ops.quaternion((10, 20, 30))
    assert sum(x * x for x in q) == pytest.approx(1, abs=1e-15) and q[0] >= 0
    assert fov_ops.quaternion((0, 0, 90)) == pytest.approx([2**-0.5, 0, 0, 2**-0.5])


def test_a_transform_moves_a_box():
    t = FovTransform(position_mm=(10, 0, 0), rotation_deg=(0, 0, 90), scale=2)
    out = fov_ops.apply(t, box(center=(5, 0, 0), size=(10, 20, 30)))
    # centre: 2 * R(5, 0, 0) + p = (0, 10, 0) + (10, 0, 0)
    assert out.center_mm == pytest.approx((10, 10, 0))
    assert out.rotation_deg == pytest.approx((0, 0, 90)) and out.size_mm == (20, 40, 60)


def test_scale_of_is_the_geometric_mean():
    assert fov_ops.scale_of((400, 400, 200), BASE) == (pytest.approx(2), False)
    scale, non_uniform = fov_ops.scale_of((400, 200, 100), BASE)
    assert scale == pytest.approx(2 ** (1 / 3)) and non_uniform


def test_modes_keep_the_box():
    t = FovTransform(position_mm=(1, 2, 3), rotation_deg=(0, 30, 0), scale=1.5)
    rel = RelativeFov(transform=t)
    absolute, _ = fov_ops.with_mode(rel, "absolute", BASE)
    assert isinstance(absolute, AbsoluteFov)
    assert absolute.box.size_mm == (300, 300, 150) and absolute.box.center_mm == pytest.approx((1, 2, 3))
    back, non_uniform = fov_ops.with_mode(absolute, "relative", BASE)
    assert not non_uniform and back.transform.scale == pytest.approx(1.5)
    assert back.transform.rotation_deg == pytest.approx((0, 30, 0))


def test_check_choice_normalizes_and_limits():
    rel = RelativeFov(transform=FovTransform(rotation_deg=(0, 0, 190)))
    assert fov_ops.check_choice(rel).transform.rotation_deg == (0, 0, -170)
    with pytest.raises(ValueError, match="scale"):
        fov_ops.check_choice(RelativeFov(transform=FovTransform(scale=1000)))


def test_gateway_transform_is_in_metres():
    t = FovTransform(position_mm=(10, -20, 30), scale=0.5)
    assert fov_ops.gateway_transform(t) == {
        "position": [0.01, -0.02, 0.03],
        "rotation": [1.0, 0.0, 0.0, 0.0],
        "scale": 0.5,
    }


SEQ_HEAD = """# Pulseq sequence file
[VERSION]
major 1
minor 5

[DEFINITIONS]
AdcRasterTime 1e-07
FOV 0.22 0.22 0.005
Name gre
ReconMatrix 64 64 1

[BLOCKS]
 1 1 0 0 0 0 0 0
"""


def test_parse_definitions():
    defs = g.parse_definitions(SEQ_HEAD)
    assert defs == {
        "AdcRasterTime": 1e-07,
        "FOV": [0.22, 0.22, 0.005],
        "Name": "gre",
        "ReconMatrix": [64, 64, 1],
    }
    assert g.definitions_fov(defs) == pytest.approx((220, 220, 5))
    res = g.definitions_resolution(defs, g.definitions_fov(defs))
    assert res["matrix"] == (64, 64, 1) and res["voxel_mm"] == pytest.approx((220 / 64, 220 / 64, 5))


def test_lower_case_definitions_and_slice_thickness():
    defs = {"fov": [0.2, 0.2], "slice_thickness": 0.004, "recon_matrix": [32, 32]}
    assert g.definitions_fov(defs) == pytest.approx((200, 200, 4))


@pytest.mark.parametrize(
    ("values", "size", "matrix"),
    [
        # anyseq gre.py / tse.py: fov (x, y, slice) in m, n_read, n_phase
        ({"fov": [0.22, 0.22, 0.003], "n_read": 96, "n_phase": 64}, (220, 220, 3), (96, 64, 1)),
        # gre_seq.py: fov_xy, slice_thickness, Nread, Nphase
        (
            {"fov_xy": [0.2, 0.2], "slice_thickness": 0.008, "Nread": 64, "Nphase": 64},
            (200, 200, 8),
            (64, 64, 1),
        ),
        # a 3D sequence keeps its voxels along z
        (
            {"fov": [0.2, 0.2, 0.1], "n_read": 64, "n_phase": 64, "n_partitions": 32},
            (200, 200, 100),
            (64, 64, 32),
        ),
        # radial: no phase count, as read
        ({"fov": [0.2, 0.2, 0.005], "n_readout": 128}, (200, 200, 5), (128, 128, 1)),
    ],
)
def test_params_resolution(values, size, matrix):
    assert g.params_fov(values) == pytest.approx(size)
    assert g.params_resolution(values, None)["matrix"] == matrix


def test_params_that_name_nothing():
    values = {"flip_angle": 5, "fov": "big", "n_read": True}
    assert g.params_fov(values) is None and g.params_resolution(values, None) is None


def cartesian_kspace(n=(32, 16), fov_mm=(220, 110), rotation=(0, 0, 0)):
    """A 2D Cartesian k-space (1/m) of the given FoV and matrix, rotated as the
    sequence is loaded."""
    dk = [1000 / f for f in fov_mm]
    kx, ky = np.meshgrid((np.arange(n[0]) - n[0] // 2) * dk[0], (np.arange(n[1]) - n[1] // 2) * dk[1])
    logical = np.stack([kx.ravel(), ky.ravel(), np.zeros(kx.size)], axis=1)
    world = logical @ fov_ops.rotation_matrix(rotation).T
    t = np.arange(len(world)) * 1e-5
    return np.column_stack([world, t])


def test_encoded_fov_of_a_cartesian_kspace():
    t = FovTransform(position_mm=(0, 0, 10), rotation_deg=(0, 0, 45))
    slab = box(center=(0, 0, 10), rotation=(0, 0, 45), size=(220, 110, 5))
    out = encoded_fov.estimate_from_kspace(cartesian_kspace(rotation=(0, 0, 45)), t, slab)
    assert out["cartesian"] and out["matrix"] == [32, 16, 1]
    assert out["fov"]["size_mm"] == pytest.approx([220, 110, 5], rel=1e-3)
    assert list(out["fov"]["center_mm"]) == [0, 0, 10] and not out["warnings"]


def test_an_unbounded_axis_is_unknown():
    out = encoded_fov.estimate_from_kspace(cartesian_kspace(), FovTransform())
    assert out["fov"]["size_mm"][2] == 1.0 and "not encoded" in out["warnings"][0]


def test_an_empty_trajectory_is_an_error():
    with pytest.raises(encoded_fov.EncodedFovError):
        encoded_fov.estimate_from_kspace(np.zeros((4, 4)), FovTransform())
