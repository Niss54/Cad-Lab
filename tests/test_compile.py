import json
import math
import re
import typing
from pathlib import Path

import pytest

# the whole file builds geometry; machines without CadQuery skip it
cq = pytest.importorskip("cadquery")

from grammar.compile import CompileResult, compile_template, place_twin  # noqa: E402
from grammar.exprs import ExprError, eval_val
from grammar.schema import DesignTemplate, Op
from twins.models import DeviceTwin, load_twin

EXAMPLE = Path(__file__).resolve().parents[1] / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"
CLEAR = 0.3
DEV = (150.0, 150.0, 51.0)
WALL = [{"name": "wall", "min": 1, "max": 10, "default": 3, "unit": "mm"}]
IDENTITY = {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]}
# a fixed screen-shaped twin for the placement tests; the library's ZenScreen changes when it is measured
SCREEN = DeviceTwin.model_validate(
    {
        "id": "screen",
        "name": "test screen",
        "mass_g": None,
        "body": [{"shape": "box", "size": [360, 10, 225], "at": [0, 0, 112.5]}],
        "ports": [{"id": "usb_c", "face": "-X", "center_uv": [0, 40], "size_wh": [7, 13], "keepout_depth_mm": 25}],
        "support_face": "-Z",
    }
)


def make(ops: list[dict], output: str | None = None, params: list[dict] | None = None, pose: dict | None = None):
    return DesignTemplate.model_validate(
        {
            "strategy": "test",
            "params": params or WALL,
            "device_pose": pose or IDENTITY,
            "ops": ops,
            "output": output or ops[-1]["id"],
        }
    )


def build(ops: list[dict], output: str | None = None, params: dict | None = None, twin: str = "gx10") -> CompileResult:
    return compile_template(make(ops, output), params or {}, load_twin(twin), CLEAR)


def solid(ops: list[dict], **kw):
    r = build(ops, **kw)
    assert r.error is None, r.error
    assert r.solid is not None and r.solid.isValid() and len(r.solid.Solids()) == 1
    return r.solid


def box_dict(id_: str, size, at, centered: bool = True) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": centered}


def bounds(shape) -> tuple[tuple[float, ...], tuple[float, ...]]:
    bb = shape.BoundingBox()
    return (
        tuple(round(v, 3) for v in (bb.xmin, bb.ymin, bb.zmin)),
        tuple(round(v, 3) for v in (bb.xmax, bb.ymax, bb.zmax)),
    )


def sizes(shape) -> tuple[float, float, float]:
    bb = shape.BoundingBox()
    return round(bb.xlen, 3), round(bb.ylen, 3), round(bb.zlen, 3)


# expressions


@pytest.mark.parametrize(
    "val, want",
    [
        (5, 5.0),
        (2.5, 2.5),
        ("2", 2.0),
        ("-$wall", -3.0),
        ("@dev.x + 2*$wall + 2*@clear", 150 + 6 + 0.6),
        ("min($wall, 2) + max(1, @dev.z / 51)", 3.0),
        ("(1 + 2) * -3 / 4", -2.25),
        ("max(1, 2, $wall)", 3.0),
    ],
)
def test_eval_val_allowed(val, want):
    assert eval_val(val, {"wall": 3.0}, DEV, CLEAR) == pytest.approx(want)


def test_eval_val_rejects_import_and_names_it():
    with pytest.raises(ExprError) as e:
        eval_val("$wall + __import__('os')", {"wall": 3.0}, DEV, CLEAR)
    assert "__import__('os')" in str(e.value)


@pytest.mark.parametrize(
    "val",
    [
        "2 ** 3",
        "$wall.real",
        "[1, 2]",
        "'a'",
        "lambda: 1",
        "$nope",
        "@dev.w",
        "@clearance",
        "1 / 0",
        "True",
        True,
        "abs(-1)",
        "min()",
        "max(1, key=2)",
        "1 if 1 else 2",
        "x",
        "_ref0_",
        "1e308 * 10",
        "$Wall",
        "",
    ],
)
def test_eval_val_rejects(val):
    with pytest.raises(ExprError):
        eval_val(val, {"wall": 3.0}, DEV, CLEAR)


# the handwritten example


@pytest.mark.parametrize("twin", ["zenscreen", "gx10"])
def test_example_compiles_against_both_twins(twin):
    t = DesignTemplate.model_validate(json.loads(EXAMPLE.read_text(encoding="utf-8")))
    r = compile_template(t, {}, load_twin(twin), CLEAR)
    assert r.error is None, r.error
    assert r.solid.isValid() and len(r.solid.Solids()) == 1
    assert r.solid.Volume() > 0


