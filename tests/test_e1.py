import asyncio
import csv
import json

import pytest

from agents.freeform import _problem, extract_code
from eval import metrics, run_eval
from eval.e1 import key, run_jobs, task_ids


def _jobs() -> list[dict]:
    return [
        {"experiment": "E1", "condition": c, "task": t, "seed": 0}
        for t in ("01_a", "02_b")
        for c in ("grammar", "freeform")
    ]


def test_e1_skips_finished_rows(tmp_path):
    runs = tmp_path / "runs.jsonl"
    jobs = _jobs()
    # two attempts already done, plus a line cut short by a crash
    runs.write_text(json.dumps({**jobs[0], "solved": True}) + "\n" + json.dumps(jobs[3]) + "\n" + '{"experiment": "E1", "ta', encoding="utf-8")
    called = []

    async def attempt(job: dict) -> dict:
        called.append(key(job))
        return {**job, "passes_all_checks": False, "tokens_out": 10, "seconds": 1.0}

    assert asyncio.run(run_jobs(jobs, attempt, runs, concurrency=2)) == 2
    assert sorted(called) == sorted([key(jobs[1]), key(jobs[2])])

    called.clear()
    assert asyncio.run(run_jobs(jobs, attempt, runs, concurrency=2)) == 0
    assert called == []
    keys = []
    for line in runs.read_text(encoding="utf-8").splitlines():
        try:
            keys.append(key(json.loads(line)))
        except ValueError:
            pass
    assert sorted(keys) == sorted(key(j) for j in jobs)


def test_run_eval_ignores_e1_rows_in_the_shared_file(tmp_path, capsys):
    # E1 rows have no budget_s or n/k; run_eval.py must still plan its own runs from the same file
    out = tmp_path / "runs.jsonl"
    out.write_text(json.dumps({**_jobs()[0], "solved": False}) + "\n", encoding="utf-8")
    assert run_eval.main(["--dry-run", "--only", "L1", "--tasks", "06_gx10_tray", "--seeds", "0", "--out", str(out)]) == 0
    assert "2 runs, 0 already in" in capsys.readouterr().out


def test_task_ids_by_number():
    names = task_ids("all")
    assert "01_zenscreen_stand" in names and len(names) >= 4
    assert task_ids("3,06") == ["03_gx10_corner", "06_gx10_tray"]
    with pytest.raises(SystemExit):
        task_ids("99")


def _rows() -> list[dict]:
    rows = []
    # grammar passes on tasks a and b, fails on c; freeform builds nothing anywhere
    for task, ok in (("a", 1), ("b", 1), ("c", 0)):
        for seed in range(2):
            rows.append({"experiment": "E1", "task": task, "condition": "grammar", "seed": seed, "solved": bool(ok),
                         "valid_solid": True, "basic_ok": bool(ok), "tokens_out": 100 + seed, "seconds": 2.0,
                         "time_to_first_pass_s": 2.0 if ok else None, "best_failing_check": None if ok else "collision"})
            rows.append({"experiment": "E1", "task": task, "condition": "freeform", "seed": seed, "solved": False,
                         "valid_solid": False, "basic_ok": False, "tokens_out": 300, "seconds": 5.0,
                         "time_to_first_pass_s": None, "best_failing_check": "compile"})
    return rows


def test_metrics_give_e1_rows_bootstrap_cis():
    summary = {(s["condition"], s["metric"]): s for s in metrics.summarize(_rows(), n_boot=2000)}

    g = summary[("grammar", "solved_rate")]
    assert (g["n_tasks"], g["n_runs"]) == (3, 6)
    assert g["value"] == pytest.approx(2 / 3)
    # resampling three tasks can draw all failures or all passes
    assert (g["ci_lo"], g["ci_hi"]) == (0.0, 1.0)
    assert summary[("grammar", "valid_solid_rate")]["value"] == 1.0
    assert summary[("grammar", "tokens_per_design")]["value"] == pytest.approx(100.5)

    f = summary[("freeform", "solved_rate")]
    assert f["value"] == f["ci_lo"] == f["ci_hi"] == 0.0
    assert summary[("freeform", "seconds_per_design")]["value"] == 5.0
    # E1 rows have no budget
    assert ("grammar", "solved_in_budget_rate") not in summary


def test_metrics_cli_writes_csvs_for_e1(tmp_path, capsys):
    runs = tmp_path / "runs.jsonl"
    runs.write_text("".join(json.dumps(r) + "\n" for r in _rows()), encoding="utf-8")
    assert metrics.main(["--runs", str(runs), "--out-dir", str(tmp_path)]) == 0
    with (tmp_path / "summary.csv").open(encoding="utf-8") as f:
        assert {r["condition"] for r in csv.DictReader(f)} == {"grammar", "freeform"}
    with (tmp_path / "failures.csv").open(encoding="utf-8") as f:
        fails = {(r["condition"], r["tag"]): int(r["count"]) for r in csv.DictReader(f) if r["level"] == "run"}
    assert fails == {("grammar", "collision"): 2, ("freeform", "compile"): 6}
    assert "valid_solid_rate" in capsys.readouterr().out


def test_extract_code_takes_the_fenced_block():
    reply = "Here you go:\n```python\nimport cadquery as cq\nresult = cq.Workplane().box(1, 1, 1)\n```\nDone."
    code = extract_code(reply)
    assert code.startswith("import cadquery") and _problem(code) is None
    assert extract_code("no code here") is None
    assert "SyntaxError" in _problem("result = (")
    assert "never assigns" in _problem("x = 1")
