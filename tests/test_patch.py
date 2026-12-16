import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from grammar.patch import (
    PatchedTemplate,
    PatchError,
    PatchOp,
    Recommendation,
    RecommendationSet,
    apply_patch,
    recommendation_set_json_schema,
)
from grammar.schema import DesignTemplate
from twins.models import load_twin

EXAMPLE = Path(__file__).resolve().parents[1] / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"
CRADLE = DesignTemplate.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))
ZEN = load_twin("zenscreen")


def ids(t: DesignTemplate) -> list[str]:
    return [op.id for op in t.ops]


def param(t: DesignTemplate, name: str):
    return next(p for p in t.params if p.name == name)


def builds(t: DesignTemplate) -> bool:
    # needs CadQuery; machines without it skip the tests that build
    pytest.importorskip("cadquery")
    from grammar.compile import compile_template

    r = compile_template(t, {}, ZEN, 0.3)
    assert r.error is None, r.error
    return r.solid.isValid()


# each action


def test_set_param():
    t = apply_patch(CRADLE, {"action": "set_param", "name": "tilt", "value": 20})
    assert isinstance(t, DesignTemplate) and isinstance(t, PatchedTemplate)
    assert param(t, "tilt").default == 20 and t.notes == []
    assert builds(t)


def test_set_param_out_of_range_clamps_with_a_note():
    t = apply_patch(CRADLE, {"action": "set_param", "name": "tilt", "value": 40})
    assert param(t, "tilt").default == 25
    assert t.notes == ["set_param: tilt=40 is outside [0, 25], clamped to 25"]
    low = apply_patch(CRADLE, {"action": "set_param", "name": "wall", "value": -1})
    assert param(low, "wall").default == 2 and "clamped to 2" in low.notes[0]


def test_set_range_moves_the_default_in():
    t = apply_patch(CRADLE, {"action": "set_range", "name": "tilt", "min": 17, "max": 23})
    p = param(t, "tilt")
    assert (p.min, p.max, p.default) == (17, 23, 17)
    assert t.notes == ["set_range: tilt default 15 moved into the new range, now 17"]
    same = apply_patch(CRADLE, {"action": "set_range", "name": "len", "min": 60, "max": 150})
    assert param(same, "len").default == 120 and same.notes == []


def test_add_param_then_use_it():
    lip = {"name": "lip", "min": 1, "max": 8, "default": 3, "unit": "mm"}
    t = apply_patch(CRADLE, {"action": "add_param", "param": lip})
    assert t.params[-1].name == "lip" and len(t.params) == 8
    bigger = {"op": "box", "id": "walls", "size": ["$len", "@dev.y + 2*@clear + 2*$wall", "$slot_depth + $lip"],
              "at": [0, 0, "($slot_depth - $lip) / 2"], "centered": True}
    t = apply_patch(t, {"action": "replace_op", "id": "walls", "op": bigger})
    assert builds(t)


def test_replace_op_keeps_its_place():
    slot = {"op": "box", "id": "slot", "size": ["@dev.x + 2*@clear", "@dev.y + 3*@clear", "$slot_depth + 1"],
            "at": [0, 0, "($slot_depth + 1) / 2"], "centered": True}
    t = apply_patch(CRADLE, {"action": "replace_op", "id": "slot", "op": slot})
    assert ids(t) == ids(CRADLE) and t.ops[3].size[1] == "@dev.y + 3*@clear"
    assert builds(t)


def test_replace_op_fixes_dollar_and_at_typos_in_the_new_op():
    slot = {"op": "box", "id": "slot", "size": ["$dev.x + 2*$clear", "@dev.y + 2*@clear", "@slot_depth + 1"],
            "at": [0, 0, "(@slot_depth + 1) / 2"], "centered": True}
    t = apply_patch(CRADLE, {"action": "replace_op", "id": "slot", "op": slot})
    assert t.ops[3].size == ["@dev.x + 2*@clear", "@dev.y + 2*@clear", "$slot_depth + 1"]
    assert t.ops[3].at[2] == "($slot_depth + 1) / 2"
    assert t.notes == [
        "replace_op: op 3 'slot' size: $dev.x is now @dev.x (it is not a param)",
        "replace_op: op 3 'slot' size: $clear is now @clear (it is not a param)",
        "replace_op: op 3 'slot' size: @slot_depth is now $slot_depth (it is a param)",
        "replace_op: op 3 'slot' at: @slot_depth is now $slot_depth (it is a param)",
    ]
    assert builds(t)


