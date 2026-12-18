"""Numbers from runs.jsonl: solved rate and time to first pass with bootstrap CIs, pass rate by iteration, failure tags."""
# usage: python eval/metrics.py            (reads eval/results/runs.jsonl, writes summary.csv and failures.csv)

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
N_BOOT = 10_000
BOOT_SEED = 0
SUMMARY_COLUMNS = ("experiment", "condition", "metric", "value", "ci_lo", "ci_hi", "n_tasks", "n_runs")
FAILURE_COLUMNS = ("experiment", "condition", "level", "tag", "count")
# loop off vs on, with 4 designers and with 1: these also get the pass rate by iteration
LOOP_EXPERIMENTS = ("L1", "L1N1", "L1v2", "L1n1v2", "L1n1v3", "L5")
# timing experiments and the per-run measures their rows carry
TIMED_EXPERIMENTS = ("E4",)
TIMED_METRICS = ("seconds", "all_checked_s", "templates_done_s", "first_pass_checked_s", "gpu_busy_share",
                 "cpu_busy_share", "both_busy_share", "tok_per_s_generating", "checks_per_s_checking")


def load_runs(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            # a line cut off mid-write
            continue
    return rows


def bootstrap_ratio(num, den, n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> tuple[float | None, float | None, float | None]:
    """sum(num) / sum(den) over tasks, and a 95% interval from resampling the tasks with replacement."""
    num, den = np.asarray(num, dtype=float), np.asarray(den, dtype=float)
    if den.sum() == 0:
        return None, None, None
    value = float(num.sum() / den.sum())
    if len(num) < 2:
        # one task can't say how much tasks differ
        return value, None, None
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(num), size=(n_boot, len(num)))
    n, d = num[idx].sum(axis=1), den[idx].sum(axis=1)
    # a resample with nothing to divide by (no solved run in it) has no value, so it's left out
    values = n[d > 0] / d[d > 0]
    lo, hi = np.percentile(values, [2.5, 97.5])
    return value, float(lo), float(hi)


def bootstrap_median(values, n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> tuple[float | None, float | None, float | None]:
    """The median of one value per task (E5: one per prompt), and a 95% interval from resampling the tasks."""
    values = np.asarray(list(values), dtype=float)
    if len(values) == 0:
        return None, None, None
    value = float(np.median(values))
    if len(values) < 2:
        return value, None, None
    rng = np.random.default_rng(seed)
    medians = np.median(values[rng.integers(0, len(values), size=(n_boot, len(values)))], axis=1)
    lo, hi = np.percentile(medians, [2.5, 97.5])
    return value, float(lo), float(hi)


def _per_task(rows: list[dict], num_of, den_of) -> tuple[list[float], list[float]]:
    num: dict[str, float] = {}
    den: dict[str, float] = {}
    for r in rows:
        num[r["task"]] = num.get(r["task"], 0.0) + num_of(r)
        den[r["task"]] = den.get(r["task"], 0.0) + den_of(r)
    tasks = sorted(num)
    return [num[t] for t in tasks], [den[t] for t in tasks]


def _groups(rows: list[dict]) -> dict[tuple[str, str], list[dict]]:
    # in the order they first show up, which is the order they were run
    out: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        out.setdefault((r["experiment"], r["condition"]), []).append(r)
    return out


def _solved(r: dict) -> bool:
    # a crashed run has no winner, so it counts as not solved
    return bool(r.get("solved"))


def _timed(r: dict) -> bool:
    return _solved(r) and r.get("time_to_first_pass_s") is not None


def _in_budget(r: dict) -> bool:
    return _timed(r) and r["time_to_first_pass_s"] <= r["budget_s"]


def _pass_iterations(r: dict) -> list[int]:
    # the iteration each winning lineage passed at
    return [lin["iterations"][-1]["iteration"] for lin in r.get("lineages", [])
            if lin["final"] == "passed" and lin["iterations"]]


def summarize(rows: list[dict], n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> list[dict]:
    out = []

    def add(experiment, condition, metric, group, num_of, den_of) -> None:
        num, den = _per_task(group, num_of, den_of)
        value, lo, hi = bootstrap_ratio(num, den, n_boot, seed)
        out.append({"experiment": experiment, "condition": condition, "metric": metric, "value": value, "ci_lo": lo,
                    "ci_hi": hi, "n_tasks": len(num), "n_runs": int(sum(den))})

    for (experiment, condition), group in _groups(rows).items():
        if experiment == "E5":
            # one design per benchmark prompt (eval/e5.py): no fit checks, so no "solved"; each prompt is a task
            add(experiment, condition, "valid_solid_rate", group, lambda r: bool(r.get("valid_solid")), lambda r: 1)
            scored = [r["chamfer"] for r in group if r.get("chamfer") is not None]
            value, lo, hi = bootstrap_median(scored, n_boot, seed)
            out.append({"experiment": experiment, "condition": condition, "metric": "chamfer_median", "value": value,
                        "ci_lo": lo, "ci_hi": hi, "n_tasks": len(scored), "n_runs": len(scored)})
            add(experiment, condition, "tokens_per_design", group, lambda r: r.get("tokens_out") or 0, lambda r: 1)
            add(experiment, condition, "seconds_per_design", group, lambda r: r.get("seconds") or 0.0, lambda r: 1)
            continue
        add(experiment, condition, "solved_rate", group, _solved, lambda r: 1)
        if experiment == "E1":
            # single design attempts from eval/e1.py: no budget or iterations; validity and cost per design instead
            add(experiment, condition, "valid_solid_rate", group, lambda r: bool(r.get("valid_solid")), lambda r: 1)
            # valid solid + bed fit + no collision on the design as written, the checks both E1 modes get
            add(experiment, condition, "basic_ok_rate", group, lambda r: bool(r.get("basic_ok")), lambda r: 1)
            add(experiment, condition, "tokens_per_design", group, lambda r: r.get("tokens_out") or 0, lambda r: 1)
            add(experiment, condition, "seconds_per_design", group, lambda r: r.get("seconds") or 0.0, lambda r: 1)
            continue
        add(experiment, condition, "solved_in_budget_rate", group, _in_budget, lambda r: 1)
        # the mean over solved runs only; n_runs says how many that is
        add(experiment, condition, "time_to_first_pass_s", group,
            lambda r: r["time_to_first_pass_s"] if _timed(r) else 0.0, _timed)
        if experiment in TIMED_EXPERIMENTS:
            # what a watched run measured (eval/run_eval.Watch); each is a mean over the runs that have it
            for metric in TIMED_METRICS:
                add(experiment, condition, metric, group, lambda r, m=metric: r.get(m) or 0.0,
                    lambda r, m=metric: r.get(m) is not None)
        if experiment not in LOOP_EXPERIMENTS:
            continue
        for i in range(max(r["max_iters"] for r in group)):
            # share of runs with a passing design at iteration i or before
            add(experiment, condition, f"pass_rate_iter_{i}", group,
                lambda r, i=i: any(x <= i for x in _pass_iterations(r)), lambda r: 1)
            # the same for single lineages; a crashed run still counts its n lineages as failed
            add(experiment, condition, f"lineage_pass_rate_iter_{i}", group,
                lambda r, i=i: sum(x <= i for x in _pass_iterations(r)), lambda r: r["n"])
    return out


def failure_counts(rows: list[dict]) -> list[dict]:
    out = []
    for (experiment, condition), group in _groups(rows).items():
        if experiment == "E5":
            # one design per prompt: why the ones with no valid solid have none
            tags = Counter(r.get("fail_tag") or "unknown" for r in group if not r.get("valid_solid"))
            for tag, count in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0])):
                out.append({"experiment": experiment, "condition": condition, "level": "design", "tag": tag, "count": count})
            continue
        levels = {
            # why each unsolved run failed: the first failing check of its closest design
            "run": Counter(r.get("best_failing_check") or "unknown" for r in group if not _solved(r)),
            # where every lineage that didn't pass ended
            "lineage": Counter(lin["final"] for r in group for lin in r.get("lineages", []) if lin["final"] != "passed"),
            # what happened to each patch the loop tried
            "patch": Counter({k: sum(r.get("patch_outcomes", {}).get(k, 0) for r in group)
                              for k in ("kept", "no_gain", "bad_patch")}),
        }
        for level, counts in levels.items():
            for tag, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
                if count:
                    out.append({"experiment": experiment, "condition": condition, "level": level, "tag": tag,
                                "count": count})
    return out


