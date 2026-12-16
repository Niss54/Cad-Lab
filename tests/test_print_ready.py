import numpy as np
import pytest
import trimesh

from checks.print_ready import (
    DENSITY_G_CM3,
    MIN_BED_CONTACT_MM2,
    check_placed,
    place,
    print_report,
)
from checks.printability import overhang_fraction
from checks.report import CheckReport
from twins.models import ConstraintSheet, DeviceTwin

SHEET = ConstraintSheet.model_validate({
    "part_type": "stand", "device_id": "t", "orientation": {"tilt_deg": None, "face_up": "-Y"},
    "bed_mm": [180, 180, 180], "open_ports": [], "must_be_stable": False, "max_overhang_frac": 0.2,
    "objective": "min_material", "notes": "",
})


def placed_report(mesh, sheet=None, **kw):
    mesh, moved = place(mesh)
    return check_placed(mesh, moved, sheet, **kw)


def twin(name: str) -> DeviceTwin:
    return DeviceTwin(id="t", name=name, mass_g=None, body=[{"shape": "box", "size": [10, 10, 10], "at": [0, 0, 5]}])


def test_closed_box_is_one_watertight_body_with_grams_from_its_volume():
    r = placed_report(trimesh.creation.box((40, 30, 20)))
    assert r.watertight and r.is_volume and r.open_edges == 0 and r.bodies == 1 and r.degenerate_faces == 0
    assert r.volume_mm3 == pytest.approx(24000)
    assert r.grams == pytest.approx(24000 / 1000 * DENSITY_G_CM3["PLA"], abs=0.05)
    assert r.bbox_mm == [40, 30, 20] and r.fits_bed
    assert r.bed_contact_mm2 == pytest.approx(1200) and r.bed_contact_ok
    assert r.overhang_frac == 0 and not r.needs_supports
    assert r.print_ready and r.reasons == []
    # no sheet: the ConstraintSheet defaults, said so
    assert r.limits_from == "defaults" and r.bed_mm == [220, 220, 250] and r.max_overhang_frac == 0.10


def test_two_separate_boxes_are_two_bodies_and_not_ready():
    a = trimesh.creation.box((20, 20, 20))
    b = trimesh.creation.box((20, 20, 20))
    b.apply_translation((50, 0, 0))
    r = placed_report(trimesh.util.concatenate([a, b]))
    assert r.watertight and r.bodies == 2 and not r.print_ready
    assert r.reasons == ["It is 2 separate pieces, not one."]


def test_box_with_a_face_removed_is_not_watertight():
    box = trimesh.creation.box((20, 20, 20))
    top = np.flatnonzero(box.face_normals[:, 2] > 0.99)
    assert len(top) == 2
    open_box = trimesh.Trimesh(box.vertices, np.delete(box.faces, top, axis=0))
    r = placed_report(open_box)
    assert not r.watertight and r.open_edges == 4 and not r.print_ready
    assert r.reasons[0] == "The mesh isn't closed: 4 edges belong to only one face."


def test_floating_box_is_moved_onto_the_bed_and_centered_without_turning():
    box = trimesh.creation.box((30, 30, 10))
    # its bottom 3 mm above z = 0, off to one side
    box.apply_translation((100, -40, 8))
    normals = box.face_normals.copy()
    placed, moved = place(box)
    assert moved == pytest.approx([-100, 40, -3])
    assert placed.bounds[0][2] == pytest.approx(0)
    assert placed.bounds[:, :2].mean(axis=0) == pytest.approx([0, 0])
    assert np.allclose(placed.face_normals, normals)
    r = check_placed(placed, moved)
    assert r.bed_contact_mm2 == pytest.approx(900) and r.bed_contact_ok


def test_300_mm_box_does_not_fit_the_bed():
    r = placed_report(trimesh.creation.box((300, 50, 20)))
    assert not r.fits_bed and not r.print_ready
    assert r.reasons == [
        "It is 300.0 x 50.0 x 20.0 mm, but the 220.0 x 220.0 x 250.0 mm bed leaves 210.0 x 210.0 x 250.0 mm "
        "after a 5 mm margin on each side."
    ]