# errors


def test_forward_reference_fails():
    r = build(
        [
            {"op": "union", "id": "u", "a": "b1", "b": "b2"},
            box_dict("b1", [10, 10, 10], [0, 0, 0]),
            box_dict("b2", [10, 10, 10], [5, 0, 0]),
        ],
        output="u",
    )
    assert r.solid is None and r.op_index == 0
    assert r.error == "op 0 union: unknown ref 'b1'"


def test_impossible_fillet_is_skipped_with_a_note():
    r = build(
        [
            box_dict("b", [10, 10, 10], [0, 0, 0]),
            {"op": "fillet", "id": "f", "target": "b", "selector": ">Z", "radius": 50},
        ]
    )
    # the part is the plain box, as if the fillet weren't there
    assert r.error is None and r.op_index is None
    assert r.solid.isValid() and r.solid.Volume() == pytest.approx(1000)
    assert len(r.notes) == 1 and r.notes[0].startswith("op 1 fillet skipped: OpenCascade failed")
    assert "radius 50" in r.notes[0]


def test_impossible_chamfer_is_skipped_and_later_ops_use_its_target():
    r = build(
        [
            box_dict("b", [10, 10, 10], [0, 0, 0]),
            {"op": "chamfer", "id": "c", "target": "b", "selector": "|Z", "radius": 50},
            {"op": "hole", "id": "h", "target": "c", "at": [0, 0, 0], "radius": 2, "depth": 20, "axis": "Z"},
        ]
    )
    assert r.error is None
    assert r.solid.Volume() == pytest.approx(1000 - math.pi * 4 * 10)
    assert len(r.notes) == 1 and r.notes[0].startswith("op 1 chamfer skipped: OpenCascade failed")


def test_fillet_that_splits_the_part_is_skipped(monkeypatch):
    # stand in for OpenCascade handing back two pieces instead of raising
    halves = cq.Compound.makeCompound([cq.Solid.makeBox(4, 10, 10), cq.Solid.makeBox(4, 10, 10, pnt=cq.Vector(6, 0, 0))])
    monkeypatch.setattr(cq.Workplane, "fillet", lambda self, radius: cq.Workplane().add(halves))
    r = build(
        [
            box_dict("b", [10, 10, 10], [0, 0, 0]),
            {"op": "fillet", "id": "f", "target": "b", "selector": "|Z", "radius": 1},
        ]
    )
    assert r.error is None and r.solid.Volume() == pytest.approx(1000)
    assert r.notes == ["op 1 fillet skipped: split the part into 2 solids"]


def test_a_fillet_that_works_leaves_no_note():
    r = build(
        [
            box_dict("b", [10, 10, 10], [0, 0, 0]),
            {"op": "fillet", "id": "f", "target": "b", "selector": "|Z", "radius": 1},
        ]
    )
    assert r.error is None and r.notes == [] and r.solid.Volume() < 1000


def test_fillet_with_a_bad_number_still_fails():
    # skipping is only for what OpenCascade can't build, not for a broken op
    bad = {"op": "fillet", "id": "f", "target": "b", "selector": "|Z", "radius": "$wall - 3"}
    r = build([box_dict("b", [10, 10, 10], [0, 0, 0]), bad])
    assert r.solid is None and r.op_index == 1 and "must be > 0" in r.error and r.notes == []
    r = build([box_dict("b", [10, 10, 10], [0, 0, 0]), {**bad, "radius": "$nope"}])
    assert r.solid is None and r.error.startswith("op 1 fillet: unknown param $nope")


def test_cut_that_splits_the_part_still_fails():
    r = build(
        [
            box_dict("b", [30, 10, 10], [0, 0, 0]),
            box_dict("gap", [10, 20, 20], [0, 0, 0]),
            {"op": "cut", "id": "c", "a": "b", "b": "gap"},
        ]
    )
    assert r.solid is None and r.op_index == 2 and r.notes == []
    assert "got 2 solids" in r.error


def test_skip_notes_survive_a_later_failure():
    r = build(
        [
            box_dict("b", [30, 10, 10], [0, 0, 0]),
            {"op": "fillet", "id": "f", "target": "b", "selector": ">Z", "radius": 50},
            box_dict("gap", [10, 20, 20], [0, 0, 0]),
            {"op": "cut", "id": "c", "a": "f", "b": "gap"},
        ]
    )
    assert r.solid is None and "got 2 solids" in r.error
    assert len(r.notes) == 1 and r.notes[0].startswith("op 1 fillet skipped")


