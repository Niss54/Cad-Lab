import json
from pathlib import Path

import pytest

from checks.pool import make_pool
from checks.run_checks import run_checks
from grammar.compile import compile_template
from grammar.patch import apply_patch
from grammar.schema import DesignTemplate
from search.diagnose import (
    REST_GAP_MM,
    bridge_fix,
    bridge_plan,
    pose_fix,
    pose_plan,
    seat_fix,
    seat_plan,
    seat_recommendation,
)
from search.fitness import first_failure
from search.loop import _centered
from search.sweep import sweep
from twins.models import ConstraintSheet, load_twin

ROOT = Path(__file__).resolve().parents[1]
# a plain 150 x 150 x 51 box; stability needs a mass
GX10 = load_twin("gx10").model_copy(update={"mass_g": 1200.0})
SHEET = ConstraintSheet(
    part_type="stand", device_id="gx10", orientation={"tilt_deg": None, "face_up": "+Z"}, open_ports=[],
    must_be_stable=False, objective="min_material", notes="", max_overhang_frac=1.0,
)


def plate(device_z, plate_x: float = 0) -> DesignTemplate:
    # a 200 x 200 plate $t thick (top at z = $t) under the device, whose bottom face sits at device_z
    return DesignTemplate.model_validate({
        "strategy": "plate",
        "params": [{"name": "t", "min": 4, "max": 8, "default": 5, "unit": "mm"}],
        "device_pose": {"at": [0, 0, device_z], "rotate_deg": [0, 0, 0]},
        "ops": [{"op": "box", "id": "plate", "size": [200, 200, "$t"], "at": [plate_x, 0, "$t / 2"], "centered": True}],
        "output": "plate",
    })


def checked(template: DesignTemplate, params: dict | None = None):
    return run_checks(template, params or {}, GX10, SHEET)


def test_a_floating_device_is_lowered_onto_the_part():
    floating = plate(8)
    assert checked(floating).supported is False
    seat = seat_plan(floating, {}, GX10, SHEET)
    assert seat.dz == pytest.approx(-3, abs=0.1) and "floats 3.00 mm" in seat.note
    seated = apply_patch(floating, seat.change)
    assert seated.device_pose.at[2] == pytest.approx(5 + REST_GAP_MM) and seated.device_pose.rotate_deg == [0, 0, 0]
    report = checked(seated)
    assert report.collision_mm3 == 0 and report.supported and report.passed


def test_a_sunk_device_is_lifted_by_the_overlap_not_its_height():
    sunk = plate(0)
    assert checked(sunk).collision_mm3 == pytest.approx(150 * 150 * 5, rel=1e-3)
    seat = seat_plan(sunk, {}, GX10, SHEET)
    assert seat.dz == pytest.approx(5, abs=0.1) and "5.00 mm into the part" in seat.note
    report = checked(apply_patch(sunk, seat.change))
    assert report.collision_mm3 <= 1 and report.supported


def test_an_expression_stays_an_expression_and_still_follows_its_params():
    floating = plate("$t + 3")
    change = seat_fix(floating, {}, GX10, SHEET)
    seated = apply_patch(floating, change)
    assert seated.device_pose.at[2] == "$t + 3 - 2.95"
    # a thicker plate moves the device with it
    for t in (4, 8):
        report = checked(seated, {"t": t})
        assert report.supported and report.collision_mm3 <= 1


def test_no_part_under_the_footprint_gives_no_seat():
    # the plate sits beside the device, not under it
    beside = plate(8, plate_x=200)
    seat = seat_plan(beside, {}, GX10, SHEET)
    assert seat.change is None and seat.note == "no part surface under the device footprint"
    assert seat_recommendation(seat, "supported") is None and seat_fix(beside, {}, GX10, SHEET) is None


def test_a_device_already_resting_needs_no_seat():
    seat = seat_plan(plate(5.02), {}, GX10, SHEET)
    assert seat.change is None and seat.note.startswith("already resting on the part")


def test_seat_recommendation_is_an_ordinary_fix():
    seat = seat_plan(plate(8), {}, GX10, SHEET)
    rec = seat_recommendation(seat, "supported")
    assert rec.kind == "fix" and rec.evidence == "check:supported" and rec.change.action == "set_pose"
    assert rec.issue.startswith("Measured along Z: the device floats 3.00 mm above the part")


@pytest.fixture(scope="module")
def pool():
    p = make_pool(2)
    yield p
    p.shutdown(wait=True)