def test_insert_ops_fixes_typos_in_the_new_ops_only():
    # an old op with the same typo stays as it was: the patch only vouches for what it adds
    data = CRADLE.model_dump(mode="json")
    data["ops"][0]["size"][0] = "@len"
    old = DesignTemplate.model_validate(data)
    rib = {"op": "box", "id": "rib", "size": ["@wall", "@base_d", "@nope + $clear"], "at": [0, 0, 0], "centered": True}
    t = apply_patch(old, {"action": "insert_ops", "after_id": "base", "ops": [rib]})
    assert t.ops[0].size[0] == "@len"
    # @nope is no param, so it is left for the compiler to report
    assert t.ops[1].size == ["$wall", "$base_d", "@nope + @clear"]
    assert [n.split(": ")[2] for n in t.notes] == [
        "@wall is now $wall (it is a param)", "@base_d is now $base_d (it is a param)",
        "$clear is now @clear (it is not a param)",
    ]


def test_a_param_added_by_an_earlier_patch_counts_for_the_typo_fix():
    lip = {"name": "lip", "min": 1, "max": 8, "default": 3, "unit": "mm"}
    t = apply_patch(CRADLE, {"action": "add_param", "param": lip})
    rib = {"op": "box", "id": "rib", "size": ["@lip", 5, 5], "at": [0, 0, 0], "centered": True}
    assert apply_patch(t, {"action": "insert_ops", "after_id": "base", "ops": [rib]}).ops[1].size[0] == "$lip"
    # without the param, @lip is just an unknown name
    assert apply_patch(CRADLE, {"action": "insert_ops", "after_id": "base", "ops": [rib]}).ops[1].size[0] == "@lip"


def test_insert_ops_in_the_middle():
    hole = {"op": "hole", "id": "base_hole", "target": "base_round", "at": [40, 0, 0], "radius": 3, "depth": 30, "axis": "Z"}
    t = apply_patch(CRADLE, {"action": "insert_ops", "after_id": "base_round", "ops": [hole]})
    assert ids(t)[:3] == ["base", "base_round", "base_hole"] and t.output == "stand" and t.notes == []
    assert builds(t)


def test_insert_ops_after_the_output_extends_the_design():
    fillet = {"op": "chamfer", "id": "stand_soft", "target": "stand", "selector": ">Z", "radius": 0.5}
    t = apply_patch(CRADLE, {"action": "insert_ops", "after_id": "stand", "ops": [fillet]})
    assert ids(t)[-1] == "stand_soft" and t.output == "stand_soft"
    assert t.notes == ["insert_ops: output moved from 'stand' to 'stand_soft'"]


def test_remove_op_once_nothing_uses_it():
    # union the unrounded base, so base_round is left unused and can go
    direct = {"op": "union", "id": "stand", "a": "base", "b": "channel_up"}
    t = apply_patch(CRADLE, {"action": "replace_op", "id": "stand", "op": direct})
    t = apply_patch(t, {"action": "remove_op", "id": "base_round"})
    assert "base_round" not in ids(t) and len(t.ops) == len(CRADLE.ops) - 1
    assert builds(t)


def test_set_pose():
    pose = {"at": [0, 5, "$base_h + $wall"], "rotate_deg": ["-$tilt", 0, 0]}
    t = apply_patch(CRADLE, {"action": "set_pose", "device_pose": pose})
    assert t.device_pose.at[1] == 5


def test_set_pose_fixes_dollar_and_at_typos_in_the_new_pose():
    pose = {"at": [0, "$dev.y / 2", "@base_h + @wall + $clear"], "rotate_deg": ["-@tilt", 0, 0]}
    t = apply_patch(CRADLE, {"action": "set_pose", "device_pose": pose})
    assert t.device_pose.at == [0, "@dev.y / 2", "$base_h + $wall + @clear"]
    assert t.device_pose.rotate_deg == ["-$tilt", 0, 0]
    assert t.notes == [
        "set_pose: device_pose at: $dev.y is now @dev.y (it is not a param)",
        "set_pose: device_pose at: @base_h is now $base_h (it is a param)",
        "set_pose: device_pose at: @wall is now $wall (it is a param)",
        "set_pose: device_pose at: $clear is now @clear (it is not a param)",
        "set_pose: device_pose rotate_deg: @tilt is now $tilt (it is a param)",
    ]
    # only the pose: the ops are the cradle's own, and the input is untouched
    assert t.ops == CRADLE.ops and CRADLE.device_pose.rotate_deg == ["-$tilt", 0, 0]
    assert builds(t)


