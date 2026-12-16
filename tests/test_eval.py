import csv
import json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from eval import metrics, run_eval
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, load_twin

ROOT = Path(__file__).resolve().parents[1]
TASKS = sorted((ROOT / "eval" / "fit_tasks").glob("*.json"))


def test_there_are_six_fit_tasks():
    assert [p.stem for p in TASKS] == [
        "01_zenscreen_stand", "02_zenscreen_clip", "03_gx10_corner", "04_gx10_vertical", "05_gx10_mount",
        "06_gx10_tray",
    ]


@pytest.mark.parametrize("path", TASKS, ids=lambda p: p.stem)
def test_fit_task_loads_and_validates(path):
    task = json.loads(path.read_text(encoding="utf-8"))
    assert set(task) == {"request", "device_id", "sheet"}
    assert task["request"].strip()
    sheet = ConstraintSheet.model_validate(task["sheet"])
    twin = load_twin(task["device_id"])
    assert sheet.device_id == twin.id
    # a port the twin doesn't have would only be skipped by the checks, so catch it here
    assert set(sheet.open_ports) <= {p.id for p in twin.ports}


INF = float("inf")


def _it(i, fitness, passed, first_failure, kept=None, tries=()):
    return NS(iteration=i, fitness=fitness, n_passed=int(passed), first_failure=first_failure, reason=f"{first_failure} 3 mm",
              kept=kept, tries=list(tries))


def _try(outcome):
    return NS(outcome=outcome)


def _result():
    # d0 passes at iteration 2, d1 never passes, d2 never got a template
    d0 = NS(designer_id=0, status="passed", reason="", winner="x-d00i2", passed_at_s=41.5, iterations=[
        _it(0, (2, -38.0, 0.0), False, "collision"),
        _it(1, (2, -38.0, 0.0), False, "collision", False, [_try("bad_patch"), _try("no_gain")]),
        _it(2, (10, -0.0, -55.0), True, "passed", True, [_try("kept")]),
    ])
    d1 = NS(designer_id=1, status="dead", reason="2 iterations without gain", winner=None, passed_at_s=None, iterations=[
        _it(0, (0, -INF, 0.0), False, "valid_solid"),
        _it(1, (8, -4.0, 0.0), False, "stable", True, [_try("kept")]),
    ])
    d2 = NS(designer_id=2, status="dead", reason="no valid template: reply failed validation twice", winner=None,
            passed_at_s=None, iterations=[])
    # the shape search.loop.Usage.summary() gives
    totals = {"calls": 7, "by_agent": {"designer": 3, "recommender": 4}, "failed": 1, "retries": 1, "tokens_in": 5900,
              "tokens_out": 2100, "seconds": 30.0}
    usage = NS(summary=lambda: dict(totals))
    return NS(run_id="x", lineages=[d0, d1, d2], winners=["x-d00i2"], seconds=44.0, usage=usage)


SPEC = {"experiment": "L1", "condition": "loop_on", "task": "06_gx10_tray", "seed": 0, "n": 4, "max_iters": 4, "k": 64,
        "budget_s": 90.0}


def test_plan_runs_l1_then_e3_then_e2_with_seeds_outside_tasks():
    specs = run_eval.plan(["E2", "L1", "E3"], ["a", "b"], [0, 1], 90)
    assert len(specs) == 7 * 2 * 2
    assert [s["experiment"] for s in specs[::4]] == ["L1"] * 2 + ["E3"] * 3 + ["E2"] * 2
    assert [(s["seed"], s["task"], s["condition"]) for s in specs[:4]] == [
        (0, "a", "loop_off"), (0, "a", "loop_on"), (0, "b", "loop_off"), (0, "b", "loop_on"),
    ]
    off = next(s for s in specs if s["condition"] == "sweep_off")
    assert (off["n"], off["max_iters"], off["k"]) == (4, 1, 0)


def test_build_row_reports_the_run():
    row = run_eval.build_row(SPEC, _result(), started_at="t", commit="abc1234")
    assert row["commit"] == "abc1234"
    assert row["solved"] and row["n_winners"] == 1
    assert row["time_to_first_pass_s"] == 41.5 and row["first_pass_iteration"] == 2
    assert row["solved_in_budget"] is True
    late = run_eval.build_row({**SPEC, "budget_s": 30.0}, _result())
    assert late["solved"] is True and late["solved_in_budget"] is False
    assert row["best_fitness"] == [10, -0.0, -55.0]
    assert row["iterations_used"] == 3
    assert row["patch_outcomes"] == {"kept": 2, "no_gain": 1, "bad_patch": 1}
    # the closest design that still fails is d1's, not the lineage without a template
    assert row["best_failing_check"] == "stable"
    assert row["usage"]["tokens_out"] == 2100 and row["usage"]["failed"] == 1 and row["error"] is None
    assert [lin["final"] for lin in row["lineages"]] == ["passed", "stable", "no_template"]
    # infinity can't go into json
    assert row["lineages"][1]["iterations"][0]["fitness"] == [0, None, 0.0]
    assert json.loads(json.dumps(row, allow_nan=False)) == row
    # each try's kind (unknown on these fakes) and outcome, and who made the kept one
    its = row["lineages"][0]["iterations"]
    assert its[1]["tries"] == ["?:bad_patch", "?:no_gain"] and its[1]["kept_by"] is None and its[2]["tries"] == ["?:kept"]
    real = run_eval.build_row(SPEC, NS(run_id="x", winners=[], seconds=1.0, usage=None, lineages=[NS(
        designer_id=0, status="dead", reason="", winner=None, passed_at_s=None,
        iterations=[_it(1, (4, -1.0, 0.0), False, "stable", True, [NS(kind="seat", outcome="no_gain"),
                                                                   NS(kind="sweep", outcome="kept")])])]))
    assert real["lineages"][0]["iterations"][0]["kept_by"] == "sweep"