def test_the_rotated_failed_collision_design_at_its_best_sample(pool, capsys):
    # the real Qwen design: turned 90 deg about Y and centered on its base plate, which cuts through its middle
    template = DesignTemplate.model_validate_json(
        (ROOT / "grammar" / "examples" / "review" / "failed_collision.json").read_text(encoding="utf-8"))
    task = json.loads((ROOT / "eval" / "fit_tasks" / "04_gx10_vertical.json").read_text(encoding="utf-8"))
    sheet = ConstraintSheet.model_validate(task["sheet"])
    twin = load_twin("gx10")
    base = sweep(template, twin, sheet, pool, k=64, seed=0)
    current = _centered(template, base.best_params)
    before = run_checks(current, {}, twin, sheet)
    seat = seat_plan(current, {}, twin, sheet)
    seated = apply_patch(current, seat.change)
    after = run_checks(seated, {}, twin, sheet)
    # the gx10 twin has no mass yet, so 'stable' weighs the part only; with a 1.2 kg device too
    heavy = run_checks(seated, {}, GX10, sheet)
    keys = ("collision_mm3", "supported", "tilt_deg", "retained", "ports_blocked", "stable", "overhang_frac", "passed")
    with capsys.disabled():
        print(f"\nfailed_collision at its best sample: collision {before.collision_mm3:,.0f} mm3; seat dz {seat.dz:+.2f} mm "
              f"({seat.note})")
        for name, r in (("after the seat", after), ("with a 1.2 kg device", heavy)):
            print(f"  {name}: " + ", ".join(f"{k} {getattr(r, k)}" for k in keys) + f"; {first_failure(r).check}; {r.reasons}")
    # lifted by the overlap's height under the footprint (the device's half-width, 75 mm, minus how high it
    # already sat), not by its full 150 mm
    assert 60 < seat.dz < 80
    # with the support face following the pose, seating it is all this design needed
    assert after.passed and after.collision_mm3 <= 1 and after.reasons[0] == "support face: +X (device turned 90 deg)"


def two_boxes(b_at: list, device_at: list) -> DesignTemplate:
    # two 40 x 40 x 10 boxes; a sits at x -42..-2, b wherever b_at puts its center
    return DesignTemplate.model_validate({
        "strategy": "two boxes",
        "params": [{"name": "h", "min": 9, "max": 11, "default": 10, "unit": "mm"}],
        "device_pose": {"at": device_at, "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "a", "size": [40, 40, "$h"], "at": [-22, 0, 5], "centered": True},
            {"op": "box", "id": "b", "size": [40, 40, "$h"], "at": b_at, "centered": True},
            {"op": "union", "id": "both", "a": "a", "b": "b"},
        ],
        "output": "both",
    })


def test_two_boxes_4_mm_apart_are_bridged_into_one_solid():
    # the device stands well clear, above them
    apart = two_boxes([22, 0, 5], [0, 0, 100])
    assert compile_template(apart, {}, GX10, 0.3).error.endswith("got 2 solids")
    bridge = bridge_plan(apart, {}, GX10, SHEET)
    assert bridge.note.startswith("2 pieces; the closest two are 4.0 mm apart (4.0 along X): a 6 x 40 x 10 mm box at (0, 0, 5)")
    # 1 mm into each box, across their whole shared 40 x 10 face
    bridged = apply_patch(apart, bridge.change)
    assert [op.id for op in bridged.ops][-2:] == ["bridge", "bridged"] and bridged.output == "bridged"
    assert compile_template(bridged, {}, GX10, 0.3).solid is not None
    assert checked(bridged).valid_solid
    assert bridge_fix(apart, {}, GX10, SHEET) == bridge.change


def test_pieces_that_share_no_extent_get_no_bridge():
    # b is 4 mm past a along X but 10 mm past it along Y: a bridge along Y would need shared X, and there is none
    beside = two_boxes([22, 50, 5], [0, 0, 100])
    bridge = bridge_plan(beside, {}, GX10, SHEET)
    assert bridge.change is None and "share no extent along X" in bridge.note


def test_a_bridge_through_the_device_is_refused():
    # the device sits right over the gap, down to z = 0
    blocked = two_boxes([22, 0, 5], [0, 0, 0])
    bridge = bridge_plan(blocked, {}, GX10, SHEET)
    assert bridge.change is None and "into the device" in bridge.note


def asks_tilt(deg: float) -> ConstraintSheet:
    return SHEET.model_copy(update={"orientation": SHEET.orientation.model_copy(update={"tilt_deg": deg})})


def ramp(device_z, turns: list | None = None) -> DesignTemplate:
    # a 200 x 200 slab leaning back 20 deg, its top face through the origin; the device's bottom face center at device_z
    return DesignTemplate.model_validate({
        "strategy": "ramp",
        "params": [{"name": "t", "min": 8, "max": 12, "default": 10, "unit": "mm"}],
        "device_pose": {"at": [0, 0, device_z], "rotate_deg": turns or [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "slab", "size": [200, 200, "$t"], "at": [0, 0, "0 - $t / 2"], "centered": True},
            {"op": "rotate", "id": "ramp", "target": "slab", "axis": "X", "deg": -20},
        ],
        "output": "ramp",
    })