def test_the_margin_is_per_side_in_x_and_y_and_the_sheet_sets_the_bed():
    assert placed_report(trimesh.creation.box((210, 210, 250))).fits_bed
    assert not placed_report(trimesh.creation.box((210.5, 100, 10))).fits_bed
    r = placed_report(trimesh.creation.box((175, 100, 10)), SHEET)
    assert r.limits_from == "sheet" and r.bed_mm == [180, 180, 180] and not r.fits_bed and r.part_type == "stand"


def test_mushroom_overhangs_and_needs_supports():
    # a narrow 10 x 10 mm foot flaring out to a 60 x 60 mm cap 10 mm up: the sides lean out 68 degrees
    foot = [(x, y, 0) for x in (-5, 5) for y in (-5, 5)]
    cap = [(x, y, 10) for x in (-30, 30) for y in (-30, 30)]
    mushroom = trimesh.convex.convex_hull(np.array(foot + cap, dtype=float))
    r = placed_report(mushroom)
    assert r.watertight and r.bodies == 1
    sides = 4 * (10 + 60) / 2 * np.hypot(25, 10)
    assert r.overhang_frac == pytest.approx(sides / (sides + 3600 + 100), abs=1e-4)
    assert r.needs_supports and not r.print_ready
    # its foot is also too small for a first layer
    assert r.bed_contact_mm2 == pytest.approx(100) and r.bed_contact_mm2 < MIN_BED_CONTACT_MM2
    assert r.reasons[-1].startswith(f"{r.overhang_frac:.1%} of the surface overhangs more than 45 degrees, over the 10% limit")


def test_overhang_is_run_checks_own_function_and_limit():
    mesh = trimesh.creation.box((20, 20, 20))
    mesh.apply_translation((0, 0, 37))
    placed, moved = place(mesh)
    r = check_placed(placed, moved, SHEET)
    assert r.overhang_frac == pytest.approx(overhang_fraction(placed.vertices, placed.faces))
    assert r.max_overhang_frac == SHEET.max_overhang_frac


def test_grams_agree_with_the_checkers_estimate_from_a_file(tmp_path):
    path = tmp_path / "part.stl"
    trimesh.creation.box((40, 30, 20)).export(str(path))
    near = CheckReport(params={}, valid_solid=True, passed=True, grams_est=30.2, overhang_frac=0.0)
    r = print_report(path, SHEET, report=near, design_id="d1", sheet_from="fit task x")
    assert r.stl == "part.stl" and r.design_id == "d1" and r.sheet_from == "fit task x"
    assert r.grams_est == 30.2 and r.grams_agree and r.overhang_frac_check == 0.0
    far = CheckReport(params={}, valid_solid=True, passed=True, grams_est=40.0)
    assert print_report(path, SHEET, report=far).grams_agree is False
    assert print_report(path).grams_est is None and print_report(path).grams_agree is None


def test_an_estimated_twin_is_not_a_placeholder_and_print_ready_stays_as_computed():
    box = trimesh.creation.box((40, 30, 20))
    estimated = placed_report(box, twin=twin("ASUS ZenScreen MB169CK (spec size; USB-C position estimated, not measured)"))
    measured = placed_report(box, twin=twin("ASUS ZenScreen MB169CK"))
    assert estimated.twin_accuracy == "estimated" and estimated.placeholder_twin is False
    assert measured.twin_accuracy == "measured" and estimated.print_ready == measured.print_ready
    assert placed_report(box, twin=twin("Screen PLACEHOLDER (not measured)")).twin_accuracy == "placeholder"
    assert placed_report(box).twin_accuracy is None


def test_twin_placeholder_flag_and_unknown_material():
    assert placed_report(trimesh.creation.box((10, 10, 10)), twin=twin("Screen PLACEHOLDER (not measured)")).placeholder_twin
    real = placed_report(trimesh.creation.box((10, 10, 10)), twin=twin("ASUS ZenScreen MB169CK"))
    assert real.placeholder_twin is False and real.twin_name == "ASUS ZenScreen MB169CK"
    assert placed_report(trimesh.creation.box((10, 10, 10))).placeholder_twin is None
    with pytest.raises(ValueError, match="unknown material"):
        placed_report(trimesh.creation.box((10, 10, 10)), material="unobtainium")
