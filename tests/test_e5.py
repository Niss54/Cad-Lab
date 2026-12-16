import json
from pathlib import Path

import numpy as np
import pytest

from eval import e5, metrics

ROOT = Path(__file__).resolve().parents[1]


def test_the_subset_is_40_ids_chosen_the_same_way_every_time():
    ids = [f"{i:08d}" for i in range(200)]
    chosen = e5.choose_subset(ids)
    assert len(chosen) == 40 == len(set(chosen)) and set(chosen) <= set(ids)
    # the order the ids arrive in doesn't matter, and it is random.Random(0) over the sorted names
    assert e5.choose_subset(ids[::-1]) == chosen
    import random

    assert chosen == random.Random(0).sample(sorted(ids), 40)
    saved = json.loads((ROOT / "eval" / "cadprompt" / "subset.json").read_text(encoding="utf-8"))
    assert saved["n"] == 40 == len(saved["ids"]) and saved["seed"] == 0 and saved["prompts_in_dataset"] == 200
    assert saved["source"] == e5.SOURCE and len(saved["commit"]) == 40 and saved["prompt_file"] == e5.PROMPT_FILE


def test_sizes_are_read_from_the_prompt_in_mm():
    prompt = "Create a cylinder with a height of 1.5 units and a radius of 0.014425 units. Rotate it 90 degrees."
    assert e5.stated_mm(prompt) == [150.0, pytest.approx(1.4425)]
    assert e5.stated_mm("Create a very long cylinder.") == []
    # a bare number or an angle is not a size
    assert e5.stated_mm("Make 3 holes, each 1 unit apart, tilted 45 degrees") == [100.0]


def test_the_kept_sample_is_the_valid_one_closest_to_the_stated_sizes():
    def sample(valid, **params):
        return {"valid": valid, "params": params, "bbox": [params.get("w", 0), params.get("h", 0), 5.0] if valid else []}

    samples = [sample(True, w=80, h=50), sample(True, w=75, h=40), sample(False, w=75, h=41), sample(True, w=75.5, h=40.5)]
    assert e5.pick_sample(samples, [75.0, 40.0]) == 1
    # nothing stated: the defaults; defaults that don't build: the first sample that does
    assert e5.pick_sample(samples, []) == 0
    assert e5.pick_sample([sample(False, w=1), sample(True, w=2)], []) == 1
    # a tie goes to the defaults, and no valid sample means no design
    assert e5.pick_sample([sample(True, w=80, h=50), sample(True, w=80, h=50)], [80.0]) == 0
    assert e5.pick_sample([sample(False, w=1)], [1.0]) is None


def test_chamfer_is_zero_for_the_same_points_and_grows_with_distance():
    rng = np.random.default_rng(0)
    a = rng.random((500, 3))
    assert e5.chamfer(a, a) == 0.0
    assert e5.chamfer(a, a + [0.1, 0, 0]) == pytest.approx(e5.chamfer(a + [0.1, 0, 0], a))
    assert 0 < e5.chamfer(a, a + [0.01, 0, 0]) < e5.chamfer(a, a + [0.1, 0, 0]) <= 0.1 + 1e-9
    # two single points: both directions give their distance
    assert e5.chamfer(np.array([[0.0, 0, 0]]), np.array([[3.0, 4, 0]])) == pytest.approx(5.0)


def test_an_expert_script_gets_one_line_added_and_nothing_changed():
    script = "import cadquery as cq\npart = cq.Workplane('XY').box(1, 2, 3)\ncq.exporters.export(part, 'Ground_Truth.stl')\n"
    code, why = e5.with_result(script)
    assert why is None and code.startswith(script.rstrip()) and code.endswith("\nresult = part\n")
    assert e5.with_result("import cadquery as cq\npart = 1\n") == (None, "the script has no cq.exporters.export(...) line")


def test_both_modes_get_the_same_request_and_the_same_scale():
    assert e5.brief("  Make a cube of 1 unit. ") == "Request: Make a cube of 1 unit."
    assert "1 unit = 100 mm" in e5.freeform_system() and "There is no device" in e5.freeform_system()
    assert "```python" in e5.freeform_system() and "result" in e5.freeform_system()


