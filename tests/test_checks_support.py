import json
from pathlib import Path

import pytest

from checks.geometry import place, support_contact
from checks.run_checks import run_checks
from checks.support import posed_normals, resting_face
from grammar.compile import compile_template
from grammar.schema import DesignTemplate
from search.fitness import first_failure
from twins.models import ConstraintSheet, DeviceTwin, load_twin

ROOT = Path(__file__).resolve().parents[1]
# a plain 150 x 150 x 51 box; stability needs a mass
GX10 = load_twin("gx10").model_copy(update={"mass_g": 1200.0})
FLAT = ConstraintSheet(
    part_type="stand", device_id="gx10", orientation={"tilt_deg": None, "face_up": "+Z"}, open_ports=[],
    must_be_stable=True, objective="min_material", notes="", max_overhang_frac=1.0,
)


def on_plate(at, turn) -> DesignTemplate:
    # a 200 x 200 x 5 plate (top at z = 5) and the device posed by at / turn
    return DesignTemplate.model_validate({
        "strategy": "plate",
        "params": [{"name": "t", "min": 4, "max": 6, "default": 5, "unit": "mm"}],
        "device_pose": {"at": at, "rotate_deg": turn},
        "ops": [{"op": "box", "id": "plate", "size": [200, 200, "$t"], "at": [0, 0, "$t / 2"], "centered": True}],
        "output": "plate",
    })


def contact(template: DesignTemplate, face: str | None = None) -> tuple[float, float]:
    part = compile_template(template, {}, GX10, FLAT.clearance_mm).solid
    placed = place(template, {}, GX10, FLAT.clearance_mm)
    return support_contact(part, placed.faces[face][0] if face else placed.support)


def test_an_upright_box_on_a_plate_is_judged_as_before():
    upright = on_plate([0, 0, 5], [0, 0, 0])
    placed = place(upright, {}, GX10, FLAT.clearance_mm)
    assert (placed.support_face, placed.support_note) == ("-Z", "")
    # the numbers main (d0fe4c0) gave: the whole 150 x 150 bottom face touches, and everything passes
    assert contact(upright) == pytest.approx((22500, 22500))
    report = run_checks(upright, {}, GX10, FLAT)
    assert report.passed and report.supported and report.retained and report.reasons == []


@pytest.mark.parametrize("x, turn, face", [(-25.5, 90, "+X"), (25.5, -90, "-X")])
def test_a_box_turned_90_deg_rests_on_the_side_face_now_facing_down(x, turn, face):
    turned = on_plate([x, 0, 80], [0, turn, 0])
    note = f"support face: {face} (device turned 90 deg)"
    assert place(turned, {}, GX10, FLAT.clearance_mm).support_note == note
    # the old rule measured the twin's own -Z face, which now stands upright beside the plate: main failed this
    # with "not supported: contact 0 mm2 = 0.0% of the -Z face (need 15%)"
    assert contact(turned, "-Z")[0] == 0
    # the face it rests on: 150 x 51 mm, all of it on the plate
    assert contact(turned) == pytest.approx((7650, 7650))
    report = run_checks(turned, {}, GX10, FLAT)
    assert report.passed and report.supported and report.retained and report.reasons == [note]
    assert first_failure(report).check == "passed"


def test_a_turned_box_floating_3_mm_fails_and_names_the_face():
    report = run_checks(on_plate([-25.5, 0, 83], [0, 90, 0]), {}, GX10, FLAT)
    assert not report.supported and report.reasons == [
        "support face: +X (device turned 90 deg)", "not supported: contact 0 mm2 = 0.0% of the +X face (need 15%)"]
    # the note isn't a failure reason, so the miss is read from the real one
    ff = first_failure(report)
    assert ff.check == "supported" and ff.violation == 15 and ff.reason.startswith("not supported")


def test_the_declared_face_is_kept_within_30_deg_of_down():
    assert resting_face("-Z", (0, 0, 0)) == ("-Z", "")
    assert resting_face("-Z", (20, 0, 0)) == ("-Z", "")
    assert resting_face("-Z", (0, -29, 0)) == ("-Z", "")
    # past 30 deg the face pointing most nearly down takes over
    assert resting_face("-Z", (0, 60, 0)) == ("+X", "support face: +X (device turned 60 deg)")
    assert resting_face("-Z", (-90, 0, 0)) == ("+Y", "support face: +Y (device turned 90 deg)")
    assert resting_face("-Y", (90, 0, 0)) == ("-Y", "")


def test_posed_normals_turn_in_place_twins_order():
    # the marker cubes place() poses through place_twin give each face's real normal after the pose
    template = on_plate([0, 0, 120], [30, 50, 70])
    placed = place(template, {}, GX10, FLAT.clearance_mm)
    normals = posed_normals((30, 50, 70))
    for face, (_, normal) in placed.faces.items():
        assert normal == pytest.approx(normals[face], abs=1e-6)


def test_the_tilted_zenscreen_stand_gets_exactly_the_reports_it_got_before():
    # main's own reports for 33 swept samples of the 70 deg cradle, before this fix
    stored = json.loads((ROOT / "tests" / "data" / "zenscreen_cradle_reports_d0fe4c0.json").read_text(encoding="utf-8"))
    template = DesignTemplate.model_validate_json(
        (ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json").read_text(encoding="utf-8"))
    task = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))
    sheet = ConstraintSheet.model_validate(task["sheet"])
    # the twin those reports were made with (the placeholder ZenScreen of that commit), kept with them so the
    # comparison stays exact when twins/library/zenscreen.json gets the real measurements
    twin = DeviceTwin.model_validate_json(
        (ROOT / "tests" / "data" / "zenscreen_placeholder_twin.json").read_text(encoding="utf-8"))
    samples = stored["samples"]
    assert len(samples) == 33 and sum(s["report"]["passed"] for s in samples) == 3
    for s in samples:
        report = run_checks(template, s["params"], twin, sheet).model_dump(mode="json", exclude={"design_id", "sample_id"})
        assert report == s["report"]