def test_duplicate_param_names():
    t = make([box_dict("b", [10, 10, 10], [0, 0, 0])], params=WALL + WALL)
    r = compile_template(t, {}, load_twin("gx10"), CLEAR)
    assert r.solid is None and r.op_index is None
    assert "duplicate param names" in r.error


def test_unknown_param_value():
    r = build([box_dict("b", [10, 10, 10], [0, 0, 0])], params={"height": 4})
    assert r.solid is None and "height" in r.error


def test_bad_expression_inside_an_op():
    r = build([box_dict("b", ["$nope", 10, 10], [0, 0, 0])])
    assert r.op_index == 0 and r.error.startswith("op 0 box: unknown param $nope")


def test_non_positive_size():
    r = build([box_dict("b", ["$wall - 3", 10, 10], [0, 0, 0])])
    assert r.op_index == 0 and "must be > 0" in r.error


def test_output_with_two_solids():
    r = build(
        [
            box_dict("a", [10, 10, 10], [0, 0, 0]),
            box_dict("b", [10, 10, 10], [50, 0, 0]),
            {"op": "union", "id": "u", "a": "a", "b": "b"},
        ]
    )
    assert r.solid is None and r.op_index == 2
    assert "got 2 solids" in r.error


def test_output_with_no_solid():
    r = build(
        [
            box_dict("a", [10, 10, 10], [0, 0, 0]),
            box_dict("b", [10, 10, 10], [50, 0, 0]),
            {"op": "intersect", "id": "i", "a": "a", "b": "b"},
        ]
    )
    assert r.solid is None and "got 0 solids" in r.error


def test_selector_with_no_edges():
    r = build(
        [
            {"op": "cylinder", "id": "c", "radius": 5, "height": 10, "axis": "Z", "at": [0, 0, 0]},
            {"op": "chamfer", "id": "ch", "target": "c", "selector": "|X", "radius": 1},
        ]
    )
    assert r.op_index == 1 and "matched no edges" in r.error


def test_self_intersecting_polygon():
    r = build(
        [
            {
                "op": "polygon_extrude",
                "id": "p",
                "plane": "XY",
                "points": [[0, 0], [10, 10], [10, 0], [0, 10]],
                "height": 5,
                "at": [0, 0, 0],
            }
        ]
    )
    assert r.op_index == 0 and "simple polygon" in r.error


# each op's geometry


def test_box_centered_and_corner():
    s = solid([box_dict("b", [10, 20, 30], [1, 2, 3], centered=True)])
    assert bounds(s) == ((-4, -8, -12), (6, 12, 18))
    s = solid([box_dict("b", [10, 20, 30], [1, 2, 3], centered=False)])
    assert bounds(s) == ((1, 2, 3), (11, 22, 33))


def test_box_reads_params_and_twin():
    s = solid([box_dict("b", ["@dev.x", "$wall", "@clear * 10"], [0, 0, 0])], params={"wall": 5})
    assert sizes(s) == (150, 5, 3)


def test_cylinder_along_x():
    s = solid([{"op": "cylinder", "id": "c", "radius": 5, "height": 20, "axis": "X", "at": [0, 0, 10]}])
    assert bounds(s) == ((-10, -5, 5), (10, 5, 15))
    assert s.Volume() == pytest.approx(math.pi * 25 * 20, rel=1e-6)


@pytest.mark.parametrize(
    "plane, lo, hi",
    [
        ("XY", (1, 1, 1), (11, 6, 4)),
        ("XZ", (1, 1, 1), (11, 4, 6)),
        ("YZ", (1, 1, 1), (4, 11, 6)),
    ],
)
@pytest.mark.parametrize("points", [[[0, 0], [10, 0], [0, 5]], [[0, 0], [0, 5], [10, 0]]])
def test_polygon_extrude_planes_and_windings(plane, lo, hi, points):
    s = solid(
        [{"op": "polygon_extrude", "id": "p", "plane": plane, "points": points, "height": 3, "at": [1, 1, 1]}]
    )
    # u, v on the plane's axes in XYZ order; height goes along the remaining axis, + direction
    assert bounds(s) == (lo, hi)
    assert s.Volume() == pytest.approx(75)