def test_an_upright_device_is_turned_to_the_asked_tilt_and_seated():
    sheet = asks_tilt(70)
    upright = ramp("$t + 30")
    pose = pose_plan(upright, {}, GX10, sheet)
    assert pose.tilt_before == pytest.approx(90) and pose.tilt_after == pytest.approx(70, abs=0.5)
    assert "turn about X from 0 to -20 deg" in pose.note and "floats" in pose.note
    fixed = apply_patch(upright, pose.change)
    # one turn changed, the others kept; z is still an expression
    assert fixed.device_pose.rotate_deg == [-20, 0, 0]
    assert isinstance(fixed.device_pose.at[2], str) and fixed.device_pose.at[2].startswith("$t + 30 - ")
    report = run_checks(fixed, {}, GX10, sheet)
    assert report.tilt_deg == pytest.approx(70, abs=0.5)
    assert report.supported and report.collision_mm3 <= 1


def test_a_device_at_the_asked_tilt_gets_no_pose_fix():
    leaning = ramp(40, [-20, 0, 0])
    pose = pose_plan(leaning, {}, GX10, asks_tilt(70))
    assert pose.change is None and "within 3" in pose.note
    assert pose_fix(leaning, {}, GX10, asks_tilt(70)) is None
    # 2 deg off is inside the check's own tolerance
    assert pose_fix(leaning, {}, GX10, asks_tilt(72)) is None
    # and a sheet that asks no tilt has nothing to fix
    assert pose_fix(ramp(40), {}, GX10, SHEET) is None


def test_a_tilt_one_turn_cant_reach_gets_no_pose_fix():
    # with 60 deg about both X and Y, neither turn alone can bring the height axis up to 70 deg
    pose = pose_plan(ramp(40, [60, 60, 0]), {}, GX10, asks_tilt(70))
    assert pose.change is None and "can't reach" in pose.note


def test_the_pose_fix_keeps_the_other_turns_and_follows_face_up():
    # the turn about Z never changes the tilt, so it stays; +Y up asks for +90 about X, not -90
    sheet = SHEET.model_copy(update={"orientation": SHEET.orientation.model_copy(update={"tilt_deg": 0.0, "face_up": "+Y"})})
    flat = plate(200)
    flat = apply_patch(flat, {"action": "set_pose", "device_pose": {"at": [0, 0, 200], "rotate_deg": [0, 0, 30]}})
    pose = pose_plan(flat, {}, GX10, sheet)
    fixed = apply_patch(flat, pose.change)
    assert fixed.device_pose.rotate_deg == [90, 0, 30] and pose.tilt_after == pytest.approx(0, abs=0.5)
    assert run_checks(fixed, {}, GX10, sheet).collision_mm3 <= 1


def test_a_pose_fix_that_would_leave_a_collision_is_refused():
    # a roof over the device: leaning back 20 deg lifts its top edge into the roof, and no move along Z clears that
    boxed = DesignTemplate.model_validate({
        "strategy": "roofed",
        "params": [{"name": "t", "min": 4, "max": 6, "default": 5, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 0.05], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "floor", "size": [220, 200, "$t"], "at": [0, 0, "0 - $t / 2"], "centered": True},
            {"op": "box", "id": "roof", "size": [220, 200, 10], "at": [0, 0, 65], "centered": True},
            {"op": "box", "id": "post", "size": [10, 200, 80], "at": [105, 0, 30], "centered": True},
            {"op": "union", "id": "frame", "a": "floor", "b": "post"},
            {"op": "union", "id": "part", "a": "frame", "b": "roof"},
        ],
        "output": "part",
    })
    pose = pose_plan(boxed, {}, GX10, asks_tilt(70))
    assert pose.change is None and "can't clear" in pose.note


def test_the_real_failed_valid_solid_design(pool, capsys):
    # live run run_fc6d28c6, designer d02, iteration 0, a ZenScreen stand: "got 2 solids"
    template = DesignTemplate.model_validate_json(
        (ROOT / "grammar" / "examples" / "review" / "failed_valid_solid.json").read_text(encoding="utf-8"))
    task = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))
    sheet = ConstraintSheet.model_validate(task["sheet"])
    twin = load_twin("zenscreen")
    base = sweep(template, twin, sheet, pool, k=64, seed=0)
    current = _centered(template, base.best_params)
    bridge = bridge_plan(current, {}, twin, sheet)
    after = run_checks(apply_patch(current, bridge.change), {}, twin, sheet) if bridge.change else None
    with capsys.disabled():
        print(f"\nfailed_valid_solid at its best sample: {first_failure(base.best_report).reason[:140]}")
        print(f"  bridge: {bridge.note}")
        if after is not None:
            nxt = first_failure(after)
            print(f"  after: valid_solid {after.valid_solid}, next: {nxt.check}: {nxt.reason[:160]}")
    assert bridge.note