def test_e5_rows_are_summed_up_per_mode_over_prompts():
    rows = []
    for i in range(6):
        rows.append({"experiment": "E5", "condition": "grammar", "task": f"p{i}", "seed": 0, "valid_solid": i < 4,
                     "chamfer": 0.01 * (i + 1) if i < 4 else None, "tokens_out": 400, "seconds": 20.0,
                     "fail_tag": None if i < 4 else "compile"})
        rows.append({"experiment": "E5", "condition": "freeform", "task": f"p{i}", "seed": 0, "valid_solid": i < 3,
                     "chamfer": 0.05 if i < 3 else None, "tokens_out": 900, "seconds": 40.0,
                     "fail_tag": None if i < 3 else ("timeout" if i == 3 else "compile")})
    got = {(s["condition"], s["metric"]): s for s in metrics.summarize(rows, n_boot=500)}
    assert got[("grammar", "valid_solid_rate")]["value"] == pytest.approx(4 / 6) and got[("grammar", "valid_solid_rate")]["n_tasks"] == 6
    assert got[("grammar", "chamfer_median")]["value"] == pytest.approx(0.025) and got[("grammar", "chamfer_median")]["n_runs"] == 4
    assert got[("grammar", "chamfer_median")]["ci_lo"] <= 0.025 <= got[("grammar", "chamfer_median")]["ci_hi"]
    assert got[("freeform", "chamfer_median")]["value"] == pytest.approx(0.05) and got[("freeform", "tokens_per_design")]["value"] == 900
    # E5 has no fit checks, so it never reports a solved rate
    assert not any(metric == "solved_rate" for _, metric in got)
    tags = {(f["condition"], f["tag"]): f["count"] for f in metrics.failure_counts(rows)}
    assert tags == {("grammar", "compile"): 2, ("freeform", "compile"): 2, ("freeform", "timeout"): 1}
    assert metrics.bootstrap_median([]) == (None, None, None) and metrics.bootstrap_median([0.3]) == (0.3, None, None)


def test_e4_rows_get_their_timed_measures_in_the_summary():
    rows = []
    for task in ("a", "b"):
        for seed in (0, 1):
            for condition, wall, both in (("overlap_on", 100.0, 0.4), ("overlap_off", 130.0, 0.0)):
                rows.append({"experiment": "E4", "condition": condition, "task": task, "seed": seed, "n": 8, "max_iters": 1,
                             "k": 64, "budget_s": 300.0, "solved": True, "time_to_first_pass_s": wall / 2, "seconds": wall,
                             "all_checked_s": wall - 5, "templates_done_s": wall - 20, "first_pass_checked_s": wall / 2 - 3,
                             "gpu_busy_share": 0.8, "cpu_busy_share": 0.5, "both_busy_share": both,
                             "tok_per_s_generating": 60.0, "checks_per_s_checking": 30.0, "lineages": []})
    got = {(s["condition"], s["metric"]): s for s in metrics.summarize(rows, n_boot=200)}
    assert got[("overlap_on", "all_checked_s")]["value"] == 95.0 and got[("overlap_off", "all_checked_s")]["value"] == 125.0
    assert got[("overlap_on", "both_busy_share")]["value"] == pytest.approx(0.4) and got[("overlap_off", "both_busy_share")]["n_runs"] == 4
    assert got[("overlap_on", "seconds")]["n_tasks"] == 2
    # a run with no telemetry is left out of that mean, not counted as zero
    rows[0]["gpu_busy_share"] = None
    again = {(s["condition"], s["metric"]): s for s in metrics.summarize(rows, n_boot=200)}
    assert again[("overlap_on", "gpu_busy_share")]["n_runs"] == 3 and again[("overlap_on", "gpu_busy_share")]["value"] == pytest.approx(0.8)


def test_the_grammar_example_builds_and_the_prompt_keeps_e1s_grammar_text():
    pytest.importorskip("cadquery")
    from eval import e1
    from grammar.compile import compile_template
    from grammar.schema import DesignTemplate

    template = DesignTemplate.model_validate(e5.GRAMMAR_EXAMPLE)
    assert compile_template(template, {}, e5._null_twin(), 0.0).solid is not None
    system = e5.grammar_system()
    assert "polygon_extrude" in system and "never use @dev" in system and "1 unit = 100 mm" in system
    assert "hold a real device" not in system and json.dumps(e5.GRAMMAR_EXAMPLE) in system
    full = e1.grammar_system()
    assert full[full.index("A DesignTemplate has:"):full.index("Example, for a different device")] in system