def test_set_pose_leaves_an_unknown_name_and_a_clean_pose_alone():
    # @nope is no param, so it stays for the compiler to report
    odd = apply_patch(CRADLE, {"action": "set_pose", "device_pose": {"at": [0, 0, "@nope"], "rotate_deg": [0, 0, 0]}})
    assert odd.device_pose.at[2] == "@nope" and odd.notes == []
    clean = apply_patch(CRADLE, {"action": "set_pose", "device_pose": {"at": [0, 0, "@dev.z / 2"], "rotate_deg": [0, 0, 0]}})
    assert clean.device_pose.at[2] == "@dev.z / 2" and clean.notes == []


def test_a_patch_that_brings_no_pose_leaves_a_pose_typo_alone():
    # the old pose is not this patch's business, the same way old ops aren't
    data = CRADLE.model_dump(mode="json")
    data["device_pose"]["at"][2] = "@base_h + $wall"
    old = DesignTemplate.model_validate(data)
    t = apply_patch(old, {"action": "set_param", "name": "tilt", "value": 20})
    assert t.device_pose.at[2] == "@base_h + $wall" and t.notes == []


# errors


@pytest.mark.parametrize(
    "patch, reason",
    [
        ({"action": "set_param", "name": "height", "value": 3}, "set_param: unknown param 'height' (params: len, base_d"),
        ({"action": "set_range", "name": "height", "min": 1, "max": 2}, "set_range: unknown param 'height'"),
        ({"action": "set_range", "name": "tilt", "min": 20, "max": 10}, "set_range: min 20 is above max 10 for 'tilt'"),
        ({"action": "add_param", "param": {"name": "wall", "min": 1, "max": 2, "default": 1, "unit": "mm"}},
         "add_param: param 'wall' already exists"),
        ({"action": "replace_op", "id": "nope", "op": {"op": "box", "id": "nope", "size": [1, 1, 1], "at": [0, 0, 0], "centered": True}},
         "replace_op: unknown op id 'nope'"),
        ({"action": "remove_op", "id": "nope"}, "remove_op: unknown op id 'nope'"),
        ({"action": "remove_op", "id": "stand"}, "remove_op: 'stand' is the output"),
        ({"action": "remove_op", "id": "slot"}, "remove_op: 'slot' is still used by ['channel']"),
        ({"action": "insert_ops", "after_id": "nope", "ops": [{"op": "box", "id": "x", "size": [1, 1, 1], "at": [0, 0, 0], "centered": True}]},
         "insert_ops: unknown op id 'nope'"),
        ({"action": "insert_ops", "after_id": "base", "ops": [{"op": "box", "id": "slot", "size": [1, 1, 1], "at": [0, 0, 0], "centered": True}]},
         "insert_ops: duplicate op ids ['slot']"),
        ({"action": "insert_ops", "after_id": "base", "ops": [
            {"op": "box", "id": "x", "size": [1, 1, 1], "at": [0, 0, 0], "centered": True},
            {"op": "box", "id": "x", "size": [2, 2, 2], "at": [0, 0, 0], "centered": True}]},
         "insert_ops: duplicate op ids ['x']"),
        # a new op that points at something only built later
        ({"action": "insert_ops", "after_id": "base", "ops": [{"op": "translate", "id": "early", "target": "stand", "vector": [0, 0, 1]}]},
         "insert_ops: op 1 'early' target refers to 'stand', which only comes later"),
        # renaming an op others still use leaves them dangling
        ({"action": "replace_op", "id": "walls", "op": {"op": "box", "id": "walls2", "size": [1, 1, 1], "at": [0, 0, 0], "centered": True}},
         "replace_op: op 4 'channel' a refers to 'walls', which no op has"),
        ({"action": "replace_op", "id": "stand", "op": {"op": "union", "id": "stand2", "a": "base_round", "b": "channel_up"}},
         "replace_op: 'stand' is the output, so the new op must keep that id"),
        ({"action": "set_pose", "device_pose": {"at": [0, 0, "$lift"], "rotate_deg": [0, 0, 0]}},
         "set_pose: expressions use unknown params ['$lift']"),
        ({"action": "explode"}, "not a valid patch"),
    ],
)
def test_errors_have_clear_reasons(patch, reason):
    with pytest.raises(PatchError) as e:
        apply_patch(CRADLE, patch)
    assert str(e.value).startswith(reason), str(e.value)


def _box(id_: str) -> dict:
    return {"op": "box", "id": id_, "size": [1, 1, 1], "at": [0, 0, 0], "centered": True}


def test_at_most_25_ops_and_8_params():
    t = CRADLE
    for n in range(2):
        t = apply_patch(t, {"action": "insert_ops", "after_id": "base", "ops": [_box(f"b{n}_{k}") for k in range(6)]})
    assert len(t.ops) == 20
    with pytest.raises(PatchError, match="would have 26 ops, the most allowed is 25"):
        apply_patch(t, {"action": "insert_ops", "after_id": "base", "ops": [_box(f"c{k}") for k in range(6)]})
    # the cradle has 7 params: an 8th fits, a 9th doesn't
    p = {"min": 1, "max": 2, "default": 1, "unit": "mm"}
    t = apply_patch(CRADLE, {"action": "add_param", "param": {"name": "eight", **p}})
    with pytest.raises(PatchError, match="would have 9 params, the most allowed is 8"):
        apply_patch(t, {"action": "add_param", "param": {"name": "nine", **p}})


