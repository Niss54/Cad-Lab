import pytest

pytest.importorskip("cadquery")

from checks.report import CheckReport, size_tolerance  # noqa: E402
from checks.run_checks import run_checks  # noqa: E402
from checks.sizes import match_sizes, sizes_reason  # noqa: E402
from grammar.compile import compile_template  # noqa: E402
from grammar.schema import DesignTemplate  # noqa: E402
from search.fitness import HARD_CHECKS, first_failure  # noqa: E402
from twins.models import NO_DEVICE, ConstraintSheet, StatedSize, load_twin  # noqa: E402

NONE = {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]}


def build(ops: list[dict], output: str):
    t = DesignTemplate.model_validate({"strategy": "test", "params": [{"name": "p", "min": 1, "max": 2, "default": 1, "unit": "mm"}],
                                       "device_pose": NONE, "ops": ops, "output": output})
    r = compile_template(t, {}, None, 0.3)
    assert r.error is None, r.error
    return t, r.solid


def box(id_: str, size: list, at: list) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": True}


def sized(what: str, mm: float, kind: str) -> StatedSize:
    return StatedSize(what=what, mm=mm, kind=kind)


def by_what(matches) -> dict:
    return {m.what: m for m in matches}


def test_tolerance_is_2_mm_or_3_percent():
    assert size_tolerance(10) == 2 and size_tolerance(100) == 3 and size_tolerance(200) == pytest.approx(6)


def test_overall_sizes_match_the_box_in_any_order():
    _, solid = build([box("b", [80, 60, 40], [0, 0, 20])], "b")
    got = by_what(match_sizes(solid, [sized("height", 40, "overall"), sized("length", 81.5, "overall"),
                                     sized("width", 60, "overall")], None))
    assert all(m.ok for m in got.values()) and got["height"].feature == "outer size Z" and got["length"].got_mm == 80
    off = match_sizes(solid, [sized("height", 30, "overall")], None)[0]
    assert not off.ok and off.got_mm == 40 and "off by 10.0 mm" in sizes_reason([off])


def test_a_round_hole_matches_its_diameter_and_a_fillet_is_no_hole():
    fillet = {"op": "fillet", "id": "f", "target": "plate", "selector": "|Z", "radius": 2}
    hole = {"op": "hole", "id": "h", "target": "f", "at": [0, 0, 2.5], "radius": 8, "depth": 10, "axis": "Z"}
    _, solid = build([box("plate", [60, 60, 5], [0, 0, 2.5]), fillet, hole], "h")
    m = match_sizes(solid, [sized("hole", 16, "hole")], None)[0]
    assert m.ok and m.got_mm == pytest.approx(16) and m.feature == "round hole or opening"
    # the plate's rounded corners are quarter turns: never a 4 mm hole
    m = match_sizes(solid, [sized("small hole", 4, "hole")], None)[0]
    assert not m.ok and m.got_mm == pytest.approx(16)


def test_a_gap_between_two_walls_is_an_opening_and_each_wall_has_its_thickness():
    # a U: two 3 mm walls 20 mm apart on a 4 mm floor
    ops = [box("floor", [26, 40, 4], [0, 0, 2]), box("left", [3, 40, 30], [-11.5, 0, 15]),
           box("right", [3, 40, 30], [11.5, 0, 15]), {"op": "union", "id": "lf", "a": "floor", "b": "left"},
           {"op": "union", "id": "u", "a": "lf", "b": "right"}]
    _, solid = build(ops, "u")
    got = by_what(match_sizes(solid, [sized("door", 20, "opening"), sized("wall", 3, "wall"),
                                     sized("slot depth", 26, "depth")], None))
    assert got["door"].ok and got["door"].got_mm == pytest.approx(20) and got["door"].feature.startswith("gap")
    assert got["wall"].ok and got["wall"].got_mm == pytest.approx(3)
    assert got["slot depth"].ok and got["slot depth"].got_mm == pytest.approx(26)
    # the full width across the hollow middle is not a wall: the middle is empty
    m = match_sizes(solid, [sized("wall", 26, "wall")], None)[0]
    assert not m.ok


def test_a_cup_has_its_inner_diameter_depth_and_round_wall():
    cup = [{"op": "cylinder", "id": "body", "radius": 30, "height": 80, "axis": "Z", "at": [0, 0, 40]},
           {"op": "shell", "id": "cup", "target": "body", "selector": ">Z", "thickness": 3}]
    _, solid = build(cup, "cup")
    got = by_what(match_sizes(solid, [sized("inside", 54, "opening"), sized("depth", 77, "depth"),
                                     sized("wall", 3, "wall"), sized("across", 60, "overall")], None))
    assert all(m.ok for m in got.values()), got


def test_hole_spacing_is_measured_between_centers():
    ops = [box("plate", [100, 30, 4], [0, 0, 2]),
           {"op": "hole_pattern", "id": "holes", "target": "plate", "radius": 2, "depth": 10, "axis": "Z", "count": 2,
            "at": [-25, 0, 2], "pattern": {"kind": "linear", "step": [50, 0, 0]}}]
    _, solid = build(ops, "holes")
    m = match_sizes(solid, [sized("hole spacing", 50, "spacing")], None)[0]
    assert m.ok and m.got_mm == pytest.approx(50)


def test_a_feature_kind_the_part_lacks_fails_with_no_number():
    _, solid = build([box("b", [40, 40, 10], [0, 0, 5])], "b")
    m = match_sizes(solid, [sized("hole", 8, "hole")], None)[0]
    assert not m.ok and m.got_mm is None and m.feature.startswith("no ")


def test_device_sizes_are_matched_on_the_twin():
    gx10 = load_twin("gx10")
    _, solid = build([box("b", [40, 40, 10], [0, 0, 5])], "b")
    got = match_sizes(solid, [sized("width", 150, "device"), sized("height", 51, "device")], gx10)
    assert all(m.ok and m.feature == "the device twin" for m in got)
    assert not match_sizes(solid, [sized("width", 120, "device")], gx10)[0].ok


def sheet(sizes) -> ConstraintSheet:
    return ConstraintSheet(part_type="object", device_id=NO_DEVICE, orientation={"tilt_deg": None, "face_up": "+Z"},
                           open_ports=[], must_be_stable=True, objective="min_material", notes="a block",
                           sizes=sizes, max_overhang_frac=1.0)


def test_run_checks_stops_at_sizes_and_the_ranking_knows_the_step():
    t, _ = build([box("b", [80, 60, 40], [0, 0, 20])], "b")
    good = run_checks(t, {}, None, sheet([sized("height", 40, "overall")]))
    assert good.passed and good.sizes_ok() is True and good.model_dump()["sizes_match"][0]["ok"] is True
    bad = run_checks(t, {}, None, sheet([sized("height", 25, "overall")]))
    assert not bad.passed and bad.sizes_ok() is False and bad.stable is None
    assert bad.reasons[-1].startswith("sizes: height 25 mm asked, closest outer size")
    ff = first_failure(bad)
    assert (ff.check, ff.index) == ("sizes", HARD_CHECKS.index("sizes")) and ff.violation == pytest.approx(40 - 25 - 2)
    # nothing asked: not applicable, and the report is written exactly as before the field existed
    plain = run_checks(t, {}, None, sheet(None))
    assert plain.passed and plain.sizes_match is None and "sizes_match" not in plain.model_dump_json()
    assert CheckReport.model_validate_json(bad.model_dump_json()) == bad