def test_a_template_is_swept_and_scored_against_itself(tmp_path):
    pytest.importorskip("cadquery")
    import cadquery as cq

    # the example's own sizes, stated: the defaults are the closest sample, and its points match a box with a hole
    got = e5.grammar_job(json.dumps(e5.GRAMMAR_EXAMPLE), [80.0, 50.0, 6.0, 8.0])
    assert got["valid"] and got["picked"] == 0 and got["defaults_valid"] and got["n_valid"] == e5.SWEEP_K + 1
    assert got["bbox"] == pytest.approx([80, 50, 6]) and np.array(got["points"]).shape == (e5.N_POINTS, 3)
    # normalized: centered, and no point further than half the bbox diagonal (which is 1)
    points = np.array(got["points"])
    assert np.abs(points.mean(axis=0)).max() < 0.05 and np.linalg.norm(points, axis=1).max() <= 0.5 + 1e-6
    same = cq.Workplane("XY").box(0.8, 0.5, 0.06).translate((3, 4, 5)).faces(">Z").workplane().hole(0.16)
    brep = tmp_path / "same.brep"
    same.val().exportBrep(str(brep))
    other = e5.brep_job(str(brep))
    # the same part 100 times smaller and somewhere else is the same shape once both are normalized
    assert other["valid"] and e5.chamfer(points, np.array(other["points"])) < 0.02
    cube = tmp_path / "cube.brep"
    cq.Workplane("XY").box(1, 1, 1).val().exportBrep(str(cube))
    assert e5.chamfer(points, np.array(e5.brep_job(str(cube))["points"])) > 0.1
    two = tmp_path / "two.brep"
    cq.Compound.makeCompound([cq.Workplane("XY").box(1, 1, 1).val(), cq.Workplane("XY").box(1, 1, 1).translate((5, 0, 0)).val()]).exportBrep(str(two))
    assert e5.brep_job(str(two)) == {"valid": False, "error": "must be exactly one solid, got 2 solids", "bbox": None, "points": None}


def test_an_expert_style_script_runs_in_the_sandbox(tmp_path):
    pytest.importorskip("cadquery")
    from eval.sandbox import run_freeform

    script = ("import cadquery as cq\nfrom typing import List, Tuple\n\nradius:float = 1.5/2\nheight:float = 0.20923\n"
              "part:cq.Workplane = cq.Workplane('XY').circle(radius).extrude(height)\ncq.exporters.export(part, 'Ground_Truth.stl')\n")
    code, _ = e5.with_result(script)
    stl, error = run_freeform(code, 30, tmp_path / "run")
    assert error is None and (tmp_path / "run" / "Ground_Truth.stl").is_file()
    got = e5.brep_job(str(stl.with_suffix(".brep")))
    assert got["valid"] and got["bbox"] == pytest.approx([1.5, 1.5, 0.20923], rel=1e-3)


def _e4_rows(first_on=(60.0, 70.0), first_off=(100.0, 104.0), all_on=101.0, all_off=100.0, tasks=("a", "b", "c", "d")):
    rows = []
    for i, task in enumerate(tasks):
        for seed in (0, 1):
            for condition, firsts, done, both, cpu in (("overlap_on", first_on, all_on, 0.15, 0.15), ("overlap_off", first_off, all_off, 0.0, 0.03)):
                first = firsts[seed] + i
                rows.append({"experiment": "E4", "condition": condition, "task": task, "seed": seed, "n": 8, "max_iters": 1,
                             "k": 64, "budget_s": 300.0, "solved": True, "time_to_first_pass_s": first, "seconds": done + 1,
                             "all_checked_s": done + i, "templates_done_s": done - 1, "first_pass_checked_s": first - 1,
                             "gpu_busy_share": 0.98, "cpu_busy_share": cpu, "both_busy_share": both,
                             "tok_per_s_generating": 70.0, "checks_per_s_checking": 40.0, "lineages": []})
    return rows