def test_build_row_for_a_crashed_run_is_a_failure():
    row = run_eval.build_row(SPEC, None, error="RuntimeError: boom")
    assert row["solved"] is False and row["solved_in_budget"] is False and row["time_to_first_pass_s"] is None
    assert row["best_failing_check"] == "run_error" and row["error"] == "RuntimeError: boom"
    assert row["lineages"] == [] and row["patch_outcomes"] == {"kept": 0, "no_gain": 0, "bad_patch": 0}
    assert row["usage"] is None and row["commit"] is None


def test_usage_is_null_when_the_result_has_no_totals():
    result = _result()
    result.usage = NS(calls=[])
    assert run_eval.build_row(SPEC, result)["usage"] is None
    del result.usage
    assert run_eval.build_row(SPEC, result)["usage"] is None


def test_git_commit_is_the_short_hash_of_this_checkout():
    import subprocess

    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    assert run_eval.git_commit() in (head, f"{head}-dirty")


def test_every_call_of_a_repeat_carries_its_seed():
    from llm.client import chat_json

    chat = run_eval._seeded_chat(2)
    assert chat.func is chat_json and chat.keywords == {"seed": 2}


def test_runner_matches_the_loop_it_drives():
    # needs CadQuery, so this one only runs on the GX10
    pytest.importorskip("cadquery")
    import inspect

    from search.loop import Usage, run_design

    params = inspect.signature(run_design).parameters
    assert {"chat", "sheet", "pool", "run_id", "artifact_dir", "time_budget_s", "max_iters", "k", "n"} <= set(params)
    usage = Usage()
    usage.add("designer", {"tokens_in": 10, "tokens_out": 20, "seconds": 1.5})
    row = run_eval.build_row(SPEC, NS(run_id="x", lineages=[], winners=[], seconds=1.0, usage=usage))
    assert row["usage"]["tokens_out"] == 20 and row["usage"]["calls"] == 1


def test_e1_rows_in_the_shared_file_are_left_alone(tmp_path, capsys):
    out = tmp_path / "runs.jsonl"
    e1 = json.dumps({"experiment": "E1", "condition": "freeform", "task": "06_gx10_tray", "seed": 0, "solved": False})
    out.write_text(e1 + "\n", encoding="utf-8")
    run_eval.append_row(out, run_eval.build_row({**SPEC, "budget_s": 240.0}, _result()))
    before = out.read_text(encoding="utf-8")
    assert run_eval.main(["--dry-run", "--only", "L1", "--budget", "240", "--seeds", "0", "--out", str(out)]) == 0
    # the E1 row has no budget and isn't one of ours: it doesn't count as done or as another budget
    assert "12 runs, 1 already in" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == before and before.startswith(e1 + "\n")