def test_hole_along_z_and_x():
    s = solid(
        [
            box_dict("b", [40, 30, 10], [0, 0, 5]),
            {"op": "hole", "id": "h", "target": "b", "at": [0, 0, 5], "radius": 3, "depth": 10, "axis": "Z"},
        ]
    )
    assert s.Volume() == pytest.approx(12000 - math.pi * 9 * 10, rel=1e-6)
    s = solid(
        [
            box_dict("b", [40, 30, 10], [0, 0, 5]),
            {"op": "hole", "id": "h", "target": "b", "at": [0, 0, 5], "radius": 2, "depth": 40, "axis": "X"},
        ]
    )
    assert s.Volume() == pytest.approx(12000 - math.pi * 4 * 40, rel=1e-6)


@pytest.mark.parametrize("op, volume", [("union", 1500), ("cut", 500), ("intersect", 500)])
def test_booleans(op, volume):
    s = solid(
        [
            box_dict("a", [10, 10, 10], [0, 0, 0], centered=False),
            box_dict("b", [10, 10, 10], [5, 0, 0], centered=False),
            {"op": op, "id": "r", "a": "a", "b": "b"},
        ]
    )
    assert s.Volume() == pytest.approx(volume)


def test_fillet_vertical_edges():
    s = solid(
        [
            box_dict("b", [10, 10, 10], [0, 0, 0]),
            {"op": "fillet", "id": "f", "target": "b", "selector": "|Z", "radius": 1},
        ]
    )
    # each of the 4 vertical edges loses a (1 - pi/4) mm2 corner along 10 mm
    assert s.Volume() == pytest.approx(1000 - 4 * (1 - math.pi / 4) * 10, rel=1e-6)


def test_chamfer_top_edges():
    s = solid(
        [
            box_dict("b", [10, 10, 10], [0, 0, 5]),
            {"op": "chamfer", "id": "c", "target": "b", "selector": ">Z", "radius": 1},
        ]
    )
    # the top 1 mm becomes a frustum from 10x10 down to 8x8
    assert s.Volume() == pytest.approx(900 + (100 + 64 + 80) / 3, rel=1e-6)
    assert sizes(s) == (10, 10, 10)


def test_shell_open_top():
    s = solid(
        [
            box_dict("b", [40, 30, 20], [0, 0, 10]),
            {"op": "shell", "id": "s", "target": "b", "selector": ">Z", "thickness": 2},
        ]
    )
    # hollowed inward: the outside stays 40 x 30 x 20
    assert sizes(s) == (40, 30, 20)
    assert s.Volume() == pytest.approx(40 * 30 * 20 - 36 * 26 * 18, rel=1e-6)


def test_translate():
    s = solid(
        [
            box_dict("b", [10, 10, 10], [0, 0, 0], centered=False),
            {"op": "translate", "id": "t", "target": "b", "vector": [5, "-$wall", 2]},
        ]
    )
    assert bounds(s) == ((5, -3, 2), (15, 7, 12))


def test_rotate_right_hand_around_world_axis():
    s = solid(
        [
            box_dict("b", [10, 1, 1], [10, 0, 0], centered=False),
            {"op": "rotate", "id": "r", "target": "b", "axis": "Z", "deg": 90},
        ]
    )
    # +X turns into +Y, around the origin (not the box center)
    assert bounds(s) == ((-1, 10, 0), (0, 20, 1))


def test_mirror_is_a_copy_only():
    s = solid(
        [
            box_dict("b", [10, 10, 10], [10, 0, 0], centered=False),
            {"op": "mirror", "id": "m", "target": "b", "plane": "YZ"},
        ]
    )
    assert bounds(s) == ((-20, 0, 0), (-10, 10, 10))


# revolve, loft and hole_pattern have their own file, tests/test_shapes.py; one of each here


def test_revolve_around_z():
    s = solid([{"op": "revolve", "id": "r", "axis": "Z", "points": [[0, 0], [10, 0], [10, 20], [0, 20]], "at": [0, 0, 5]}])
    assert bounds(s) == ((-10, -10, 5), (10, 10, 25))
    assert s.Volume() == pytest.approx(math.pi * 100 * 20, rel=1e-6)


def test_loft_circle_to_circle():
    wide, narrow = {"shape": "circle", "radius": 20}, {"shape": "circle", "radius": 10}
    s = solid([{"op": "loft", "id": "l", "plane": "XY", "bottom": wide, "top": narrow, "height": 30, "at": [0, 0, 0]}])
    assert bounds(s) == ((-20, -20, 0), (20, 20, 30))
    assert s.Volume() == pytest.approx(math.pi * 30 / 3 * (400 + 200 + 100), rel=1e-6)


