import pytest

trimesh = pytest.importorskip("trimesh")

from eval.cadprompt.score import chamfer, chamfer_meshes, mesh_points


def test_identical_meshes_are_0_apart():
    box = trimesh.creation.box((40, 20, 10))
    assert chamfer_meshes(box, box.copy()) == 0.0


def test_a_box_and_a_scaled_copy_are_0_apart_after_normalization():
    box = trimesh.creation.box((40, 20, 10))
    bigger = box.copy()
    bigger.apply_scale(7.5)
    bigger.apply_translation((300, -50, 12))
    assert chamfer_meshes(box, bigger) == pytest.approx(0.0, abs=1e-9)
    # the normalized points: centered on the bbox center, bbox diagonal 1
    size, points = mesh_points(box)
    assert size == pytest.approx([40, 20, 10]) and abs(points).max() <= 0.5 + 1e-9 and len(points) == 2048


def test_a_box_and_a_cylinder_are_apart():
    box = trimesh.creation.box((20, 20, 20))
    cylinder = trimesh.creation.cylinder(radius=10, height=20, sections=64)
    far = chamfer_meshes(box, cylinder)
    assert far > 0.01
    # and the distance is symmetric
    assert chamfer_meshes(cylinder, box) == pytest.approx(far)


def test_chamfer_averages_both_directions():
    import numpy as np

    a = np.array([[0.0, 0.0, 0.0]])
    b = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
    # a -> b: 0; b -> a: (0 + 1) / 2; averaged: 0.25
    assert chamfer(a, b) == pytest.approx(0.25)