def _cell(v) -> str:
    if v is None:
        return ""
    return f"{v:.4f}" if isinstance(v, float) else str(v)


def write_csv(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for r in rows:
            w.writerow([_cell(r[c]) for c in columns])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Turn runs.jsonl into summary.csv and failures.csv.")
    ap.add_argument("--runs", default=str(RESULTS / "runs.jsonl"))
    ap.add_argument("--out-dir", default=str(RESULTS))
    args = ap.parse_args(argv)

    runs = Path(args.runs)
    if not runs.exists():
        print(f"{runs} doesn't exist yet; run eval/run_eval.py first")
        return 1
    rows = load_runs(runs)
    summary, failures = summarize(rows), failure_counts(rows)
    out = Path(args.out_dir)
    write_csv(out / "summary.csv", SUMMARY_COLUMNS, summary)
    write_csv(out / "failures.csv", FAILURE_COLUMNS, failures)

    print(f"{len(rows)} runs -> {out / 'summary.csv'}, {out / 'failures.csv'}")
    for s in summary:
        if s["metric"].startswith("lineage_"):
            continue
        ci = f"[{_cell(s['ci_lo'])}, {_cell(s['ci_hi'])}]" if s["ci_lo"] is not None else "(no CI: under 2 tasks)"
        print(f"  {s['experiment']} {s['condition']:<9} {s['metric']:<22} {_cell(s['value']) or 'n/a':>9} {ci}  "
              f"{s['n_tasks']} tasks, {s['n_runs']} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