def test_apply_patch_never_changes_its_input():
    before = CRADLE.model_dump()
    patches = [
        {"action": "set_param", "name": "tilt", "value": 40},
        {"action": "set_range", "name": "tilt", "min": 17, "max": 23},
        {"action": "add_param", "param": {"name": "lip", "min": 1, "max": 8, "default": 3, "unit": "mm"}},
        {"action": "replace_op", "id": "slot", "op": _box("slot")},
        {"action": "insert_ops", "after_id": "stand", "ops": [{"op": "translate", "id": "up", "target": "stand", "vector": [0, 0, 1]}]},
        {"action": "set_pose", "device_pose": {"at": [1, 2, 3], "rotate_deg": [0, 0, 0]}},
        {"action": "remove_op", "id": "slot"},  # fails, which must not leave anything half-done either
    ]
    for patch in patches:
        try:
            out = apply_patch(CRADLE, patch)
            assert out is not CRADLE and out.model_dump() != before
        except PatchError:
            pass
        assert CRADLE.model_dump() == before
    assert not isinstance(CRADLE, PatchedTemplate)


def test_patched_template_serializes_like_a_design_template():
    t = apply_patch(CRADLE, {"action": "set_param", "name": "tilt", "value": 40})
    again = DesignTemplate.model_validate_json(t.model_dump_json())
    assert again.model_dump() == t.model_dump() and "notes" not in t.model_dump()


# contract and schema


def test_patch_op_is_discriminated_on_action():
    adapter = TypeAdapter(PatchOp)
    assert adapter.validate_python({"action": "remove_op", "id": "x"}).action == "remove_op"
    with pytest.raises(ValidationError):
        adapter.validate_python({"kind": "remove_op", "id": "x"})


@pytest.mark.parametrize("evidence, ok", [
    ("check:collision", True), ("check:orientation", True), ("check:retained", True), ("check:material", True),
    ("render:iso", True),
    ("spec", True),
    # names that look right but aren't real checks or views
    ("check:tilt_deg", False), ("check:volume_mm", False), ("render:back", False), ("check:", False),
    ("check:Collision", False), ("vibes", False),
])
def test_evidence_is_one_of_the_real_checks_or_views(evidence, ok):
    rec = {"kind": "fix", "issue": "collision 38 mm3 on +X", "evidence": evidence,
           "change": {"action": "set_param", "name": "wall", "value": 3}, "expected": "no collision", "confidence": 0.7}
    if ok:
        assert Recommendation.model_validate(rec).evidence == evidence
    else:
        with pytest.raises(ValidationError):
            Recommendation.model_validate(rec)


def _arrays(node):
    if isinstance(node, dict):
        if node.get("type") == "array":
            yield node
        for value in node.values():
            yield from _arrays(value)
    elif isinstance(node, list):
        for item in node:
            yield from _arrays(item)


def test_exported_schema_is_flat_and_bounded():
    schema = recommendation_set_json_schema()
    text = json.dumps(schema)
    for banned in ("$ref", "$defs", "oneOf", "discriminator"):
        assert banned not in text
    assert json.loads(text) == schema
    for arr in _arrays(schema):
        assert "maxItems" in arr, arr
    rec = schema["properties"]["recommendations"]["items"]["properties"]
    assert len(rec["evidence"]["enum"]) == 16 and {"check:orientation", "check:retained"} <= set(rec["evidence"]["enum"])
    change = rec["change"]
    actions = {branch["properties"]["action"]["const"] for branch in change["anyOf"]}
    assert actions == {"set_param", "set_range", "add_param", "replace_op", "insert_ops", "remove_op", "set_pose"}
    print(f"RecommendationSet schema: {len(text.encode('utf-8'))} bytes")


def test_a_recommendation_set_round_trips():
    data = {
        "summary": "use less material",
        "recommendations": [
            {"kind": "improve", "issue": "base is 59 mm deep, 47.4 g", "evidence": "check:stable",
             "change": {"action": "set_param", "name": "base_d", "value": 55}, "expected": "about 3 g lighter", "confidence": 0.6},
        ],
    }
    rs = RecommendationSet.model_validate_json(json.dumps(data))
    assert apply_patch(CRADLE, rs.recommendations[0].change).params[1].default == 55
