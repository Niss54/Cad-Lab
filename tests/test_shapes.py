import itertools
import json
import math
from pathlib import Path

import pytest

# the whole file builds geometry; machines without CadQuery skip it
cq = pytest.importorskip("cadquery")

from pydantic import ValidationError  # noqa: E402

from agents import load_prompt  # noqa: E402
from grammar.compile import CompileResult, compile_template  # noqa: E402
from grammar.fixup import tidy_template  # noqa: E402
from grammar.patch import PatchError, apply_patch  # noqa: E402
from grammar.schema import MAX_HOLES, DesignTemplate, design_template_json_schema  # noqa: E402
from twins.models import load_twin  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "grammar" / "examples"
NAMES = ("cup", "vase", "knob", "box_with_lid")
CLEAR = 0.3
WALL = [{"name": "wall", "min": 1, "max": 10, "default": 3, "unit": "mm"}]
IDENTITY = {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]}
SQUARE = [[0, 0], [10, 0], [10, 20], [0, 20]]


def example(name: str) -> DesignTemplate:
    return DesignTemplate.model_validate(json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8")))


def make(ops: list[dict]) -> DesignTemplate:
    return DesignTemplate.model_validate(
        {"strategy": "test", "params": WALL, "device_pose": IDENTITY, "ops": ops, "output": ops[-1]["id"]}
    )


def build(ops: list[dict], params: dict | None = None) -> CompileResult:
    # the gx10 twin only stands in: none of these parts hold a device
    return compile_template(make(ops), params or {}, load_twin("gx10"), CLEAR)


def solid(ops: list[dict], **kw):
    r = build(ops, **kw)
    assert r.error is None, r.error
    assert r.solid is not None and r.solid.isValid() and len(r.solid.Solids()) == 1
    return r.solid


def part(name: str, params: dict | None = None):
    r = compile_template(example(name), params or {}, load_twin("gx10"), CLEAR)
    assert r.error is None, r.error
    assert r.notes == []
    assert r.solid.isValid() and len(r.solid.Solids()) == 1
    return r.solid


def bounds(shape) -> tuple[tuple[float, ...], tuple[float, ...]]:
    bb = shape.BoundingBox()
    return (
        tuple(round(v, 3) for v in (bb.xmin, bb.ymin, bb.zmin)),
        tuple(round(v, 3) for v in (bb.xmax, bb.ymax, bb.zmax)),
    )


def inside(shape, x: float, y: float, z: float) -> bool:
    return shape.isInside(cq.Vector(x, y, z))


def frustum(r1: float, r2: float, h: float) -> float:
    return math.pi * h / 3 * (r1 * r1 + r1 * r2 + r2 * r2)


def box_dict(id_: str, size, at) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": True}


def revolve(points, axis: str = "Z", at=(0, 0, 0), **more) -> dict:
    return {"op": "revolve", "id": "r", "axis": axis, "points": points, "at": list(at), **more}


def loft(bottom: dict, top: dict, plane: str = "XY", height=25, at=(0, 0, 0)) -> dict:
    return {"op": "loft", "id": "l", "plane": plane, "bottom": bottom, "top": top, "height": height, "at": list(at)}


def circle(radius) -> dict:
    return {"shape": "circle", "radius": radius}


def rect(u, v) -> dict:
    return {"shape": "rect", "size": [u, v]}


def polygon(points) -> dict:
    return {"shape": "polygon", "points": points}


def holes(pattern: dict, count: int = 4, **more) -> dict:
    op = {"op": "hole_pattern", "id": "h", "target": "b", "radius": 2, "depth": 20, "axis": "Z", "count": count,
          "at": [0, 0, 0], "pattern": pattern}
    return {**op, **more}


def linear(step) -> dict:
    return {"kind": "linear", "step": step}


def circular(ring_radius, start_deg=0) -> dict:
    return {"kind": "circular", "ring_radius": ring_radius, "start_deg": start_deg}


PLATE = box_dict("b", [60, 60, 4], [0, 0, 0])
HEXAGON = [[round(20 * math.cos(math.radians(60 * i)), 6), round(20 * math.sin(math.radians(60 * i)), 6)] for i in range(6)]


# the four example parts


def test_examples_are_freestanding_and_use_every_new_op():
    ops = [op for name in NAMES for op in example(name).ops]
    assert {"revolve", "loft", "shell", "hole_pattern"} <= {op.op for op in ops}
    shells = [op for op in ops if op.op == "shell"]
    # one shell opens a face, one keeps the part closed
    assert any(op.selector is not None for op in shells) and any(op.selector is None for op in shells)
    assert {op.pattern.kind for op in ops if op.op == "hole_pattern"} == {"linear", "circular"}
    for name in NAMES:
        text = (EXAMPLES / f"{name}.json").read_text(encoding="utf-8")
        assert "@dev" not in text
        assert example(name).device_pose.model_dump() == IDENTITY
        # nothing for the designer's tidy-up to fix
        assert tidy_template(json.loads(text)) == (json.loads(text), [])


def test_cup_is_one_hollow_solid_with_a_handle():
    r, h, wall, grip = 35, 90, 3, 22
    s = part("cup")
    # the handle's flat ends sit in the middle of the wall and it reaches grip mm out from there
    assert bounds(s) == ((-r, -r, 0), (r - wall / 2 + grip, r, h))
    body = frustum(r - 4, r, 4) + math.pi * r * r * (h - 4)
    bowl = body - math.pi * (r - wall) ** 2 * (h - wall)
    # a 6 x 10 bar bent into half a ring, its middle (grip - 3) from the ring's center
    handle = math.pi * (grip - 3) * 60
    assert s.Volume() == pytest.approx(bowl + handle, rel=0.02)
    assert s.Volume() < body / 4
    # open at the top, solid floor, and the handle leaves a finger gap
    assert not inside(s, 0, 0, h / 2) and not inside(s, 0, 0, h - 1) and inside(s, 0, 0, wall / 2)
    assert inside(s, r - wall / 2 + grip - 3, 0, h / 2) and not inside(s, r + 5, 0, h / 2)


def test_vase_is_hollow_with_a_small_mouth():
    foot, belly, neck, h, wall, mouth = 22, 38, 16, 140, 2.4, 6
    s = part("vase")
    assert bounds(s) == ((-belly, -belly, 0), (belly, belly, h))
    rings = [(foot, belly, 0.3 * h), (belly, belly - 4, 0.25 * h), (belly - 4, neck, 0.25 * h), (neck, neck + 4, 0.2 * h)]
    outline = sum(frustum(a, b, dz) for a, b, dz in rings)
    skin = sum(math.pi * (a + b) * math.hypot(b - a, dz) for a, b, dz in rings) + math.pi * (foot**2 + (neck + 4) ** 2)
    # a thin wall is about its outside area times its thickness; the mouth takes a disc out of the top
    assert s.Volume() == pytest.approx(skin * wall - math.pi * mouth**2 * wall, rel=0.1)
    assert s.Volume() < outline / 4
    # the mouth joins the inside to the outside, so there is one skin and no sealed space
    assert len(s.Shells()) == 1
    assert not inside(s, 0, 0, h / 2) and not inside(s, 0, 0, h - wall / 2) and inside(s, 0, 0, wall / 2)
    # the top stays closed around the mouth
    assert inside(s, mouth + 3, 0, h - wall / 2)


def test_knob_volume_is_the_sum_of_its_parts():
    grip_r, grip_h, skirt_h, flute_r, shaft_r = 18, 12, 8, 2.5, 3
    s = part("knob")
    assert bounds(s) == ((-grip_r, -grip_r, 0), (grip_r, grip_r, skirt_h + grip_h))
    # the grip starts 2 mm below the skirt's top; under it the skirt has widened from 0.6 to 0.9 of grip_r
    low = frustum(0.6 * grip_r, 0.9 * grip_r, skirt_h - 2)
    grip = math.pi * grip_r**2 * (grip_h + 2)
    # each flute is the lens where a flute_r circle, flute_r / 2 outside the rim, overlaps the grip
    d = grip_r + flute_r / 2
    lens = (
        flute_r**2 * math.acos((d * d + flute_r**2 - grip_r**2) / (2 * d * flute_r))
        + grip_r**2 * math.acos((d * d + grip_r**2 - flute_r**2) / (2 * d * grip_r))
        - 0.5 * math.sqrt((-d + flute_r + grip_r) * (d + flute_r - grip_r) * (d - flute_r + grip_r) * (d + flute_r + grip_r))
    )
    shaft = math.pi * shaft_r**2 * (skirt_h + 4)
    assert s.Volume() == pytest.approx(low + grip - 12 * lens * grip_h - shaft, rel=1e-4)
    # a flute at 0 degrees, rim left between flutes, and the shaft hole stops 4 mm into the grip
    top = skirt_h + grip_h - 1
    assert not inside(s, grip_r - 0.5, 0, top)
    assert inside(s, (grip_r - 0.5) * math.cos(math.radians(15)), (grip_r - 0.5) * math.sin(math.radians(15)), top)
    assert not inside(s, 0, 0, skirt_h + 3) and inside(s, 0, 0, skirt_h + 5)


def test_box_with_lid_is_one_solid_joined_by_the_tab():
    length, wid, h, wall, fit = 70, 50, 30, 2, 0.3
    s = part("box_with_lid")
    # the lid lies 4 mm beside the box, flat on the bed
    assert bounds(s) == ((-length / 2, -wid / 2, 0), (length / 2 + 4 + length, wid / 2, h))
    tray = length * wid * h - (length - 2 * wall) * (wid - 2 * wall) * (h - wall)
    plate = length * wid * wall
    # the plug's lowest 1 mm is inside the plate; above it, 3 mm of a taper that loses 2 mm over 4
    u, v = length - 2 * wall - 2 * fit, wid - 2 * wall - 2 * fit
    plug = 3 / 6 * ((u - 0.5) * (v - 0.5) + 4 * (u - 1.25) * (v - 1.25) + (u - 2) * (v - 2))
    vents = 5 * math.pi * 4 * (wall + 3)
    # 1 mm of each end of the 6 x 6 x 0.6 tab is inside the box and the lid
    tab = 4 * 6 * 0.6
    assert s.Volume() == pytest.approx(tray + plate + plug - vents + tab, rel=1e-4)
    # only the tab crosses the gap
    gap_x = length / 2 + 2
    assert inside(s, gap_x, 0, 0.3) and not inside(s, gap_x, 0, 1) and not inside(s, gap_x, 10, 0.3)
    lid_x = length + 4
    assert not inside(s, lid_x, 0, wall / 2) and not inside(s, lid_x + length / 4, 0, wall / 2)
    assert inside(s, lid_x + length / 16, 0, wall / 2)
    # the box is open at the top
    assert not inside(s, 0, 0, h / 2) and inside(s, 0, 0, wall / 2)


@pytest.mark.parametrize("name", NAMES)
def test_examples_build_at_every_corner_of_their_ranges(name):
    t = example(name)
    twin = load_twin("gx10")
    for corner in itertools.product(*[(p.min, p.max) for p in t.params]):
        params = {p.name: v for p, v in zip(t.params, corner)}
        r = compile_template(t, params, twin, CLEAR)
        assert r.error is None, f"{params}: {r.error}"
        assert r.solid.isValid() and len(r.solid.Solids()) == 1 and r.solid.Volume() > 0


def test_the_designer_prompt_teaches_the_new_ops_with_the_cup():
    prompt = load_prompt("designer")
    for word in ("revolve {", "loft {", "hole_pattern {", "shell {"):
        assert word in prompt
    cup = json.loads((EXAMPLES / "cup.json").read_text(encoding="utf-8"))
    assert json.dumps(cup) in prompt and "{{example" not in prompt


# revolve


@pytest.mark.parametrize(
    "axis, lo, hi",
    [
        ("Z", (-9, -8, 3), (11, 12, 23)),
        ("X", (1, -8, -7), (21, 12, 13)),
        ("Y", (-9, 2, -7), (11, 22, 13)),
    ],
)
@pytest.mark.parametrize("points", [SQUARE, SQUARE[::-1]])
def test_revolve_full_turn_on_each_axis(axis, lo, hi, points):
    s = solid([revolve(points, axis, at=(1, 2, 3))])
    # r 10 around the axis, 20 along it, then moved by at; either winding
    assert bounds(s) == (lo, hi)
    assert s.Volume() == pytest.approx(math.pi * 100 * 20, rel=1e-6)


@pytest.mark.parametrize(
    "axis, lo, hi",
    [
        ("Z", (0, 0, 0), (10, 10, 20)),
        ("X", (0, 0, 0), (20, 10, 10)),
        ("Y", (0, 0, 0), (10, 20, 10)),
    ],
)
def test_revolve_part_turn_starts_on_the_next_axis_and_turns_right_handed(axis, lo, hi):
    s = solid([revolve(SQUARE, axis, angle=90)])
    # Z: from +X toward +Y; X: from +Y toward +Z; Y: from +Z toward +X
    assert bounds(s) == (lo, hi)
    assert s.Volume() == pytest.approx(math.pi * 100 * 20 / 4, rel=1e-6)


def test_revolve_half_turn_ends_on_the_far_side():
    s = solid([revolve(SQUARE, "Z", angle=180)])
    assert bounds(s) == ((-10, 0, 0), (10, 10, 20))


def test_revolve_ring_cone_and_expressions():
    ring = solid([revolve([[5, 0], [10, 0], [10, 20], [5, 20]])])
    assert ring.Volume() == pytest.approx(math.pi * 75 * 20, rel=1e-6)
    cone = solid([revolve([[0, 0], [10, 0], [0, 30]])])
    assert cone.Volume() == pytest.approx(math.pi * 100 * 30 / 3, rel=1e-6)
    s = solid([revolve([[0, 0], ["2 * $wall", 0], ["2 * $wall", "$wall"], [0, "$wall"]], angle="120 * $wall")], params={"wall": 3})
    assert s.Volume() == pytest.approx(math.pi * 36 * 3, rel=1e-6)


def test_revolve_angle_defaults_to_a_full_turn():
    t = make([revolve(SQUARE)])
    assert t.ops[0].angle == 360
    assert "angle" not in design_template_json_schema()["properties"]["ops"]["items"]["anyOf"][13]["required"]


def test_revolve_rejects_a_point_on_the_wrong_side_of_the_axis():
    r = build([box_dict("b", [5, 5, 5], [0, 0, 0]), revolve([[0, 0], ["-$wall", 10], [10, 0]])])
    assert r.solid is None and r.op_index == 1
    assert r.error == (
        "op 1 revolve: point 1 [-3, 10] is on the wrong side of the Z axis: its distance from the axis must be >= 0"
    )
    # a plain number is caught before anything is built
    with pytest.raises(ValidationError, match="revolve r: point 2 is -10 from the axis"):
        make([revolve([[0, 0], [10, 0], [-10, 20], [0, 20]])])


@pytest.mark.parametrize(
    "points, why",
    [
        ([[0, 0], [10, 10], [10, 0], [0, 10]], "edge 0-1 crosses edge 2-3"),
        ([[0, 0], [10, 0], [10, 0], [0, 10]], "points 1 and 2 are the same point"),
        ([[0, 0], [5, 5], [10, 10]], "the points are all on one line"),
        ([[0, 0], [10, 0], [5, 0], [5, 10]], "the outline doubles back on itself at point 1"),
        ([[0, 0], [10, 0], [0, 5], [10, 10], [0, 10]], "edge 1-2 crosses edge 4-0"),
    ],
)
def test_revolve_rejects_a_profile_that_is_not_a_simple_polygon(points, why):
    r = build([revolve(points)])
    assert r.solid is None and r.op_index == 0
    assert r.error == f"op 0 revolve: points do not make a simple closed polygon: {why}"


@pytest.mark.parametrize("angle", ["$wall - 3", "-90", "360.5", "200 * $wall"])
def test_revolve_rejects_an_angle_an_expression_puts_out_of_range(angle):
    r = build([revolve(SQUARE, angle=angle)])
    assert r.solid is None and r.op_index == 0 and r.error.startswith("op 0 revolve: angle must be > 0 and <= 360, got")


@pytest.mark.parametrize(
    "change",
    [
        {"angle": 0},
        {"angle": 361},
        {"angle": -90},
        {"points": [[0, 0], [10, 0]]},
        {"points": [[i, i * i] for i in range(25)]},
        {"points": [[0, 0], [10, 0, 0], [0, 10]]},
        {"points": [[0, 0], [1001, 0], [0, 10]]},
        {"points": [[0, 0], [10, 0], [0, -1001]]},
        {"at": [0, 0, 5000]},
        {"axis": "W"},
        {"extra": 1},
    ],
)
def test_revolve_schema_bounds(change):
    with pytest.raises(ValidationError):
        make([{**revolve(SQUARE), **change}])


@pytest.mark.parametrize(
    "change, why",
    [
        ({"points": [[0, 0], ["1001", 0], [0, 10]]}, "point 1 distance from the axis must be between 0 and 1000, got 1001"),
        ({"points": [[0, 0], [10, 0], [0, "2000"]]}, "point 2 position along the axis must be between -1000 and 1000, got 2000"),
        ({"at": [0, "-400 * $wall", 0]}, "at must be between -1000 and 1000, got -1200"),
    ],
)
def test_revolve_holds_expressions_to_the_same_bounds(change, why):
    r = build([{**revolve(SQUARE), **change}])
    assert r.solid is None and r.error == f"op 0 revolve: {why}"


def test_revolve_accepts_24_points():
    # a 24-sided ring profile around (30, 0)
    points = [[round(30 + 10 * math.cos(math.radians(15 * i)), 4), round(10 * math.sin(math.radians(15 * i)), 4)] for i in range(24)]
    s = solid([revolve(points)])
    area = 12 * 100 * math.sin(math.radians(15))
    # Pappus: the profile's area times the path of its center
    assert s.Volume() == pytest.approx(area * 2 * math.pi * 30, rel=1e-4)


# loft


@pytest.mark.parametrize(
    "plane, lo, hi",
    [
        ("XY", (-19, -18, 3), (21, 22, 28)),
        ("XZ", (-19, 2, -17), (21, 27, 23)),
        ("YZ", (1, -18, -17), (26, 22, 23)),
    ],
)
def test_loft_between_circles_goes_along_the_planes_plus_direction(plane, lo, hi):
    s = solid([loft(circle(10), circle(20), plane, at=(1, 2, 3))])
    # same planes as polygon_extrude: XY -> +Z, XZ -> +Y, YZ -> +X
    assert bounds(s) == (lo, hi)
    assert s.Volume() == pytest.approx(frustum(10, 20, 25), rel=1e-6)


def test_loft_narrowing_puts_the_bottom_profile_on_the_plane():
    s = solid([loft(circle(20), circle(5))])
    assert s.Volume() == pytest.approx(frustum(20, 5, 25), rel=1e-6)
    # wide at z = 0, narrow at z = 25
    assert inside(s, 15, 0, 1) and not inside(s, 15, 0, 24)


@pytest.mark.parametrize(
    "plane, size",
    [("XY", (40, 30, 25)), ("XZ", (40, 25, 30)), ("YZ", (25, 40, 30))],
)
def test_loft_between_rectangles(plane, size):
    s = solid([loft(rect(40, 30), rect(20, 10), plane)])
    bb = s.BoundingBox()
    # size is [u, v] on the plane's two axes, centered on its origin
    assert (round(bb.xlen, 3), round(bb.ylen, 3), round(bb.zlen, 3)) == size
    # prismatoid: h/6 * (bottom + 4 * middle + top)
    assert s.Volume() == pytest.approx(25 / 6 * (1200 + 4 * 30 * 20 + 200), rel=1e-6)


def test_loft_mixes_profile_kinds():
    square_to_round = solid([loft(rect(40, 30), circle(10))])
    assert bounds(square_to_round) == ((-20, -15, 0), (20, 15, 25))
    # between the cone inside it and the frustum of rectangles around it
    assert frustum(15, 10, 25) < square_to_round.Volume() < 25 / 6 * (1200 + 4 * 30 * 25 + 400)
    hexagon = 6 * 0.5 * 400 * math.sin(math.radians(60))
    prism = solid([loft(polygon(HEXAGON), polygon(HEXAGON[::-1]))])
    assert prism.Volume() == pytest.approx(hexagon * 25, rel=1e-6)
    to_circle = solid([loft(polygon(HEXAGON), circle(12), height="5 * $wall")], params={"wall": 4})
    assert bounds(to_circle) == ((-20, -17.321, 0), (20, 17.321, 20))
    assert math.pi * 144 * 20 < to_circle.Volume() < hexagon * 20


def test_loft_polygon_points_are_u_v_on_the_plane():
    triangle = polygon([[0, 0], [10, 0], [0, 5]])
    s = solid([loft(triangle, triangle, "XZ", height=3, at=(1, 1, 1))])
    # the same solid polygon_extrude makes from these points
    assert bounds(s) == ((1, 1, 1), (11, 4, 6))
    assert s.Volume() == pytest.approx(75)


@pytest.mark.parametrize(
    "bottom, top, why",
    [
        (polygon([[0, 0], [10, 10], [10, 0], [0, 10]]), circle(5),
         "bottom points do not make a simple polygon on XY: edge 0-1 crosses edge 2-3"),
        (circle(5), polygon([[0, 0], [10, 0], [10, 0]]), "top points do not make a simple polygon on XY: points 1 and 2 are the same point"),
        (circle("$wall - 3"), circle(5), "bottom radius must be > 0, got 0"),
        (circle(5), circle("-$wall"), "top radius must be > 0, got -3"),
        (circle(5), circle("400 * $wall"), "top radius must be <= 1000, got 1200"),
        (rect(10, "0 * $wall"), circle(5), "bottom size must be > 0, got 0"),
        (circle(5), polygon([[0, 0], ["2000", 0], [0, 10]]), "top point must be between -1000 and 1000, got 2000"),
    ],
)
def test_loft_rejects_a_bad_profile(bottom, top, why):
    r = build([box_dict("b", [5, 5, 5], [0, 0, 0]), loft(bottom, top)])
    assert r.solid is None and r.op_index == 1
    assert r.error == f"op 1 loft: {why}"


@pytest.mark.parametrize("height, why", [("$wall - 3", "height must be > 0, got 0"), ("1001", "height must be <= 1000, got 1001")])
def test_loft_rejects_a_bad_height(height, why):
    r = build([loft(circle(5), circle(8), height=height)])
    assert r.solid is None and r.error == f"op 0 loft: {why}"


@pytest.mark.parametrize(
    "change",
    [
        {"height": 0},
        {"height": -5},
        {"height": 1001},
        {"plane": "ZX"},
        {"at": [0, 0]},
        {"at": [0, 0, -1001]},
        {"bottom": circle(0)},
        {"bottom": circle(1001)},
        {"bottom": {"shape": "circle"}},
        {"bottom": {"shape": "circle", "radius": 5, "size": [5, 5]}},
        {"top": {"shape": "oval", "radius": 5}},
        {"top": rect(0, 5)},
        {"top": {"shape": "rect", "size": [5, 5, 5]}},
        {"top": polygon([[0, 0], [10, 0]])},
        {"top": polygon([[i, i * i] for i in range(17)])},
        {"top": polygon([[0, 0], [10, 0], [0, 1001]])},
        {"top": None},
    ],
)
def test_loft_schema_bounds(change):
    with pytest.raises(ValidationError):
        make([{**loft(circle(5), circle(8)), **change}])


# shell without a selector


@pytest.mark.parametrize("selector", [{}, {"selector": None}])
def test_shell_without_a_selector_hollows_and_keeps_the_part_closed(selector):
    s = solid([box_dict("b", [40, 30, 20], [0, 0, 10]), {"op": "shell", "id": "s", "target": "b", "thickness": 2, **selector}])
    assert bounds(s) == ((-20, -15, 0), (20, 15, 20))
    assert s.Volume() == pytest.approx(40 * 30 * 20 - 36 * 26 * 16, rel=1e-6)
    # an outer skin and the skin of the sealed space inside
    assert len(s.Shells()) == 2
    assert not inside(s, 0, 0, 10) and inside(s, 0, 0, 1) and inside(s, 0, 0, 19)


def test_shell_with_a_selector_is_unchanged():
    op = {"op": "shell", "id": "s", "target": "b", "selector": ">Z", "thickness": 2}
    t = make([box_dict("b", [40, 30, 20], [0, 0, 10]), op])
    assert t.ops[1].model_dump() == op
    s = solid([box_dict("b", [40, 30, 20], [0, 0, 10]), op])
    assert s.Volume() == pytest.approx(40 * 30 * 20 - 36 * 26 * 18, rel=1e-6)
    assert len(s.Shells()) == 1 and not inside(s, 0, 0, 19)
    with pytest.raises(ValidationError):
        make([box_dict("b", [40, 30, 20], [0, 0, 10]), {**op, "selector": "top"}])


def test_a_closed_shell_can_be_opened_by_a_later_hole():
    s = solid(
        [
            box_dict("b", [40, 30, 20], [0, 0, 10]),
            {"op": "shell", "id": "s", "target": "b", "thickness": "$wall - 1"},
            {"op": "hole", "id": "h", "target": "s", "at": [0, 0, 20], "radius": 5, "depth": 8, "axis": "Z"},
        ]
    )
    assert s.Volume() == pytest.approx(40 * 30 * 20 - 36 * 26 * 16 - math.pi * 25 * 2, rel=1e-6)
    assert len(s.Shells()) == 1


def test_a_closed_shell_of_a_revolve():
    s = solid([revolve(SQUARE), {"op": "shell", "id": "s", "target": "r", "thickness": 2}])
    assert s.Volume() == pytest.approx(math.pi * (100 * 20 - 64 * 16), rel=1e-6)


@pytest.mark.parametrize("thickness", [10, 12, 30])
def test_a_closed_shell_too_thick_for_the_part_fails(thickness):
    # the box is 20 high, so 10 mm from each side leaves nothing
    r = build([box_dict("b", [40, 30, 20], [0, 0, 10]), {"op": "shell", "id": "s", "target": "b", "thickness": thickness}])
    assert r.solid is None and r.op_index == 1 and r.notes == []
    assert r.error.startswith("op 1 shell: ") and f"shell thickness {thickness}" in r.error


def test_a_closed_shell_with_a_bad_thickness_fails():
    r = build([box_dict("b", [40, 30, 20], [0, 0, 10]), {"op": "shell", "id": "s", "target": "b", "thickness": "$wall - 3"}])
    assert r.solid is None and r.error == "op 1 shell: thickness must be > 0, got 0"


def test_the_exported_schema_makes_the_model_write_a_selector_or_null():
    shell = design_template_json_schema()["properties"]["ops"]["items"]["anyOf"][9]
    assert shell["properties"]["op"]["const"] == "shell"
    # the same keys in the same order as before, so the model can't leave selector out by accident
    assert list(shell["properties"]) == shell["required"] == ["op", "id", "target", "selector", "thickness"]
    faces = {"enum": [">Z", "<Z", ">X", "<X", ">Y", "<Y", "|X", "|Y", "|Z"], "type": "string"}
    assert shell["properties"]["selector"] == {"anyOf": [faces, {"type": "null"}]}


# hole_pattern


def test_linear_hole_pattern_starts_at_at_and_steps():
    s = solid([PLATE, holes(linear([10, 5, 0]), at=[-15, -10, 0])])
    assert bounds(s) == ((-30, -30, -2), (30, 30, 2))
    assert s.Volume() == pytest.approx(60 * 60 * 4 - 4 * math.pi * 4 * 4, rel=1e-6)
    for i in range(4):
        assert not inside(s, -15 + 10 * i, -10 + 5 * i, 0)
    # no fifth hole, and solid plate between two holes
    assert inside(s, 25, 10, 0) and inside(s, -10, -7.5, 0)


def test_linear_hole_pattern_along_another_axis_with_expressions():
    block = box_dict("b", [60, 10, 30], [0, 0, 15])
    op = holes(linear([0, 0, "2 * $wall"]), count=3, axis="Y", radius="$wall / 2", depth="4 * $wall", at=[20, 0, 6])
    s = solid([block, op], params={"wall": 4})
    # each hole is a cylinder of that length centered on its point, like the hole op
    assert s.Volume() == pytest.approx(60 * 10 * 30 - 3 * math.pi * 4 * 10, rel=1e-6)
    for z in (6, 14, 22):
        assert not inside(s, 20, 0, z)
    assert inside(s, 20, 0, 28)


def test_hole_pattern_depth_is_centered_on_at():
    s = solid([box_dict("b", [60, 60, 20], [0, 0, 10]), holes(linear([10, 0, 0]), count=2, depth=10, at=[0, 0, 20])])
    # blind holes: half of each 10 mm cylinder is above the block
    assert s.Volume() == pytest.approx(60 * 60 * 20 - 2 * math.pi * 4 * 5, rel=1e-6)
    assert not inside(s, 0, 0, 16) and inside(s, 0, 0, 14)


def test_circular_hole_pattern_spreads_evenly_from_start_deg():
    s = solid([PLATE, holes(circular(20, 90), count=3, at=[2, 1, 0])])
    assert s.Volume() == pytest.approx(60 * 60 * 4 - 3 * math.pi * 4 * 4, rel=1e-6)
    for deg in (90, 210, 330):
        assert not inside(s, 2 + 20 * math.cos(math.radians(deg)), 1 + 20 * math.sin(math.radians(deg)), 0)
    # nothing at 0 degrees and nothing at the center
    assert inside(s, 22, 1, 0) and inside(s, 2, 1, 0)


@pytest.mark.parametrize(
    "axis, size, center, other_way",
    [
        ("Z", [60, 60, 4], (20 * math.cos(math.radians(30)), 10, 0), (20 * math.cos(math.radians(30)), -10, 0)),
        ("X", [4, 60, 60], (0, 20 * math.cos(math.radians(30)), 10), (0, 20 * math.cos(math.radians(30)), -10)),
        ("Y", [60, 4, 60], (10, 0, 20 * math.cos(math.radians(30))), (-10, 0, 20 * math.cos(math.radians(30)))),
    ],
)
def test_circular_hole_pattern_angles_follow_the_axis(axis, size, center, other_way):
    s = solid([box_dict("b", size, [0, 0, 0]), holes(circular(20, 30), count=1, axis=axis)])
    # Z: from +X toward +Y; X: from +Y toward +Z; Y: from +Z toward +X
    assert s.Volume() == pytest.approx(60 * 60 * 4 - math.pi * 4 * 4, rel=1e-6)
    assert not inside(s, *center) and inside(s, *other_way)


def test_hole_pattern_holes_may_overlap_each_other():
    s = solid([PLATE, holes(linear([3, 0, 0]), count=3)])
    # three r=2 holes 3 mm apart merge into one slot: less than three separate holes take out
    one = math.pi * 4 * 4
    assert 60 * 60 * 4 - 3 * one < s.Volume() < 60 * 60 * 4 - one


def test_hole_pattern_takes_the_most_holes_allowed():
    s = solid([PLATE, holes(circular(25), count=MAX_HOLES, radius=1)])
    assert s.Volume() == pytest.approx(60 * 60 * 4 - MAX_HOLES * math.pi * 4, rel=1e-6)


@pytest.mark.parametrize(
    "change, why",
    [
        ({"radius": "$wall - 3"}, "radius must be > 0, got 0"),
        ({"radius": "1001"}, "radius must be <= 1000, got 1001"),
        ({"depth": "-$wall"}, "depth must be > 0, got -3"),
        ({"at": [0, "2000", 0]}, "at must be between -1000 and 1000, got 2000"),
        ({"pattern": linear([0, "$wall - 3", 0])}, "step must not be [0, 0, 0]: every hole would sit on the first one"),
        ({"pattern": linear(["-2000", 0, 0])}, "step must be between -1000 and 1000, got -2000"),
        ({"pattern": circular("$wall - 3")}, "ring_radius must be > 0, got 0"),
        ({"pattern": circular(20, "200 * $wall")}, "start_deg must be between -360 and 360, got 600"),
    ],
)
def test_hole_pattern_holds_expressions_to_the_bounds(change, why):
    r = build([PLATE, {**holes(linear([10, 0, 0])), **change}])
    assert r.solid is None and r.op_index == 1
    assert r.error == f"op 1 hole_pattern: {why}"


def test_hole_pattern_target_must_be_an_earlier_op():
    r = build([PLATE, holes(linear([10, 0, 0]), target="nope")])
    assert r.solid is None and r.error == "op 1 hole_pattern: unknown ref 'nope'"


@pytest.mark.parametrize(
    "change",
    [
        {"count": 0},
        {"count": MAX_HOLES + 1},
        {"count": 2.5},
        {"count": "$wall"},
        {"radius": 0},
        {"radius": 1001},
        {"depth": -1},
        {"axis": "W"},
        {"at": [0, 0, 1001]},
        {"pattern": {"kind": "grid", "step": [1, 0, 0]}},
        {"pattern": {"kind": "linear"}},
        {"pattern": {"kind": "linear", "step": [1, 0]}},
        {"pattern": {"kind": "linear", "step": [1001, 0, 0]}},
        {"pattern": {"kind": "linear", "step": [1, 0, 0], "ring_radius": 5}},
        {"pattern": {"kind": "circular", "ring_radius": 5}},
        {"pattern": {"kind": "circular", "ring_radius": 0, "start_deg": 0}},
        {"pattern": {"kind": "circular", "ring_radius": 5, "start_deg": 361}},
        {"pattern": {"kind": "circular", "ring_radius": 5, "start_deg": 0, "step": [1, 0, 0]}},
        {"pattern": "linear"},
    ],
)
def test_hole_pattern_schema_bounds(change):
    with pytest.raises(ValidationError):
        make([PLATE, {**holes(linear([10, 0, 0])), **change}])


# the exported schema and the helpers that follow refs


def test_exported_schema_bounds_the_new_ops():
    ops = design_template_json_schema()["properties"]["ops"]["items"]["anyOf"]
    by_name = {op["properties"]["op"]["const"]: op["properties"] for op in ops}
    assert list(by_name)[13:] == ["revolve", "loft", "hole_pattern"]
    points = by_name["revolve"]["points"]
    assert (points["minItems"], points["maxItems"]) == (3, 24)
    assert by_name["hole_pattern"]["count"] == {"maximum": MAX_HOLES, "minimum": 1, "type": "integer"}
    for profile in by_name["loft"]["bottom"]["anyOf"] + by_name["loft"]["top"]["anyOf"]:
        assert profile["additionalProperties"] is False
    polygon_points = by_name["loft"]["top"]["anyOf"][2]["properties"]["points"]
    assert (polygon_points["minItems"], polygon_points["maxItems"]) == (3, 16)
    # every plain number in the new ops has both limits
    text = json.dumps([by_name[name] for name in ("revolve", "loft", "hole_pattern")])
    numbers = text.count('"type": "number"')
    assert numbers > 0 and text.count('"maximum"') == numbers + 1
    assert text.count('"minimum"') + text.count('"exclusiveMinimum"') == numbers + 1
    assert '{"type": "number"}' not in text


def test_tidy_template_moves_a_hole_pattern_after_its_target():
    d = make([PLATE, holes(linear(["@wall", 0, 0]))]).model_dump(mode="json")
    d["ops"].reverse()
    tidied, fixes = tidy_template(d)
    assert [op["id"] for op in tidied["ops"]] == ["b", "h"]
    # the same $/@ fix-ups reach inside the nested pattern
    assert tidied["ops"][1]["pattern"]["step"] == ["$wall", 0, 0]
    assert any("moved from op 0 to op 1" in f for f in fixes) and any("@wall is now $wall" in f for f in fixes)


def test_patches_treat_a_hole_pattern_target_as_a_ref():
    t = make([PLATE, holes(linear([10, 0, 0]))])
    with pytest.raises(PatchError, match="'b' is still used by \\['h'\\]"):
        apply_patch(t, {"action": "remove_op", "id": "b"})
    ring = {"action": "replace_op", "id": "h", "op": holes(circular("4 * @wall", 45), count=6)}
    patched = apply_patch(t, ring)
    assert patched.ops[1].pattern.ring_radius == "4 * $wall" and patched.ops[1].count == 6
    assert compile_template(patched, {}, load_twin("gx10"), CLEAR).solid.Volume() == pytest.approx(
        60 * 60 * 4 - 6 * math.pi * 4 * 4, rel=1e-6
    )
    with pytest.raises(PatchError, match="refers to 'gone', which no op has"):
        apply_patch(t, {"action": "replace_op", "id": "h", "op": holes(linear([10, 0, 0]), target="gone")})
    # a shell without a selector survives the round trip through a patch
    closed = make([PLATE, {"op": "shell", "id": "s", "target": "b", "thickness": 1}])
    assert apply_patch(closed, {"action": "set_param", "name": "wall", "value": 4}).ops[1].selector is None