def test_resume_skips_rows_already_written(tmp_path, capsys):
    out = tmp_path / "runs.jsonl"
    run_eval.append_row(out, run_eval.build_row(SPEC, _result()))
    out.open("a").write('{"experiment": "L1", "cut off')
    assert len(run_eval.load_rows(out)) == 1
    assert run_eval.main(["--dry-run", "--only", "L1", "--tasks", "06_gx10_tray", "--seeds", "0", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "2 runs, 1 already in" in text and "loop_on   n=4  max_iters=4 k=64 0/1 to run" in text
    assert "1 runs x 90 s" in text


def test_dry_run_counts_the_whole_plan_and_reuse(tmp_path, capsys):
    out = str(tmp_path / "runs.jsonl")
    assert run_eval.main(["--dry-run", "--out", out]) == 0
    assert "84 runs x 90 s budget = 126 min; at most 294 min" in capsys.readouterr().out
    # L1 loop_on = E3 n4 and L1 loop_off = E2 sweep_on
    assert run_eval.main(["--dry-run", "--reuse", "--out", out]) == 0
    assert "60 runs x 90 s" in capsys.readouterr().out


def test_a_file_with_another_budget_is_refused(tmp_path, capsys):
    out = tmp_path / "runs.jsonl"
    run_eval.append_row(out, run_eval.build_row({**SPEC, "budget_s": 60.0}, _result()))
    assert run_eval.main(["--dry-run", "--out", str(out)]) == 2
    assert "budget [60.0] s" in capsys.readouterr().out


def _fake(condition, task, seed, pass_at=None, t=None, experiment="L1", max_iters=4, final="collision", outcomes=(0, 0, 0)):
    # one run with two lineages: d0 passes at iteration pass_at (or never), d1 always ends at `final`
    def lineage(i, passed_at):
        last = max_iters - 1 if passed_at is None else passed_at
        its = [{"iteration": j, "fitness": [10 if passed_at == j else 2, -1.0, 0.0], "passed": passed_at == j,
                "first_failure": "passed" if passed_at == j else final, "kept": None} for j in range(last + 1)]
        return {"designer_id": i, "status": "dead" if passed_at is None else "passed",
                "final": "passed" if passed_at is not None else final, "reason": "", "passed_at_s": None, "iterations": its}

    return {"experiment": experiment, "condition": condition, "task": task, "seed": seed, "n": 2, "max_iters": max_iters,
            "k": 64, "budget_s": 90.0, "solved": pass_at is not None, "time_to_first_pass_s": t,
            "first_pass_iteration": pass_at, "best_failing_check": final, "error": None,
            "patch_outcomes": dict(zip(("kept", "no_gain", "bad_patch"), outcomes)),
            "lineages": [lineage(0, pass_at), lineage(1, None)]}


def _fake_runs():
    return [
        # task a: both seeds solved, at iterations 0 and 2
        _fake("loop_on", "a", 0, 0, 20.0, outcomes=(0, 0, 0)),
        _fake("loop_on", "a", 1, 2, 60.0, outcomes=(2, 1, 1)),
        # task b: one of two solved, late
        _fake("loop_on", "b", 0, 3, 100.0, outcomes=(1, 0, 2)),
        _fake("loop_on", "b", 1, final="stable", outcomes=(0, 3, 0)),
        # tasks c and d: never solved
        _fake("loop_on", "c", 0), _fake("loop_on", "c", 1), _fake("loop_on", "d", 0),
        {**_fake("loop_on", "d", 1), "lineages": [], "best_failing_check": "run_error", "error": "RuntimeError: boom"},
        _fake("loop_off", "a", 0, 0, 20.0, max_iters=1), _fake("loop_off", "b", 0, max_iters=1),
    ]


def test_bootstrap_matches_a_plain_loop_and_is_repeatable():
    num, den = [2.0, 1.0, 0.0, 0.0], [2.0, 2.0, 2.0, 2.0]
    value, lo, hi = metrics.bootstrap_ratio(num, den, n_boot=2000, seed=7)
    assert value == pytest.approx(3 / 8)
    # the same draws, one resample at a time
    rng = np.random.default_rng(7)
    plain = []
    for _ in range(2000):
        pick = rng.integers(0, 4, size=4)
        plain.append(sum(num[i] for i in pick) / sum(den[i] for i in pick))
    assert (lo, hi) == pytest.approx(tuple(np.percentile(plain, [2.5, 97.5])))
    assert lo <= value <= hi and 0 <= lo and hi <= 1
    assert metrics.bootstrap_ratio(num, den, n_boot=2000, seed=7) == (value, lo, hi)


def test_bootstrap_edge_cases():
    # the mean of 4 tasks drawn from [0, 0, 1, 1] is 0 or 1 more than 2.5% of the time each
    assert metrics.bootstrap_ratio([0, 0, 1, 1], [1, 1, 1, 1]) == (0.5, 0.0, 1.0)
    # tasks that agree leave nothing to resample
    assert metrics.bootstrap_ratio([1, 1, 1], [2, 2, 2]) == (0.5, 0.5, 0.5)
    assert metrics.bootstrap_ratio([1], [2]) == (0.5, None, None)
    assert metrics.bootstrap_ratio([0, 0], [0, 0]) == (None, None, None)
    # resamples with no solved run are dropped, not counted as zero
    value, lo, hi = metrics.bootstrap_ratio([40.0, 0.0, 0.0], [2.0, 0.0, 0.0])
    assert (value, lo, hi) == (20.0, 20.0, 20.0)


def test_summary_and_failures_from_a_tiny_runs_file(tmp_path):
    runs = tmp_path / "runs.jsonl"
    runs.write_text("\n".join(json.dumps(r) for r in _fake_runs()) + "\n", encoding="utf-8")
    assert metrics.main(["--runs", str(runs), "--out-dir", str(tmp_path)]) == 0

    rows = list(csv.DictReader((tmp_path / "summary.csv").open()))
    got = {(r["condition"], r["metric"]): r for r in rows}
    on = got[("loop_on", "solved_rate")]
    assert float(on["value"]) == pytest.approx(3 / 8) and (on["n_tasks"], on["n_runs"]) == ("4", "8")
    assert 0 <= float(on["ci_lo"]) <= 3 / 8 <= float(on["ci_hi"]) <= 1
    # the 100 s solve is past the 90 s budget
    assert float(got[("loop_on", "solved_in_budget_rate")]["value"]) == pytest.approx(2 / 8)
    ttfp = got[("loop_on", "time_to_first_pass_s")]
    assert float(ttfp["value"]) == pytest.approx(60.0) and ttfp["n_runs"] == "3"
    # runs solved by iteration 0, 1, 2, 3: 1, 1, 2, 3 of 8
    assert [float(got[("loop_on", f"pass_rate_iter_{i}")]["value"]) for i in range(4)] == pytest.approx(
        [1 / 8, 1 / 8, 2 / 8, 3 / 8])
    # lineages: the crashed run still counts its 2 as failed, so 16 in all
    assert float(got[("loop_on", "lineage_pass_rate_iter_3")]["value"]) == pytest.approx(3 / 16)
    assert ("loop_off", "pass_rate_iter_0") in got and ("loop_off", "pass_rate_iter_1") not in got
    assert float(got[("loop_off", "solved_rate")]["value"]) == 0.5

    fails = {(r["condition"], r["level"], r["tag"]): int(r["count"])
             for r in csv.DictReader((tmp_path / "failures.csv").open())}
    assert fails[("loop_on", "run", "collision")] == 3 and fails[("loop_on", "run", "stable")] == 1
    assert fails[("loop_on", "run", "run_error")] == 1
    assert fails[("loop_on", "lineage", "collision")] == 9 and fails[("loop_on", "lineage", "stable")] == 2
    assert (fails[("loop_on", "patch", "kept")], fails[("loop_on", "patch", "no_gain")],
            fails[("loop_on", "patch", "bad_patch")]) == (3, 4, 3)


def test_figures_only_draw_experiments_that_have_rows(tmp_path, capsys):
    from eval import figures

    runs = tmp_path / "runs.jsonl"
    runs.write_text("\n".join(json.dumps(r) for r in _fake_runs()) + "\n", encoding="utf-8")
    assert figures.main(["--runs", str(runs), "--out-dir", str(tmp_path)]) == 0
    # the fake file only has L1 rows
    assert sorted(p.name for p in tmp_path.glob("fig_*.png")) == ["fig_loop_by_iteration.png"]
    text = capsys.readouterr().out
    assert "skipped fig_e3_parallel" in text and "skipped fig_e2_sweep" in text

    # one task: still drawn, without an interval
    one = [r for r in _fake_runs() if r["task"] == "a"]
    one += [{**_fake("n4", "a", 0, 0, 30.0, experiment="E3"), "n": 4}, _fake("sweep_off", "a", 0, experiment="E2", max_iters=1)]
    runs.write_text("\n".join(json.dumps(r) for r in one) + "\n", encoding="utf-8")
    assert figures.main(["--runs", str(runs), "--out-dir", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob("fig_*.png"))) == 3


def test_l1n1_is_one_designer_loop_off_vs_on_and_only_runs_when_asked(tmp_path, capsys):
    out = str(tmp_path / "runs.jsonl")
    assert run_eval.main(["--dry-run", "--only", "L1N1", "--out", out]) == 0
    text = capsys.readouterr().out
    # 6 tasks x seeds 0,1 x 2 conditions
    assert "plan: 24 runs, 0 already in" in text
    assert "L1N1 loop_off  n=1  max_iters=1 k=64 12/12 to run" in text
    assert "L1N1 loop_on   n=1  max_iters=4 k=64 12/12 to run" in text
    specs = run_eval.plan(["L1N1"], ["a"], [0], 90)
    assert [(s["experiment"], s["condition"], s["n"], s["max_iters"], s["k"]) for s in specs] == [
        ("L1N1", "loop_off", 1, 1, 64), ("L1N1", "loop_on", 1, 4, 64),
    ]
    assert run_eval._run_id(specs[1]) == "L1N1-loop_on-a-s0"
    # the plain plan is still L1, E3 and E2
    assert run_eval.main(["--dry-run", "--out", out]) == 0
    text = capsys.readouterr().out
    assert "plan: 84 runs" in text and "L1N1" not in text


def test_l1n1_rows_do_not_count_as_l1_rows(tmp_path, capsys):
    out = tmp_path / "runs.jsonl"
    done = {**SPEC, "experiment": "L1N1", "n": 1, "budget_s": 90.0}
    run_eval.append_row(out, run_eval.build_row(done, _result()))
    assert run_eval.main(["--dry-run", "--only", "L1", "--tasks", "06_gx10_tray", "--seeds", "0", "--out", str(out)]) == 0
    assert "2 runs, 0 already in" in capsys.readouterr().out
    assert run_eval.main(["--dry-run", "--only", "L1N1", "--tasks", "06_gx10_tray", "--seeds", "0", "--out", str(out)]) == 0
    assert "2 runs, 1 already in" in capsys.readouterr().out


def test_metrics_keep_l1n1_apart_and_give_it_pass_rates_by_iteration():
    one = [{**_fake("loop_on", t, 0, p, 50.0 if p is not None else None, experiment="L1N1"), "n": 1, "lineages": lin}
           for t, p in (("a", 2), ("b", None))
           for lin in [_fake("loop_on", t, 0, p)["lineages"][:1]]]
    rows = _fake_runs() + one
    got = {(s["experiment"], s["condition"], s["metric"]): s for s in metrics.summarize(rows, n_boot=200)}
    assert [got[("L1N1", "loop_on", f"pass_rate_iter_{i}")]["value"] for i in range(4)] == [0, 0, 0.5, 0.5]
    # one lineage per run, so the lineage rate is the run rate
    assert got[("L1N1", "loop_on", "lineage_pass_rate_iter_3")]["value"] == 0.5
    assert got[("L1N1", "loop_on", "solved_rate")]["n_runs"] == 2
    # L1's own numbers are what they were without the L1N1 rows
    alone = {(s["experiment"], s["condition"], s["metric"]): s for s in metrics.summarize(_fake_runs(), n_boot=200)}
    assert {k: v for k, v in got.items() if k[0] == "L1"} == alone
    tags = {(f["experiment"], f["level"], f["tag"]): f["count"] for f in metrics.failure_counts(rows)}
    assert tags[("L1N1", "run", "collision")] == 1


def test_every_condition_records_the_loop_flags_old_false_v2_four_v3_all(tmp_path, capsys):
    flags = run_eval.LOOP_FLAGS
    assert flags == ("no_set_param", "sweep_fixes", "seat_fix", "collision_report", "bridge_fix", "escalate",
                     "pose_fix")
    v2_on = ("no_set_param", "sweep_fixes", "seat_fix", "collision_report")
    old = run_eval.plan(["L1", "E3", "E2", "L1N1"], ["a"], [0], 90)
    new = run_eval.plan(["L1v2", "L1n1v2"], ["a"], [0], 90)
    v3 = run_eval.plan(["L1n1v3"], ["a"], [0], 90)
    assert old and all(s[f] is False for s in old for f in flags)
    # L1v2 and L1n1v2 keep exactly the flags they ran with; L1n1v3 has everything, loop on only
    assert all(s[f] is (f in v2_on) for s in new for f in flags)
    assert [(s["condition"], s["n"], s["max_iters"]) for s in v3] == [("loop_on", 1, 4)]
    # L1n1v3 ran before the pose fix existed; L1n1v4 is the same run with it
    assert all(s[f] is (f != "pose_fix") for s in v3 for f in flags)
    v4 = run_eval.plan(["L1n1v4"], ["a"], [0], 90)
    assert [(s["condition"], s["n"], s["max_iters"]) for s in v4] == [("loop_on", 1, 4)]
    assert all(s[f] is True for s in v4 for f in flags)
    assert [(s["experiment"], s["condition"], s["n"], s["max_iters"], s["k"]) for s in new] == [
        ("L1v2", "loop_off", 4, 1, 64), ("L1v2", "loop_on", 4, 4, 64),
        ("L1n1v2", "loop_off", 1, 1, 64), ("L1n1v2", "loop_on", 1, 4, 64),
    ]
    # the flags land in the row, and a v2 run is never taken for the old run with the same n, max_iters and k
    old_row = run_eval.build_row({**old[1], "budget_s": 90.0}, _result())
    new_row = run_eval.build_row({**new[1], "budget_s": 90.0}, _result())
    assert all(old_row[f] is False and new_row[f] is (f in v2_on) for f in flags)
    assert run_eval.config_key(old_row) != run_eval.config_key(new_row)
    # rows written before the flags existed ran the old loop
    assert run_eval.config_key({k: v for k, v in old_row.items() if k not in flags}) == run_eval.config_key(old_row)
    out = str(tmp_path / "runs.jsonl")
    assert run_eval.main(["--dry-run", "--only", "L1v2,L1n1v2", "--tasks", "01_zenscreen_stand,04_gx10_vertical,06_gx10_tray",
                          "--seeds", "0,1", "--budget", "240", "--out", out]) == 0
    text = capsys.readouterr().out
    assert "plan: 24 runs, 0 already in" in text and "L1v2 loop_on   n=4  max_iters=4 k=64 6/6 to run (loop v2)" in text
    assert run_eval.main(["--dry-run", "--only", "L1n1v3", "--tasks", "01_zenscreen_stand,04_gx10_vertical,06_gx10_tray",
                          "--seeds", "0,1", "--budget", "240", "--out", out]) == 0
    text = capsys.readouterr().out
    assert "plan: 6 runs" in text and "L1n1v3 loop_on   n=1  max_iters=4 k=64 6/6 to run (loop v3)" in text
    # and they only run when asked for
    assert run_eval.main(["--dry-run", "--out", out]) == 0 and "v2" not in capsys.readouterr().out


def test_run_one_passes_the_flags_explicitly(monkeypatch):
    pytest.importorskip("cadquery")
    import search.loop

    seen = {}

    async def fake_run_design(request, twin, **kw):
        seen.update(kw)
        return NS(run_id="x", lineages=[], winners=[], seconds=1.0, usage=None)

    monkeypatch.setattr(search.loop, "run_design", fake_run_design)
    task = json.loads((ROOT / "eval" / "fit_tasks" / "06_gx10_tray.json").read_text(encoding="utf-8"))
    specs = run_eval.plan(["L1", "L1v2", "L1n1v3"], ["06_gx10_tray"], [0], 90)
    assert [s["experiment"] for s in specs] == ["L1", "L1", "L1v2", "L1v2", "L1n1v3"]
    for spec in specs:
        seen.clear()
        row = run_eval.run_one(spec, task, pool=None)
        # exactly the condition's own flags, never run_design's defaults
        assert all(seen[f] is spec[f] and row[f] is spec[f] for f in run_eval.LOOP_FLAGS)
    assert specs[-1]["escalate"] and specs[-1]["bridge_fix"] and not specs[2]["escalate"]


def test_e4_swaps_the_two_conditions_from_one_pair_to_the_next():
    specs = run_eval.plan(["E4"], ["a", "b"], [0, 1], 300)
    order = [(s["seed"], s["task"], s["condition"]) for s in specs]
    assert order == [
        (0, "a", "overlap_on"), (0, "a", "overlap_off"), (0, "b", "overlap_off"), (0, "b", "overlap_on"),
        (1, "a", "overlap_on"), (1, "a", "overlap_off"), (1, "b", "overlap_off"), (1, "b", "overlap_on"),
    ]
    # first templates only, 8 designers, and nothing differs between the two but the overlap
    assert all((s["n"], s["max_iters"], s["k"]) == (8, 1, 64) for s in specs)
    on, off = specs[0], specs[1]
    assert on["overlap"] is True and off["overlap"] is False
    assert {k: v for k, v in on.items() if k not in ("condition", "overlap")} == {k: v for k, v in off.items() if k not in ("condition", "overlap")}
    # so the two are never taken for one run, and rows from before E4 count as overlapped
    assert run_eval.config_key(on) != run_eval.config_key(off)
    assert run_eval.config_key({**on, "overlap": True}) == run_eval.config_key({k: v for k, v in on.items() if k != "overlap"})
    # other experiments keep their order and never carry the flag
    l1 = run_eval.plan(["L1"], ["a", "b"], [0], 90)
    assert [s["condition"] for s in l1] == ["loop_off", "loop_on", "loop_off", "loop_on"] and all("overlap" not in s for s in l1)


def test_a_watched_run_turns_its_events_and_samples_into_e4s_numbers():
    watch = run_eval.Watch("E4-x")
    watch.t0 = 100.0
    for e in [
        [0.1, "designer_started", 0, None, None, None], [0.1, "designer_started", 1, None, None, None],
        [0.1, "designer_started", 2, None, None, None],
        [2.0, "template_ready", 0, None, None, None], [3.0, "sweep_progress", 0, 64, 0, 65],
        [3.5, "sweep_progress", 0, 65, 2, 65], [4.0, "template_ready", 1, None, None, None],
        [4.4, "candidate_passed", 0, None, None, None], [5.0, "sweep_progress", 1, 64, 0, 65],
        [5.5, "sweep_progress", 1, 65, 0, 65], [5.6, "designer_dead", 1, None, None, None],
        # designer 2 never wrote a template
        [6.0, "designer_dead", 2, None, None, None], [6.0, "run_done", None, None, None, None],
    ]:
        watch.events.append(e)
    # [our clock, tok/s, checks/s, GPU %, busy cores]: 2 samples GPU only, 2 both, 1 CPU only, 1 idle, 1 after the run
    watch.samples = [[100.5, 60.0, 0.0, 90.0, 1], [101.5, 60.0, 0.0, 90.0, 1], [102.5, 30.0, 20.0, 80.0, 9],
                     [103.5, 30.0, 40.0, 80.0, 12], [104.5, 0.0, 30.0, 5.0, 10], [105.5, 0.0, 0.0, 0.0, 0],
                     [107.5, 0.0, 0.0, 0.0, 0]]
    m = watch.measures(6.0)
    assert m["telemetry_samples"] == 6
    assert (m["gpu_busy_share"], m["cpu_busy_share"], m["both_busy_share"]) == (0.6667, 0.5, 0.3333)
    assert m["tok_per_s_generating"] == 45.0 and m["checks_per_s_checking"] == 30.0
    assert m["templates_written"] == 2 and m["templates_done_s"] == 6.0
    assert m["all_checked_s"] == 5.5 and m["first_pass_checked_s"] == 3.5 and m["first_sweep_progress_s"] == 3.0
    # every sweep report came before the dead designer's "template" time, which is the overlapped picture
    assert m["sweep_reports_before_last_template"] == 4
    line = watch.record({"experiment": "E4", "condition": "overlap_on", "task": "a", "seed": 0}, 6.0)
    assert line["samples"][0] == [0.5, 60.0, 0.0, 90.0, 1] and line["events"][-1][1] == "run_done"
    # a run with no telemetry at all gives no shares, not zeros
    assert run_eval.Watch("E4-y").measures(1.0)["gpu_busy_share"] is None


def test_run_one_watches_a_timed_run_and_passes_overlap_only_then(tmp_path, monkeypatch):
    pytest.importorskip("cadquery")
    import asyncio

    import search.loop

    seen = {}

    async def fake_run_design(request, twin, **kw):
        seen.clear()
        seen.update(kw)
        if "emit" in kw:
            kw["emit"]({"type": "template_ready", "run_id": "x", "t": 0.5, "designer_id": 0})
            kw["emit"]({"type": "sweep_progress", "run_id": "x", "t": 0.9, "designer_id": 0, "evaluated": 65, "passed": 1, "total": 65})
        return NS(run_id="x", lineages=[], winners=[], seconds=1.0, usage=None)

    async def no_prime(sheet, twin, n):
        return 0.01

    async def no_samples(self):
        await asyncio.sleep(3600)

    monkeypatch.setattr(search.loop, "run_design", fake_run_design)
    monkeypatch.setattr(run_eval, "_prime", no_prime)
    monkeypatch.setattr(run_eval.Watch, "sample", no_samples)
    task = json.loads((ROOT / "eval" / "fit_tasks" / "06_gx10_tray.json").read_text(encoding="utf-8"))
    on, off = run_eval.plan(["E4"], ["06_gx10_tray"], [0], 300)
    row = run_eval.run_one(off, task, pool=None, extras_dir=tmp_path)
    assert seen["overlap"] is False and callable(seen["emit"]) and row["overlap"] is False
    assert row["primed_s"] == 0.01 and row["all_checked_s"] == 0.9 and row["first_pass_checked_s"] == 0.9
    assert row["gpu_busy_share"] is None and row["telemetry_samples"] == 0
    line = json.loads((tmp_path / "telemetry.jsonl").read_text(encoding="utf-8"))
    assert line["run_id"] == "E4-overlap_off-06_gx10_tray-s0" and line["condition"] == "overlap_off" and len(line["events"]) == 2
    run_eval.run_one(on, task, pool=None, extras_dir=tmp_path)
    assert seen["overlap"] is True
    # an experiment that isn't timed calls run_design exactly as before: no overlap, no emit, nothing extra in the row
    (l1,) = run_eval.plan(["L1"], ["06_gx10_tray"], [0], 90)[:1]
    row = run_eval.run_one(l1, task, pool=None, extras_dir=tmp_path)
    assert "overlap" not in seen and "emit" not in seen and "primed_s" not in row


def test_run_one_saves_templates_and_records_where(tmp_path, monkeypatch):
    pytest.importorskip("cadquery")
    from search import loop

    monkeypatch.setattr(run_eval, "ARTIFACTS", tmp_path / "eval")
    example = DesignTemplate.model_validate_json(
        (ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json").read_text(encoding="utf-8")
    )

    async def fake_run_design(request, twin, *, on_template, run_id, **kw):
        on_template(run_id, "d00_i0_designer", example)
        return _result()

    monkeypatch.setattr(loop, "run_design", fake_run_design)
    spec = run_eval.plan(["L1"], ["06_gx10_tray"], [0], 90)[0]
    task = json.loads((ROOT / "eval" / "fit_tasks" / "06_gx10_tray.json").read_text(encoding="utf-8"))
    row = run_eval.run_one(spec, task, pool=None)
    saved = tmp_path / "eval" / run_eval._run_id(spec) / "d00_i0_designer.json"
    assert saved.is_file() and DesignTemplate.model_validate_json(saved.read_text(encoding="utf-8")) == example
    assert row["templates_dir"] == str(saved.parent)


def test_l5_is_the_v4_loop_off_and_on_with_one_and_four_designers(tmp_path, capsys):
    specs = run_eval.plan(["L5"], ["a", "b"], [0, 1], 240)
    assert len(specs) == 4 * 2 * 2
    # the four conditions sit side by side for each task and seed, in this order
    assert [(s["seed"], s["task"], s["condition"], s["n"], s["max_iters"], s["k"]) for s in specs[:4]] == [
        (0, "a", "n1_loop_off", 1, 1, 64), (0, "a", "n1_loop_on", 1, 4, 64),
        (0, "a", "n4_loop_off", 4, 1, 64), (0, "a", "n4_loop_on", 4, 4, 64),
    ]
    # every repair step of the v4 loop is on in all four
    assert all(s[flag] is True for s in specs for flag in run_eval.LOOP_FLAGS)
    assert "L5" not in run_eval.DEFAULT_ONLY
    out = str(tmp_path / "runs.jsonl")
    assert run_eval.main(["--dry-run", "--only", "L5", "--budget", "240", "--seeds", "0,1", "--out", out]) == 0
    text = capsys.readouterr().out
    assert "plan: 48 runs, 0 already in" in text and "n4_loop_on" in text
    assert run_eval.main(["--dry-run", "--out", out]) == 0
    assert "L5" not in capsys.readouterr().out


def _l5_lineage(i, steps):
    # one (passed, kept_by) per iteration; kept_by is who made the patch that iteration kept, or None
    its = [{"iteration": j, "fitness": [10 if p else 2, -1.0, 0.0], "passed": p,
            "first_failure": "passed" if p else "collision", "kept": None if j == 0 else by is not None,
            "structural": False, "tries": [] if j == 0 else [f"{by or 'fix'}:{'kept' if by else 'no_gain'}"],
            "kept_by": by} for j, (p, by) in enumerate(steps)]
    passed = steps[-1][0]
    return {"designer_id": i, "status": "passed" if passed else "dead", "final": "passed" if passed else "collision",
            "reason": "", "passed_at_s": 10.0 + len(steps) if passed else None, "iterations": its}


def _l5(condition, task, seed, lineages, commit="abc1234"):
    lins = [_l5_lineage(i, steps) for i, steps in enumerate(lineages)]
    winners = sorted((lin for lin in lins if lin["final"] == "passed"), key=lambda lin: lin["passed_at_s"])
    tries = [t.split(":")[1] for lin in lins for it in lin["iterations"] for t in it["tries"]]
    return {"experiment": "L5", "condition": condition, "task": task, "seed": seed, "n": int(condition[1]),
            "max_iters": 4 if condition.endswith("_on") else 1, "k": 64, "budget_s": 240.0, "commit": commit,
            "solved": bool(winners), "time_to_first_pass_s": winners[0]["passed_at_s"] if winners else None,
            "first_pass_iteration": winners[0]["iterations"][-1]["iteration"] if winners else None,
            "best_failing_check": None if winners else "collision", "error": None,
            "patch_outcomes": {k: tries.count(k) for k in ("kept", "no_gain", "bad_patch")}, "lineages": lins}


F, T = (False, None), (True, None)


def _l5_runs():
    return [
        # one designer, task a: fails without the loop; with it, a seat then one of Qwen's fixes make it pass
        _l5("n1_loop_off", "a", 0, [[F]]),
        _l5("n1_loop_on", "a", 0, [[F, (False, "seat"), (True, "fix")]]),
        # one designer, task b: the first template passes in both arms
        _l5("n1_loop_off", "b", 0, [[T]]),
        _l5("n1_loop_on", "b", 0, [[T]]),
        # a run whose partner never finished (the session was stopped): left out of the comparison
        _l5("n1_loop_off", "a", 1, [[F]]),
        # four designers, task a: one first template passes in both arms; the loop also repairs another designer
        _l5("n4_loop_off", "a", 0, [[F], [F], [T], [F]]),
        _l5("n4_loop_on", "a", 0, [[F, (False, "pose"), (True, "sweep")], [F, F], [T], [F, F, F]]),
        # four designers, task b: nothing passes without the loop; with it the pose fix repairs one design
        _l5("n4_loop_off", "b", 0, [[F], [F], [F], [F]]),
        _l5("n4_loop_on", "b", 0, [[F, (True, "pose")], [F, F], [F, F], [F, F]]),
    ]


def test_l5_counts_repairs_and_kept_patches_per_designer_count():
    from eval import claims

    rows = _l5_runs()
    assert claims.full_loop_sizes(rows) == [1, 4]
    one, four = claims.full_loop_stats(rows, 1), claims.full_loop_stats(rows, 4)
    assert (one["runs"], one["tasks"], one["left_out"]) == (2, 2, 1)
    assert (one["solved_off"], one["solved_on"], one["failing"], one["repaired"], one["late_solves"]) == (1, 2, 1, 1, 1)
    assert one["kept"] == {"fix": 1, "seat": 1} and one["patches"] == {"kept": 2, "no_gain": 0, "bad_patch": 0}
    assert (one["first_pass_off"], one["first_pass_on"]) == ((1, 2), (1, 2))
    assert (four["runs"], four["left_out"], four["solved_off"], four["solved_on"]) == (2, 0, 1, 2)
    # 3 failing first templates in task a and 4 in task b; one repaired in each
    assert (four["failing"], four["repaired"], four["late_solves"]) == (7, 2, 1)
    assert four["kept"] == {"pose": 2, "sweep": 1} and four["patches"] == {"kept": 3, "no_gain": 6, "bad_patch": 0}
    assert four["repair_rate"] == pytest.approx(2 / 7) and four["repair_lo"] <= 2 / 7 <= four["repair_hi"]
    assert (four["first_pass_off"], four["first_pass_on"]) == ((1, 8), (1, 8))
    assert four["commits"] == ["abc1234"] and four["budgets"] == [240.0]
    assert claims.full_loop_stats(rows, 16) is None


def test_l5_claims_say_what_the_loop_repaired_and_who_made_the_patches():
    import importlib.util

    from eval import claims

    text = claims.build([], "none", "abc1234", full_loops=[(_l5_runs(), "eval/results_v5/runs.jsonl")])
    say = [line for line in text.splitlines() if line.startswith("- **Fix loop v4")]
    assert len(say) == 2
    one, four = say
    assert one.startswith("- **Fix loop v4, 1 designer (L5):** at a 240 s budget, with the loop on, 1 of 1 failing first "
                          "templates were repaired to a pass (100%, no interval (one task)); runs solved: 2/2 (100%) with "
                          "the loop, 1/2 (50%) without. This suggests the v4 loop repairs designs: it added 1 solved run.")
    assert "1 of the 2 loop-on solves first passed after a repair" in one
    assert "patches kept, by who made them: fix 1, seat 1 (exact fixes 1, Qwen 1)" in one
    assert "both arms ran at commit abc1234" in one and "1 run whose partner never finished left out" in one
    assert "(n = 2 runs over 2 tasks per condition, 95% CI" in one and "L5 n1_loop_off/n1_loop_on" in one
    assert "4 designers (L5):** at a 240 s budget, with the loop on, 2 of 7 failing first templates were repaired" in four
    assert "patches kept, by who made them: pose 2, sweep 1 (exact fixes 3, Qwen 0)" in four
    assert "first templates passing: 1/8 with the loop on, 1/8 with it off" in four
    # the task count in the closing line is counted, not typed
    assert "With 2 fit tasks per experiment these results suggest; they don't prove." in text
    assert "eval/results_v5/runs.jsonl (9 rows)" in text
    # SUMMARY.md and scripts/sync_claims.py can both read the new lines
    spec = importlib.util.spec_from_file_location("sync_claims", ROOT / "scripts" / "sync_claims.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    for line in say:
        assert claims._BULLET.match(line)
        m = sync._BULLET.match(line)
        assert m and m["n"] == "n = 2 runs over 2 tasks per condition"
    page = claims.summary(text, "abc1234", [])
    assert "- **Fix loop v4, 4 designers (L5):** at a 240 s budget, with the loop on, 2 of 7 failing first templates" in page
    assert "With 2 fit tasks per experiment" in page


def test_l5_claim_when_the_loop_repairs_nothing_or_has_nothing_to_repair():
    from eval import claims

    none = [_l5("n1_loop_off", "a", 0, [[F]]), _l5("n1_loop_on", "a", 0, [[F, F, F]]),
            _l5("n1_loop_off", "b", 0, [[T]]), _l5("n1_loop_on", "b", 0, [[F, F]])]
    line = claims._full_loop_sentence(claims.full_loop_stats(none, 1), "src")
    assert "with the loop on, 0 of 2 failing first templates were repaired to a pass (0%, 95% CI [0%, 0%])" in line
    assert "runs solved: 0/2 (0%) with the loop, 1/2 (50%) without. The v4 loop turned no failing first template into a pass." in line
    assert "patches kept" not in line

    clean = [_l5("n1_loop_off", "a", 0, [[T]]), _l5("n1_loop_on", "a", 0, [[T]])]
    line = claims._full_loop_sentence(claims.full_loop_stats(clean, 1), "src")
    assert "no first template failed with the loop on, so there was nothing to repair; runs solved: 1/1" in line

    # repairs that add no solved run: another designer's first template had already passed
    same = [_l5("n4_loop_off", "a", 0, [[T], [F], [F], [F]]),
            _l5("n4_loop_on", "a", 0, [[T], [F, (True, "seat")], [F, F], [F, F]])]
    line = claims._full_loop_sentence(claims.full_loop_stats(same, 4), "src")
    assert "1 of 3 failing first templates were repaired" in line
    assert "This suggests the v4 loop repairs designs, but it added no solved runs." in line
    assert "0 of the 1 loop-on solves first passed after a repair" in line


def test_l5_gets_pass_rates_by_iteration_and_a_results_section():
    from eval import build_final

    rows = _l5_runs()
    got = {(s["condition"], s["metric"]): s for s in metrics.summarize(rows, n_boot=200)}
    assert got[("n4_loop_on", "lineage_pass_rate_iter_0")]["value"] == pytest.approx(1 / 8)
    assert got[("n4_loop_on", "lineage_pass_rate_iter_2")]["value"] == pytest.approx(3 / 8)
    assert got[("n4_loop_on", "pass_rate_iter_1")]["value"] == 1.0
    assert ("n4_loop_off", "pass_rate_iter_0") in got and ("n4_loop_off", "pass_rate_iter_1") not in got

    section = "\n".join(build_final._full_loop_section(rows, "eval/results_v5/runs.jsonl"))
    assert "## L5: the v4 loop off vs on, 1 and 4 designers" in section and "`eval/results_v5/runs.jsonl`" in section
    assert "| 1 | 2 | 1/2 | 2/2 | 1 | 1 | 2 / 0 / 0 | fix 1, seat 1 (exact fixes 1, Qwen 1) |" in section
    assert "| 4 | 2 | 1/2 | 2/2 | 7 | 2 | 3 / 6 / 0 | pose 2, sweep 1 (exact fixes 3, Qwen 0) |" in section

    negatives = "\n".join(build_final._negatives([], [], [], rows))
    assert ("The v4 loop at full size (L5): 1 designer 1 of 1 (2/2 runs solved with the loop, 1/2 without); "
            "4 designers 2 of 7 (2/2 runs solved with the loop, 1/2 without).") in negatives
    assert "each experiment has 2 fit tasks" in negatives


def test_l5_figure_is_drawn_from_the_counted_stats(tmp_path):
    from eval import claims, figures

    rows = _l5_runs()
    path = figures.fig_loop_full([claims.full_loop_stats(rows, n) for n in claims.full_loop_sizes(rows)], tmp_path)
    assert path == tmp_path / "fig_loop_v4.png" and path.stat().st_size > 10_000
    # nothing to draw without rows
    assert figures.fig_loop_full([], tmp_path / "none") is None and not (tmp_path / "none").exists()
