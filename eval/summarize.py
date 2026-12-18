"""RESULTS.md: one table per experiment, every number read from runs.jsonl and loop_stats*.json."""
# usage: python eval/summarize.py     (writes eval/results/RESULTS.md and prints it)
# the pitch and Devpost quote only RESULTS.md, so nothing in it is typed by hand: numbers come from the files

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import metrics  # noqa: E402

# what each experiment compares (CALIPER_04); the settings that make each condition come from the rows
EXPERIMENTS = {
    "E1": "Grammar + schema-enforced decoding vs free-form CadQuery code: same model, same task text, one design each.",
    "L1": "The fix loop on vs off: the same designers, either repairing their designs or stopping at the first template.",
    "E2": "Template only (its default params) vs template + parameter sweep.",
    "E3": "How many designers run in parallel, under the same time budget.",
    "L1v2": "L1 with the new repair steps: seat the device, the sweep's own range fixes, no set_param, collision report.",
    "L1n1v2": "L1v2 with one designer, so the loop can't hide behind other first templates.",
    "L1n1v3": "One designer, loop on, with everything: seat, bridge, sweep fixes, no set_param, collision report, "
              "and a structural-only iteration before a lineage gives up.",
    "L1n1v4": "L1n1v3 with the pose fix: on an orientation failure the device is turned to the asked tilt and "
              "seated before anything else is tried.",
}
CONFIG = ("model", "n", "max_iters", "k", "budget_s", "concurrency", "checks", "no_set_param", "sweep_fixes",
          "seat_fix", "collision_report", "bridge_fix", "escalate", "pose_fix", "overlap")
# runs kept in their own file so their budget never mixes with runs.jsonl's: (file, section title, what it is)
EXTRA = (
    (
        "runs_l1_240s_before_fix.jsonl",
        # {budget} and {seeds} are filled in from the rows
        "L1 at {budget} s, {seeds}, before the device_pose prompt fix",
        "An earlier L1 run from the ~/caliper-eval checkout, made before the designer prompt's device_pose fix.",
    ),
)


def _commit() -> str:
    from eval.run_eval import git_commit

    return git_commit() or "unknown"


def _fmt(metric: str, v) -> str:
    if v is None:
        return "n/a"
    if "rate" in metric or "share" in metric:
        return f"{v:.1%}"
    if "chamfer" in metric:
        return f"{v:.4f}"
    return f"{v:,.1f}"


def _distinct(rows: list[dict], key: str) -> str:
    values = sorted({json.dumps(r[key]) if not isinstance(r[key], str) else r[key] for r in rows if key in r})
    return " / ".join(values)


def _experiment(name: str, about: str, rows: list[dict], summary: list[dict], failures: list[dict]) -> list[str]:
    out = [f"## {name}", "", about, ""]
    if not rows:
        return out + ["Not run yet.", ""]
    tasks = sorted({r["task"] for r in rows})
    commits = Counter(r.get("commit") or "not recorded" for r in rows)
    out.append(f"{len(rows)} rows over {len(tasks)} tasks ({', '.join(tasks)}).")
    out.append("Commit of the rows: " + ", ".join(f"{c} ({n} rows)" for c, n in commits.most_common()) + ".")
    out.append("")

    conditions = list(dict.fromkeys(r["condition"] for r in rows))
    keys = [k for k in CONFIG if any(k in r for r in rows)]
    out.append("| condition | " + " | ".join(keys) + " |")
    out.append("|---" * (len(keys) + 1) + "|")
    for c in conditions:
        group = [r for r in rows if r["condition"] == c]
        out.append(f"| {c} | " + " | ".join(_distinct(group, k) for k in keys) + " |")
    out.append("")

    out.append("| condition | metric | value | 95% CI | tasks | runs |")
    out.append("|---|---|---|---|---|---|")
    for s in summary:
        ci = f"[{_fmt(s['metric'], s['ci_lo'])}, {_fmt(s['metric'], s['ci_hi'])}]" if s["ci_lo"] is not None else "n/a (1 task)"
        out.append(f"| {s['condition']} | {s['metric']} | {_fmt(s['metric'], s['value'])} | {ci} | {s['n_tasks']} | {s['n_runs']} |")
    out.append("")

    runs_level = [f for f in failures if f["level"] == "run"]
    if runs_level:
        out.append("First failing check of each unsolved run:")
        out.append("")
        for c in conditions:
            tags = [f"{f['tag']} {f['count']}" for f in runs_level if f["condition"] == c]
            out.append(f"- {c}: {', '.join(tags) if tags else 'none (every run solved)'}")
        out.append("")
    return out


def _loop_stats(files: list[Path]) -> list[str]:
    out = ["## Loop smoke tests (scripts/loop_stats.py)", "",
           "Single smoke runs of the loop on one task, with no intervals: for checking the loop, not for claims.", ""]
    if not files:
        return out + ["None saved.", ""]
    out.append("| file | when | task | runs | n | iters | budget s | lineages | passed | at first template | after repair | mean s |")
    out.append("|---" * 12 + "|")
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        st, su = d.get("settings", {}), d.get("summary", {})
        cells = [f.name, d.get("when"), d.get("task"), st.get("runs"), st.get("n"), st.get("iters"), st.get("budget"),
                 su.get("lineages"), su.get("passed"), su.get("passed_at_i0"), su.get("passed_after_repair"),
                 su.get("mean_seconds")]
        out.append("| " + " | ".join("" if v is None else str(v) for v in cells) + " |")
    return out + [""]


def build(runs: Path, results_dir: Path) -> str:
    rows = metrics.load_runs(runs) if runs.exists() else []
    summary, failures = metrics.summarize(rows), metrics.failure_counts(rows)
    names = list(EXPERIMENTS) + sorted({r["experiment"] for r in rows} - set(EXPERIMENTS))
    lines = [
        "# Caliper results",
        "",
        f"Generated {datetime.now().isoformat(timespec='seconds')} by eval/summarize.py at commit {_commit()}, "
        f"from {runs.relative_to(ROOT) if runs.is_relative_to(ROOT) else runs} ({len(rows)} rows). "
        "Intervals are 95% bootstrap intervals over tasks (eval/metrics.py). Regenerate rather than edit.",
        "",
    ]
    for name in names:
        lines += _experiment(
            name, EXPERIMENTS.get(name, ""), [r for r in rows if r["experiment"] == name],
            [s for s in summary if s["experiment"] == name], [f for f in failures if f["experiment"] == name],
        )
    for file, title, about in EXTRA:
        path = results_dir / file
        extra = metrics.load_runs(path) if path.exists() else []
        seeds = sorted({r["seed"] for r in extra})
        title = title.format(
            budget=" / ".join(f"{b:g}" for b in sorted({r["budget_s"] for r in extra if "budget_s" in r})) or "?",
            seeds=("seed " if len(seeds) == 1 else "seeds ") + ",".join(map(str, seeds)) if seeds else "no seeds yet",
        )
        section = _experiment(title, f"{about} From {file}.", extra, metrics.summarize(extra), metrics.failure_counts(extra))
        lines += section if extra else section[:-2] + ["Not copied in yet.", ""]
    lines += _loop_stats(sorted(results_dir.glob("loop_stats*.json")))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write eval/results/RESULTS.md from runs.jsonl and loop_stats*.json.")
    ap.add_argument("--runs", default=str(metrics.RESULTS / "runs.jsonl"))
    ap.add_argument("--out", default=str(metrics.RESULTS / "RESULTS.md"))
    args = ap.parse_args(argv)
    runs = Path(args.runs).resolve()
    text = build(runs, runs.parent)
    Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
