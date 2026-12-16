import math

import pytest

from checks.geometry import FaceContact, compile_part, face_contacts, place
from checks.run_checks import run_checks
from grammar.schema import DesignTemplate
from search.fitness import HARD_CHECKS, first_failure
from twins.models import ConstraintSheet, DeviceTwin

# a thin screen: 200 wide, 10 thick, 150 tall
SCREEN = DeviceTwin.model_validate(
    {"id": "test_screen", "name": "test screen", "mass_g": None, "body": [{"shape": "box", "size": [200, 10, 150], "at": [0, 0, 75]}]}
)
SHEET = ConstraintSheet(
    part_type="stand",
    device_id="test_screen",
    orientation={"tilt_deg": None, "face_up": "-Y"},
    open_ports=[],
    must_be_stable=False,
    objective="min_material",
    notes="",
)
LEAN = 20
# leaning back 20 deg, the back-bottom edge drops 5 * sin(20) below where the bottom face was
EDGE_DROP = 5 * math.sin(math.radians(LEAN))


def box(id_: str, size, at) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": True}


def template(ops: list[dict], pose_at, rotate=(0, 0, 0)) -> DesignTemplate:
    return DesignTemplate.model_validate(
        {
            "strategy": "test",
            "params": [{"name": "wall", "min": 2, "max": 6, "default": 4, "unit": "mm"}],
            "device_pose": {"at": list(pose_at), "rotate_deg": list(rotate)},
            "ops": ops,
            "output": ops[-1]["id"],
        }
    )


def leaning_with(ops: list[dict]) -> DesignTemplate:
    # parts drawn around the upright device, then turned and lifted exactly like the device
    turned = [
        *ops,
        {"op": "rotate", "id": "turned", "target": ops[-1]["id"], "axis": "X", "deg": -LEAN},
        {"op": "translate", "id": "lifted", "target": "turned", "vector": [0, 0, 20]},
    ]
    return template(turned, (0, 0, 20), (-LEAN, 0, 0))


def contacts(t: DesignTemplate) -> dict[str, FaceContact]:
    part, error = compile_part(t, {}, SCREEN, SHEET)
    assert part is not None, error
    return {c.face: c for c in face_contacts(part, place(t, {}, SCREEN, SHEET.clearance_mm))}


# under the upright device: the base touches the bottom face (and reaches under the rest so the two
# fuse into one solid), the rest stands against the back face
BASE = box("base", [200, 14, 4], [0, 2, -2])


def with_rest(width: float, height: float) -> list[dict]:
    rest = box("rest", [width, 4, height], [0, 7, height / 2])
    return [BASE, rest, {"op": "union", "id": "cradle", "a": "base", "b": "rest"}]


def test_flat_plate_under_a_leaning_device_fails_retained():
    # the plate's top is where the device's lowest edge rests
    plate = template([box("plate", [220, 120, 5], [0, 0, 2.5])], (0, 0, 5 + EDGE_DROP + 0.01), (-LEAN, 0, 0))
    faces = contacts(plate)
    # leaning back, both the bottom and the back point down; the plate only meets a sliver of the back
    # right at its lowest edge
    assert set(faces) == {"-Z", "+Y"}
    back = faces["+Y"]
    assert back.area_mm2 < 300 and back.top_mm < 2


def test_cradle_with_a_back_rest_passes_retained():
    cradle = leaning_with(with_rest(200, 60))
    faces = contacts(cradle)
    assert faces["-Z"].area_mm2 / faces["-Z"].face_area_mm2 == pytest.approx(1.0, rel=0.01)
    # 200 x 60 of the back, reaching 60 mm up the device
    assert faces["+Y"].area_mm2 == pytest.approx(12000, rel=0.01)
    assert faces["+Y"].top_mm == pytest.approx(60, abs=0.05)
    r = run_checks(cradle, {}, SCREEN, SHEET)
    assert r.supported and r.retained, r.reasons


def test_upright_device_on_a_flat_plate_needs_only_its_bottom():
    plate = template([box("plate", [220, 30, 5], [0, 0, 2.5])], (0, 0, 5))
    assert list(contacts(plate)) == ["-Z"]
    r = run_checks(plate, {}, SCREEN, SHEET)
    assert r.supported and r.retained, r.reasons


def test_wedge_without_a_back_rest_fails_with_the_numbers():
    # the bottom rests fully on a wedge, so supported passes; nothing holds the back
    r = run_checks(leaning_with([BASE]), {}, SCREEN, SHEET)
    assert r.supported is True and r.retained is False and not r.passed
    assert r.reasons == ["back (+Y) face: 0 mm2 contact, top of contact 0 mm up; need 300 mm2 and 20 mm"]
    # checks after it never ran
    assert r.ports_blocked is None
    ff = first_failure(r)
    # 100% short on area plus 100% short on height
    assert (ff.check, ff.index, ff.violation) == ("retained", HARD_CHECKS.index("retained"), pytest.approx(200))


def test_short_lip_fails_on_height():
    # plenty of area, but it only reaches 8 mm up the back
    r = run_checks(leaning_with(with_rest(200, 8)), {}, SCREEN, SHEET)
    assert r.retained is False
    assert r.reasons == ["back (+Y) face: 1600 mm2 contact, top of contact 8 mm up; need 300 mm2 and 20 mm"]
    assert first_failure(r).violation == pytest.approx(100 * (1 - 8 / 20))


def test_narrow_post_fails_on_area():
    # tall enough, but 4 x 60 = 240 mm2 of contact
    r = run_checks(leaning_with(with_rest(4, 60)), {}, SCREEN, SHEET)
    assert r.retained is False
    assert r.reasons == ["back (+Y) face: 240 mm2 contact, top of contact 60 mm up; need 300 mm2 and 20 mm"]
    assert first_failure(r).violation == pytest.approx(100 * (1 - 240 / 300))


def test_orientation_runs_before_retained():
    # wrong angle: orientation fails first, so retained never runs
    sheet = ConstraintSheet.model_validate({**SHEET.model_dump(), "orientation": {"tilt_deg": 90, "face_up": "-Y"}})
    r = run_checks(leaning_with([BASE]), {}, SCREEN, sheet)
    assert r.tilt_deg == pytest.approx(70) and r.retained is None
    assert first_failure(r).check == "orientation"


def test_retained_only_runs_for_stands_and_mounts():
    r = run_checks(leaning_with([BASE]), {}, SCREEN, SHEET.model_copy(update={"part_type": "bracket"}))
    assert r.retained is None and r.supported is None
