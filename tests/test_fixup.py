import copy
import json
from pathlib import Path

import pytest

from grammar.exprs import ExprError, eval_val
from grammar.fixup import TemplateError, tidy_template
from grammar.patch import PatchError, apply_patch
from grammar.schema import DesignTemplate

EXAMPLE = Path(__file__).resolve().parents[1] / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"


@pytest.fixture
def example() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def _box(op_id: str) -> dict:
    return {"op": "box", "id": op_id, "size": [10, 10, 10], "at": [0, 0, 0], "centered": True}


def _small(ops: list[dict], output: str) -> dict:
    return {
        "strategy": "test",
        "params": [{"name": "wall", "min": 2, "max": 6, "default": 3, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
        "ops": ops,
        "output": output,
    }


def test_valid_template_comes_back_unchanged(example):
    before = copy.deepcopy(example)
    tidied, fixes = tidy_template(example)
    assert fixes == []
    assert tidied == before
    assert example == before


def test_duplicate_ids_renamed_and_later_refs_follow():
    # "base" is reused like a variable: the cut's own refs mean the box, later refs mean the cut
    t = _small(
        [
            _box("base"),
            _box("slot"),
            {"op": "cut", "id": "base", "a": "base", "b": "slot"},
            {"op": "fillet", "id": "round", "target": "base", "selector": "|Z", "radius": 1},
            {"op": "translate", "id": "base", "target": "round", "vector": [0, 0, 5]},
        ],
        output="base",
    )
    tidied, fixes = tidy_template(t)
    ops = tidied["ops"]
    assert [op["id"] for op in ops] == ["base", "slot", "base_2", "round", "base_3"]
    assert ops[2]["a"] == "base"
    assert ops[3]["target"] == "base_2"
    assert tidied["output"] == "base_3"
    assert len(fixes) == 3
    DesignTemplate.model_validate(tidied)


def test_renamed_id_skips_taken_names_and_fits_the_id_limit():
    long = "a" * 24
    t = _small([_box("p"), _box("p"), _box("p_2"), _box(long), _box(long)], output="p_2")
    tidied, _ = tidy_template(t)
    assert [op["id"] for op in tidied["ops"]] == ["p", "p_3", "p_2", long, "a" * 22 + "_2"]
    DesignTemplate.model_validate(tidied)


def test_missing_output_set_to_last_op():
    t = _small([_box("a"), _box("b")], output="stand")
    tidied, fixes = tidy_template(t)
    assert tidied["output"] == "b"
    assert len(fixes) == 1 and "stand" in fixes[0]
    DesignTemplate.model_validate(tidied)


def test_default_clamped_into_range(example):
    example["params"][5]["default"] = 40
    example["params"][0]["default"] = 10
    tidied, fixes = tidy_template(example)
    assert tidied["params"][5]["default"] == 25
    assert tidied["params"][0]["default"] == 60
    assert len(fixes) == 2
    DesignTemplate.model_validate(tidied)


def test_reversed_min_max_swapped(example):
    example["params"][5].update(min=25, max=0, default=15)
    tidied, fixes = tidy_template(example)
    assert (tidied["params"][5]["min"], tidied["params"][5]["max"], tidied["params"][5]["default"]) == (0, 25, 15)
    assert len(fixes) == 1 and "swapped" in fixes[0]
    DesignTemplate.model_validate(tidied)


def test_input_is_not_changed():
    t = _small([_box("a"), _box("a")], output="x")
    before = copy.deepcopy(t)
    tidy_template(t)
    assert t == before


def _typos(*size, params=("wall", "clip_d"), pose_at=(0, 0, 0)) -> dict:
    t = _small([{"op": "box", "id": "lip", "size": list(size), "at": [0, 0, 0], "centered": True}], output="lip")
    t["params"] = [{"name": n, "min": 2, "max": 6, "default": 3, "unit": "mm"} for n in params]
    t["device_pose"]["at"] = list(pose_at)
    return t


def test_at_sign_on_a_param_becomes_a_dollar():
    tidied, fixes = tidy_template(_typos("@dev.y + @clip_d + $wall", 10, 10))
    assert tidied["ops"][0]["size"][0] == "@dev.y + $clip_d + $wall"
    assert fixes == ["op 0 'lip' size: @clip_d is now $clip_d (it is a param)"]
    template = DesignTemplate.model_validate(tidied)
    assert eval_val(template.ops[0].size[0], {"wall": 3, "clip_d": 4}, (150, 10, 51), 0.3) == 17


def test_real_device_refs_are_left_alone():
    t = _typos("@dev.x", "@dev.y + 2*@clear", "max(@dev.z, $wall)")
    tidied, fixes = tidy_template(t)
    assert fixes == [] and tidied == t


def test_unknown_at_name_is_left_for_the_compiler_to_report():
    tidied, fixes = tidy_template(_typos("@foo + $wall", 10, 10))
    assert fixes == [] and tidied["ops"][0]["size"][0] == "@foo + $wall"
    with pytest.raises(ExprError):
        eval_val("@foo + $wall", {"wall": 3, "clip_d": 4}, (150, 10, 51), 0.3)


def test_dollar_on_device_sizes_and_clearance_becomes_an_at_sign():
    tidied, fixes = tidy_template(_typos("$dev.x + 2*$clear", "$dev.y", 10, pose_at=(0, 0, "$dev.z / 2")))
    assert tidied["ops"][0]["size"][:2] == ["@dev.x + 2*@clear", "@dev.y"]
    assert tidied["device_pose"]["at"][2] == "@dev.z / 2"
    assert fixes == [
        "device_pose at: $dev.z is now @dev.z (it is not a param)",
        "op 0 'lip' size: $dev.x is now @dev.x (it is not a param)",
        "op 0 'lip' size: $clear is now @clear (it is not a param)",
        "op 0 'lip' size: $dev.y is now @dev.y (it is not a param)",
    ]
    DesignTemplate.model_validate(tidied)


def test_only_whole_names_are_rewritten():
    # @wall_t and $clearance only start like a param and @clear; @dev.xy is not a device axis
    t = _typos("@wall_t + $clearance", "@dev.xy", "@clip_d2", params=("wall", "clip_d", "clearance"))
    tidied, fixes = tidy_template(t)
    assert fixes == [] and tidied == t


def test_a_param_really_called_clear_keeps_its_dollar():
    t = _typos("$clear + @clear", 10, 10, params=("wall", "clear"))
    tidied, fixes = tidy_template(t)
    assert fixes == [] and tidied == t


def test_one_note_per_typo_in_a_value_and_names_are_not_touched():
    t = _typos("@wall + 2*@wall", 10, 10)
    t["ops"].append({"op": "translate", "id": "moved", "target": "lip", "vector": ["@clip_d", 0, 0]})
    tidied, fixes = tidy_template(t)
    assert tidied["ops"][0]["size"][0] == "$wall + 2*$wall"
    assert tidied["ops"][1] == {"op": "translate", "id": "moved", "target": "lip", "vector": ["$clip_d", 0, 0]}
    assert fixes == [
        "op 0 'lip' size: @wall is now $wall (it is a param)",
        "op 1 'moved' vector: @clip_d is now $clip_d (it is a param)",
    ]


def test_ref_fixes_never_change_the_input():
    t = _typos("@dev.y + @clip_d + $wall", "$dev.x", "$clear", pose_at=("@wall", 0, 0))
    before = copy.deepcopy(t)
    tidied, fixes = tidy_template(t)
    assert t == before and tidied != before and len(fixes) == 4


def _union(op_id: str, a: str, b: str) -> dict:
    return {"op": "union", "id": op_id, "a": a, "b": b}


def _move(op_id: str, target: str) -> dict:
    return {"op": "translate", "id": op_id, "target": target, "vector": [5, 0, 0]}


def _used_before_made() -> dict:
    # op 5 'unit1' uses 'translate1', which is only made at op 6
    return _small(
        [_box("base"), _box("post"), _box("arm"), _union("u0", "base", "post"), _box("lip"),
         _union("unit1", "u0", "translate1"), _move("translate1", "arm")],
        output="unit1",
    )


def test_op_used_before_it_is_made_is_reordered():
    t = _used_before_made()
    # the crash this fixes: the template validates, then any patch refuses it
    with pytest.raises(PatchError, match="op 5 'unit1' b refers to 'translate1', which only comes later"):
        apply_patch(DesignTemplate.model_validate(t), {"action": "set_param", "name": "wall", "value": 4})

    tidied, fixes = tidy_template(t)
    assert [op["id"] for op in tidied["ops"]] == ["base", "post", "arm", "u0", "lip", "translate1", "unit1"]
    assert fixes == ["ops were out of order: 'unit1' moved from op 5 to op 6"]
    assert tidied["output"] == "unit1"
    # the ops themselves are untouched, only their order
    assert sorted(tidied["ops"], key=lambda op: op["id"]) == sorted(t["ops"], key=lambda op: op["id"])
    template = DesignTemplate.model_validate(tidied)
    assert apply_patch(template, {"action": "set_param", "name": "wall", "value": 4}).params[0].default == 4


def test_reordered_template_compiles():
    pytest.importorskip("cadquery")
    from grammar.compile import compile_template
    from twins.models import load_twin

    tidied, _ = tidy_template(_used_before_made())
    r = compile_template(tidied, {}, load_twin("gx10"), 0.3)
    assert r.error is None and r.solid.isValid()
    assert compile_template(_used_before_made(), {}, load_twin("gx10"), 0.3).error == "op 5 union: unknown ref 'translate1'"


def test_reorder_moves_as_few_ops_as_it_can():
    # one op made too late and used by three others: only that one moves
    late = _small([_box("a"), _move("m1", "base"), _move("m2", "base"), _union("u", "m1", "m2"), _box("base")], output="u")
    tidied, fixes = tidy_template(late)
    assert [op["id"] for op in tidied["ops"]] == ["a", "base", "m1", "m2", "u"]
    assert fixes == ["ops were out of order: 'base' moved from op 4 to op 1"]

    # a design written back to front
    back = _small([_union("top", "mid", "c"), _move("mid", "a"), _box("c"), _box("a")], output="top")
    tidied, fixes = tidy_template(back)
    assert [op["id"] for op in tidied["ops"]] == ["c", "a", "mid", "top"]
    assert len(fixes) == 2
    DesignTemplate.model_validate(tidied)


def test_ops_in_a_circle_raise_a_clear_error():
    # left alone, the loop's first set_param on this template raised PatchError and crashed the lineage;
    # raised here, chat_json hands the reason back to the designer for its one retry
    loop = _small([_box("base"), _move("m1", "m2"), _move("m2", "m1"), _union("u", "base", "m3"), _move("m3", "base")],
                  output="u")
    # only the circle is named: 'u' needs 'base' and 'm3', which can both be made
    with pytest.raises(TemplateError, match="ops 'm1', 'm2' use each other in a circle"):
        tidy_template(loop)
    itself = _small([_box("base"), _move("m", "m")], output="m")
    with pytest.raises(TemplateError, match="ops 'm' use each other in a circle"):
        tidy_template(itself)


def test_ref_to_a_missing_op_raises_a_clear_error():
    t = _small([_union("u", "base", "ghost"), _box("base")], output="u")
    with pytest.raises(TemplateError, match="op 0 'u' b refers to 'ghost', which no op has"):
        tidy_template(t)


# the overnight crashes (runs.jsonl, L1 at 27bd55d and E3 at dee2387). run_eval saved no templates, so each is
# rebuilt to give exactly the logged PatchError; the lineage crashed in search/loop.py's _centered (set_param)
def _set_wall(t: dict):
    return apply_patch(DesignTemplate.model_validate(t), {"action": "set_param", "name": "wall", "value": 4})


def test_logged_forward_ref_crash_is_reordered():
    t = _small([_box("base"), _box("back"), _box("lip"), _union("part", "union_base_back", "lip"),
                _union("union_base_back", "base", "back")], output="part")
    with pytest.raises(PatchError, match="set_param: op 3 'part' a refers to 'union_base_back', which only comes later"):
        _set_wall(t)
    tidied, _ = tidy_template(t)
    assert [op["id"] for op in tidied["ops"]][-2:] == ["union_base_back", "part"]
    assert _set_wall(tidied).params[0].default == 4


def test_logged_missing_op_crash_raises_a_clear_error():
    t = _small([_box("base"), _box("rim"), _union("tray", "base", "rim"), _box("hollow"), _move("hollow_up", "hollow"),
                {"op": "cut", "id": "bottom_hollow", "a": "tray", "b": "box"}], output="bottom_hollow")
    with pytest.raises(PatchError, match="op 5 'bottom_hollow' b refers to 'box', which no op has"):
        _set_wall(t)
    with pytest.raises(TemplateError, match="op 5 'bottom_hollow' b refers to 'box', which no op has"):
        tidy_template(t)


def test_logged_unknown_param_crash_raises_a_clear_error():
    t = _small([{"op": "box", "id": "rim", "size": ["@dev.x + 2*$rim_th", 10, "$wall"], "at": [0, 0, 0],
                 "centered": True}], output="rim")
    with pytest.raises(PatchError, match=r"expressions use unknown params \['\$rim_th'\]"):
        _set_wall(t)
    with pytest.raises(TemplateError, match=r"expressions use unknown params \['\$rim_th'\]"):
        tidy_template(t)


def test_whatever_tidy_returns_can_be_patched(example):
    # the promise the loop relies on: no template that leaves tidy_template makes apply_patch refuse it for refs
    for t in (example, _used_before_made(), _small([_box("base"), _move("m", "base")], output="m")):
        tidied, _ = tidy_template(t)
        apply_patch(DesignTemplate.model_validate(tidied), {"action": "set_param", "name": tidied["params"][0]["name"],
                                                            "value": tidied["params"][0]["default"]})


def test_duplicate_ids_are_renamed_before_ops_are_reordered():
    # "part" is reused; the union's forward ref means the first one, so the union goes after it
    t = _small([_box("base"), _union("u", "base", "part"), _box("part"), _move("part", "u")], output="part")
    tidied, fixes = tidy_template(t)
    assert [op["id"] for op in tidied["ops"]] == ["base", "part", "u", "part_2"]
    assert tidied["ops"][3]["target"] == "u" and tidied["output"] == "part_2"
    assert fixes[-1] == "ops were out of order: 'u' moved from op 1 to op 2"
    DesignTemplate.model_validate(tidied)


def test_reordering_never_changes_the_input():
    t = _used_before_made()
    before = copy.deepcopy(t)
    tidied, _ = tidy_template(t)
    assert t == before and tidied != before


def test_a_vector_written_inside_one_expression_is_split_into_its_places():
    # exactly as Qwen wrote them in a live run (run_147038ab): the rest of the vector in one string, then filler
    arm = {"op": "cylinder", "id": "arm", "radius": 2.5, "height": 15, "axis": "Z",
           "at": ["$wall / 2 + 2.5, 0, $wall / 2", 0.0, "$wall / 2"]}
    eye = {"op": "cylinder", "id": "eye", "radius": 2, "height": 1, "axis": "Y",
           "at": [-3.0, "$wall / 2 + 0.5, $wall + 7", 0.0]}
    t = _small([_box("body"), arm, eye, {"op": "union", "id": "u", "a": "body", "b": "arm"},
                {"op": "union", "id": "v", "a": "u", "b": "eye"}], output="v")
    tidied, fixes = tidy_template(t)
    assert tidied["ops"][1]["at"] == ["$wall / 2 + 2.5", 0.0, "$wall / 2"]
    assert tidied["ops"][2]["at"] == [-3.0, "$wall / 2 + 0.5", "$wall + 7"]
    assert len(fixes) == 2 and "held 3 values in one expression" in fixes[0]
    DesignTemplate.model_validate(tidied)


def test_commas_inside_min_and_max_are_left_alone():
    box = {"op": "box", "id": "b", "size": ["min($wall, 4)", 10, "max(2, $wall) + 1"], "at": [0, 0, 0], "centered": True}
    tidied, fixes = tidy_template(_small([box], output="b"))
    assert tidied["ops"][0]["size"] == ["min($wall, 4)", 10, "max(2, $wall) + 1"] and fixes == []


def test_changes_cut_from_the_same_body_are_chained_so_all_of_them_reach_the_part():
    # as Qwen wrote it in a live run (run_054fd2c6): three holes and a fillet, each made from the plain block
    holes = [{"op": "hole", "id": f"h{k}", "target": "block", "at": [x, 0, 5], "radius": 7.5, "depth": 20, "axis": "Z"}
             for k, x in enumerate((-30, 0, 30))]
    t = _small([{"op": "box", "id": "block", "size": [100, 30, 10], "at": [0, 0, 5], "centered": True}, *holes,
                {"op": "fillet", "id": "round", "target": "block", "selector": "|Z", "radius": 1}], output="round")
    tidied, fixes = tidy_template(t)
    assert [op.get("target") for op in tidied["ops"][1:]] == ["block", "h0", "h1", "h2"] and len(fixes) == 3
    from checks.sizes import _read
    from grammar.compile import compile_template

    built = compile_template(DesignTemplate.model_validate(tidied), {}, None, 0.3)
    # all three holes are in the built part now
    assert built.error is None and [2 * r.radius for r in _read(built.solid).rounds if r.concave] == [15, 15, 15]


def test_a_change_that_is_used_elsewhere_is_left_as_a_branch():
    t = _small([{"op": "box", "id": "block", "size": [40, 40, 10], "at": [0, 0, 5], "centered": True},
                {"op": "hole", "id": "h0", "target": "block", "at": [0, 0, 5], "radius": 3, "depth": 20, "axis": "Z"},
                {"op": "hole", "id": "h1", "target": "block", "at": [10, 0, 5], "radius": 3, "depth": 20, "axis": "Z"},
                {"op": "union", "id": "both", "a": "h0", "b": "h1"}], output="both")
    tidied, fixes = tidy_template(t)
    assert tidied["ops"][2]["target"] == "block" and fixes == []