def test_hole_pattern_row():
    row = {"kind": "linear", "step": [10, 0, 0]}
    s = solid(
        [
            box_dict("b", [40, 30, 10], [0, 0, 5]),
            {"op": "hole_pattern", "id": "h", "target": "b", "radius": 2, "depth": 10, "axis": "Z", "count": 3,
             "at": [-10, 0, 5], "pattern": row},
        ]
    )
    assert s.Volume() == pytest.approx(12000 - 3 * math.pi * 4 * 10, rel=1e-6)


# device twin placement


def _pose(at, rotate_deg) -> DesignTemplate:
    return make([box_dict("b", [10, 10, 10], [0, 0, 0])], pose={"at": at, "rotate_deg": rotate_deg})


def test_place_gx10_identity():
    body, keepouts = place_twin(load_twin("gx10"), _pose([0, 0, 0], [0, 0, 0]), {}, CLEAR)
    assert sizes(body) == (150, 150, 51)
    assert bounds(body) == ((-75, -75, 0), (75, 75, 51))
    assert keepouts == {}


def test_place_gx10_rotated_90_about_x_swaps_y_and_z():
    body, _ = place_twin(load_twin("gx10"), _pose([0, 0, 0], [90, 0, 0]), {}, CLEAR)
    assert sizes(body) == (150, 51, 150)


def test_place_rotates_x_then_y_then_z():
    # the screen is 360 x 10 x 225: X then Y gives 10 x 225 x 360; Y then X would give 225 x 360 x 10
    body, _ = place_twin(SCREEN, _pose([0, 0, 0], [90, 90, 0]), {}, CLEAR)
    assert sizes(body) == (10, 225, 360)


def test_place_screen_port_keepout():
    body, keepouts = place_twin(SCREEN, _pose([0, 0, 0], [0, 0, 0]), {}, CLEAR)
    # usb_c on -X: center_uv is (y, z) = (0, 40), 7 wide along y, 13 high along z, 25 mm out from x = -180
    assert bounds(keepouts["usb_c"]) == ((-205, -3.5, 33.5), (-180, 3.5, 46.5))
    assert bounds(body) == ((-180, -5, 0), (180, 5, 225))


def test_place_uses_params_and_moves_everything():
    t = make(
        [box_dict("b", [10, 10, 10], [0, 0, 0])],
        pose={"at": ["$wall", 0, "@clear * 10"], "rotate_deg": [0, 0, "max(0, -$wall)"]},
    )
    body, keepouts = place_twin(SCREEN, t, {"wall": 4}, CLEAR)
    assert bounds(body) == ((-176, -5, 3), (184, 5, 228))
    assert bounds(keepouts["usb_c"]) == ((-201, -3.5, 36.5), (-176, 3.5, 49.5))


def test_place_library_zenscreen_follows_its_own_numbers():
    # the real twin, whatever was measured: the body and every keep-out sit where its own numbers put them
    twin = load_twin("zenscreen")
    x, y, z = twin.bbox_mm()
    body, keepouts = place_twin(twin, _pose([0, 0, 0], [0, 0, 0]), {}, CLEAR)
    lo, hi = (-x / 2, -y / 2, 0), (x / 2, y / 2, z)
    assert bounds(body) == (pytest.approx(lo, abs=1e-3), pytest.approx(hi, abs=1e-3))
    assert set(keepouts) == {p.id for p in twin.ports} and keepouts
    for p in twin.ports:
        axis, out = "XYZ".index(p.face[1]), (1 if p.face[0] == "+" else -1)
        face = hi[axis] if out > 0 else lo[axis]
        box_lo, box_hi = bounds(keepouts[p.id])
        # the box starts on the port's face and sticks out keepout_depth_mm from it
        assert (box_lo[axis], box_hi[axis]) == pytest.approx(sorted((face, face + out * p.keepout_depth_mm)), abs=1e-3)
        # across the face it is size_wh around center_uv, along the other two axes in XYZ order
        for k, i in enumerate(i for i in range(3) if i != axis):
            half = p.size_wh[k] / 2
            assert (box_lo[i], box_hi[i]) == pytest.approx((p.center_uv[k] - half, p.center_uv[k] + half), abs=1e-3)


# coverage


def test_every_op_type_is_used():
    every = {typing.get_args(cls.model_fields["op"].annotation)[0] for cls in typing.get_args(typing.get_args(Op)[0])}
    assert len(every) == 16
    here = Path(__file__).read_text(encoding="utf-8") + EXAMPLE.read_text(encoding="utf-8")
    used = set(re.findall(r'"op": "(\w+)"', here)) | set(re.findall(r'\("(union|cut|intersect)", \d+\)', here))
    assert every <= used, f"no test uses: {sorted(every - used)}"