def test_e4_sentences_say_sooner_only_as_far_as_the_rows_do():
    from eval import claims

    first, whole = claims.timed_sentences(_e4_rows(), "eval/results_e4/runs.jsonl")
    assert "the first passing design came after 66 s on average" in first and "it came after 104 s" in first
    # every pair is 37 s apart, so the interval is tight and the sentence doesn't hedge
    assert "In the 8 task/seed pairs where both found one, overlapping was 37 s sooner on average (95% CI [37, 37] s)." in first
    assert "Runs with a passing design: 8/8 overlapped, 8/8 in turns." in first
    assert "n = 8 runs over 4 tasks per condition, 8 designers, first templates only" in first
    assert "after 102 s overlapped and 102 s in turns, about the same either way" in whole
    assert "in 15% of telemetry samples overlapped and 0% in turns" in whole and "brings the first result sooner, not the last one" in whole
    # a difference whose interval over tasks includes zero is hedged: here two tasks go one way and two the other
    noisy = _e4_rows()
    for r in noisy:
        if r["task"] in ("b", "d"):
            r["time_to_first_pass_s"] = 30.0 if r["condition"] == "overlap_off" else 90.0
    hedged, _ = claims.timed_sentences(noisy, "x")
    assert "so this suggests it and no more" in hedged
    # a whole run that really was shorter says so, and gives no reason it can't know
    _, shorter = claims.timed_sentences(_e4_rows(all_on=80.0, all_off=100.0), "x")
    assert "20 s sooner overlapped" in shorter and "not the last one" not in shorter
    # a whole-run gap that two tasks show one way and two the other is not called a difference
    mixed = _e4_rows(all_on=90.0, all_off=100.0)
    for r in mixed:
        if r["task"] in ("b", "d") and r["condition"] == "overlap_on":
            r["all_checked_s"] += 26.0
    _, unsure = claims.timed_sentences(mixed, "x")
    assert "about the same either way: over the 8 task/seed pairs the difference was" in unsure
    assert "which includes zero" in unsure and "sooner overlapped" not in unsure
    assert claims.timed_sentences([r for r in _e4_rows() if r["condition"] == "overlap_on"], "x") == []
    text = claims.build([], "none", "abc1234", timed=(_e4_rows(), "eval/results_e4/runs.jsonl"))
    assert "Overlapped vs in turns (E4), first result" in text and '"Overlapping makes a run finish sooner."' in text


def test_e5_sentences_count_from_the_rows_and_name_every_setup_difference():
    from eval import claims

    rows = []
    for i in range(10):
        rows.append({"experiment": "E5", "condition": "grammar", "task": f"p{i}", "seed": 0, "valid_solid": i < 8,
                     "chamfer": 0.02 + 0.001 * i if i < 8 else None, "tokens_out": 400, "seconds": 20.0})
        rows.append({"experiment": "E5", "condition": "freeform", "task": f"p{i}", "seed": 0, "valid_solid": i < 6,
                     "chamfer": 0.03 + 0.001 * i if i < 6 else None, "tokens_out": 900, "seconds": 40.0})
    truth = [{"task": f"p{i}", "built": True} for i in range(10)] + [{"task": "p10", "built": False, "error": "x"}]
    valid, closeness = claims.benchmark_sentences(rows, "eval/results_e5/runs.jsonl", truth)
    assert "on 10 prompts from the CADPrompt benchmark" in valid and "8/10 grammar designs and 6/10 free-form ones" in valid
    assert "1 of the 11 expert scripts did not build in our sandbox and was left out." in valid
    # and more than one "were"
    two = [*truth, {"task": "p11", "built": False, "error": "y"}]
    assert "2 of the 12 expert scripts did not build in our sandbox and were left out." in \
        claims.benchmark_sentences(rows, "eval/results_e5/runs.jsonl", two)[0]
    for difference in ("a different model", "our grammar and sweep", "a subset of its prompts", "one attempt", "our own normalization"):
        assert difference in valid
    assert "was 0.024 for grammar designs and 0.033 for free-form ones" in closeness
    assert "On the 6 prompts where both modes gave a solid, the grammar design was the closer one on 6." in closeness
    assert "A grammar design took 400 tokens on average, a free-form one 900." in closeness
    assert "n = 8 grammar and 6 free-form designs that were a solid" in closeness
    text = claims.build([], "none", "abc1234", benchmark=(rows, "eval/results_e5/runs.jsonl", truth))
    assert "Public benchmark, no device (E5), valid solids" in text and "beats or matches any published CADPrompt number" in text
    # with only one mode's rows there is nothing to compare, so nothing is said
    assert claims.benchmark_sentences([r for r in rows if r["condition"] == "grammar"], "x") == []
