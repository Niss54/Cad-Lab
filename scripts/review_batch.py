"""R1: review mode on real failed AI designs: every designer template that failed at iteration 0, reviewed
with the deterministic fixes only (seat + the sweep's own range moves, no LLM), or with Qwen on top (--qwen)."""
# usage, on the GX10 (in ~/caliper-dev):
#   python scripts/review_batch.py collect     failed iteration-0 templates -> eval/results_r1/inputs.jsonl
#   python scripts/review_batch.py run         review each one -> eval/results_r1/runs.jsonl (skips ones already there)
#   python scripts/review_batch.py summarize   eval/results_r1/RESULTS.md from the rows
#   python scripts/review_batch.py run --qwen  the ones the deterministic pass didn't fix, with Qwen -> runs_qwen.jsonl
#   python scripts/review_batch.py run --bridge  R1v2: the bridge fix too (seat + bridge + sweep) -> runs_v2.jsonl
#   python scripts/review_batch.py run --pose    R1v3: the pose fix too (pose + seat + bridge + sweep) -> runs_v3.jsonl
#   python scripts/review_batch.py run --qwen --pose  what R1v3 didn't fix, with every exact fix and Qwen -> runs_qwen.jsonl

import argparse
import asyncio
import hashlib
import json
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "eval" / "results_r1"
HOME = Path.home()
# where the designs were saved: E1's grammar designs, and the live API runs' event logs (template_ready).
# run_eval never saved templates (no on_template, no emit), so L1/E3/E2 rows have nothing to review.
E1_DIR = HOME / "caliper" / "artifacts" / "e1"
E1_RUNS = HOME / "caliper" / "eval" / "results" / "runs.jsonl"
API_RUNS = HOME / "caliper-api" / "artifacts" / "runs"
TASK_DIR = ROOT / "eval" / "fit_tasks"
POOL_WORKERS = 4
ROUNDS = 3
K = 64
# the first failing check, as the by-check table groups them
BUCKETS = ("collision", "supported", "retained", "orientation", "valid_solid")
# twins that are stand-ins until the real device is measured
PLACEHOLDER_TWINS = ("zenscreen",)


def _key(template: dict, sheet: dict) -> str:
    # the same design for the same sheet is one input, however many runs produced it
    blob = json.dumps({"template": template, "sheet": sheet}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def _twins() -> set[str]:
    return {p.stem for p in (ROOT / "twins" / "library").glob("*.json")}


def _e1_inputs(e1_dir: Path, e1_runs: Path) -> list[dict]:
    """E1's grammar designs whose run failed: one design each, so they are iteration 0."""
    if not e1_runs.exists():
        return []
    tasks = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in TASK_DIR.glob("*.json")}
    out = []
    for line in e1_runs.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("experiment") != "E1" or row.get("condition") != "grammar" or row.get("solved"):
            continue
        path = e1_dir / f"{row['task']}_s{row['seed']}_grammar.json"
        if not path.exists() or row["task"] not in tasks:
            continue
        task = tasks[row["task"]]
        out.append({
            # read as saved: nothing tidied or re-validated
            "template": json.loads(path.read_text(encoding="utf-8")),
            "sheet": task["sheet"], "device_id": task["device_id"], "task": row["task"],
            "source": {"kind": "E1 grammar", "run_id": row.get("run_id"), "file": str(path), "task": row["task"],
                       "designer": 0, "seed": row["seed"], "commit": row.get("commit"),
                       "logged_failure": row.get("fail_tag")},
        })
    return out


def _api_inputs(api_runs: Path) -> list[dict]:
    """Live runs' designers whose own template (iteration 0) failed, from the API's event logs."""
    out = []
    for path in sorted(api_runs.glob("run_*.jsonl")):
        events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        sheet = next((e["sheet"] for e in events if e.get("type") == "spec_ready"), None)
        if sheet is None:
            continue
        first: dict[int, dict] = {}
        passed0, failed0, logged = set(), set(), {}
        for e in events:
            kind, d = e.get("type"), e.get("designer_id")
            if kind == "template_ready" and d not in first:
                first[d] = e["template"]
            elif kind == "candidate_passed" and str(e.get("design_id", "")).endswith(f"-d{int(d):02d}i0"):
                passed0.add(d)
            elif kind == "compile_failed" and d in first and d not in logged:
                failed0.add(d)
                logged[d] = f"valid_solid: {e.get('error', '')}"
            elif kind == "repair_started" and int(e.get("attempt", 0)) == 1:
                # the loop only starts a repair after iteration 0 failed
                failed0.add(d)
                logged.setdefault(d, e.get("summary", ""))
            elif kind == "designer_dead" and re.search(r"without (passing|gain)", e.get("reason", "")):
                failed0.add(d)
                logged.setdefault(d, e.get("reason", ""))
        for d in sorted(failed0 - passed0):
            if d not in first:
                continue
            out.append({
                "template": first[d], "sheet": sheet, "device_id": sheet["device_id"],
                "task": f"live {sheet['device_id']} {sheet['part_type']}",
                "source": {"kind": "API live run", "run_id": events[0].get("run_id") or path.stem, "file": str(path),
                           "task": None, "designer": d, "seed": None, "commit": None,
                           "logged_failure": (logged.get(d) or "")[:200]},
            })
    return out


def collect(e1_dir: Path = E1_DIR, e1_runs: Path = E1_RUNS, api_runs: Path = API_RUNS) -> tuple[list[dict], dict]:
    """Every failed iteration-0 template we have, one input per distinct (template, sheet)."""
    twins = _twins()
    found = _e1_inputs(e1_dir, e1_runs) + _api_inputs(api_runs)
    inputs: dict[str, dict] = {}
    dropped = Counter()
    for item in found:
        if item["device_id"] not in twins:
            dropped[f"no twin for {item['device_id']}"] += 1
            continue
        key = _key(item["template"], item["sheet"])
        if key in inputs:
            inputs[key]["sources"].append(item["source"])
            continue
        inputs[key] = {
            "input_id": key, "task": item["task"], "device_id": item["device_id"],
            "placeholder_twin": item["device_id"] in PLACEHOLDER_TWINS,
            "sheet": item["sheet"], "template": item["template"], "sources": [item["source"]],
        }
    stats = {"found": len(found), "inputs": len(inputs), "duplicates": len(found) - len(inputs) - sum(dropped.values()),
             "dropped": dict(dropped)}
    return list(inputs.values()), stats


def _evals_running() -> bool:
    # another eval sharing the machine skews the seconds; each row says whether one was running
    try:
        found = subprocess.run(["pgrep", "-f", r"eval/(run_eval|e1)\.py"], capture_output=True, timeout=5, check=False)
        return found.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _commit() -> str | None:
    from eval.run_eval import git_commit

    return git_commit()


async def _no_recommendations(messages, model_cls, **kw):
    # the deterministic pass: a RecommendationSet must hold at least one fix, so "nothing from the LLM" is a
    # failed call, and review_design then proves only the seat and the sweep's fixes
    from llm.client import LLMError

    raise LLMError("deterministic run: no LLM", {"retries": 0, "ok": False})


def review_one(item: dict, pool, chat=None, k: int = K, rounds: int = ROUNDS, bridge: bool = False,
               pose: bool = False) -> dict:
    """Review one input and return its row; chat None means the deterministic pass (no LLM); bridge adds the
    bridge fix for designs in separate pieces (R1v2); pose adds the bridge and the pose fix (R1v3)."""
    from grammar.schema import DesignTemplate
    from search.review import describe_change, review_design, state
    from twins.models import ConstraintSheet, load_twin

    row = {"input_id": item["input_id"], "task": item["task"], "device_id": item["device_id"],
           "placeholder_twin": item["placeholder_twin"], "sources": item["sources"],
           "mode": "deterministic" if chat is None else "qwen", "pool_workers": getattr(pool, "_max_workers", None),
           "fixes": "pose+seat+bridge+sweep" if pose else "seat+bridge+sweep" if bridge else "seat+sweep",
           "evals_running": _evals_running(), "started_at": datetime.now().isoformat(timespec="seconds"),
           "commit": _commit()}
    try:
        template = DesignTemplate.model_validate(item["template"])
        sheet = ConstraintSheet.model_validate(item["sheet"])
        twin = load_twin(item["device_id"])
    except (ValueError, OSError, KeyError) as e:
        # a template or sheet that doesn't validate, or a twin file that's missing
        return {**row, "result": "error", "error": f"{type(e).__name__}: {e}"[:300]}
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as scratch:
        result = asyncio.run(review_design(
            template, twin, sheet, k=k, pool=pool, chat=chat or _no_recommendations, rounds=rounds,
            use_render=chat is not None, artifact_dir=scratch, seat_fix=True, sweep_fixes=True,
            bridge_fix=bridge or pose, pose_fix=pose,
        ))
    before, after = result.baseline, result.final or result.baseline
    if before.first_failure == "passed":
        outcome = "passes_as_is"
    elif after.first_failure == "passed":
        outcome = "passes"
    elif result.final is not None:
        outcome = "improved"
    else:
        outcome = "no_gain"
    return {
        **row,
        "first_failure_before": before.first_failure, "state_before": state(before),
        "checks_before": before.checks_passed, "checks_after": after.checks_passed, "checks_total": before.checks_total,
        "violation_before": before.violation, "violation_after": after.violation if after.first_failure == before.first_failure
        else None, "first_failure_after": after.first_failure, "state_after": state(after), "reason_after": after.reason,
        "result": outcome,
        "rounds": [
            {"round": r.round, "kept": r.applied.source if r.applied else None,
             "verdict": r.applied.verdict if r.applied else "no_gain",
             "change": describe_change(r.applied.change, r.applied.notes) if r.applied else None,
             "tried": [f"{f.source}:{f.verdict}" for f in r.fixes], "seat_note": r.seat_note,
             "bridge_note": r.bridge_note, "pose_note": r.pose_note, "qwen_calls": r.qwen_calls}
            for r in result.rounds
        ],
        # the deterministic pass's stand-in chat is counted as a call by the recommender, but no LLM ran
        "chain": result.chain, "stopped": result.stopped, "qwen_calls": result.qwen_calls if chat is not None else 0,
        "seconds": round(time.perf_counter() - t0, 1),
    }


def _bucket(check: str) -> str:
    return check if check in BUCKETS else "other"


def _rate(group: list[dict]) -> str:
    from eval.metrics import bootstrap_ratio

    value, lo, hi = bootstrap_ratio([r["result"] == "passes" for r in group], [1] * len(group))
    if value is None:
        return "n/a"
    ci = f" (95% CI {lo:.0%}-{hi:.0%})" if lo is not None else ""
    return f"{sum(r['result'] == 'passes' for r in group)}/{len(group)} = {value:.0%}{ci}"


def _judged(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["result"] in ("passes", "improved", "no_gain")]


def _section(rows: list[dict]) -> list[str]:
    """One batch's rate, by-check table, timing, kept fixes, reasons left and example chains."""
    judged = _judged(rows)
    as_is = [r for r in rows if r["result"] == "passes_as_is"]
    errors = [r for r in rows if r["result"] == "error"]
    commits = Counter(r.get("commit") or "not recorded" for r in rows)
    busy = sum(bool(r.get("evals_running")) for r in rows)
    starts = sorted(r["started_at"] for r in rows if r.get("started_at"))
    out = [(f"{len(rows)} reviews, commit {', '.join(f'{c} ({n})' for c, n in commits.most_common())}, "
            f"pool of {rows[0].get('pool_workers') if rows else '?'} workers, from {starts[0] if starts else '?'} to "
            f"{starts[-1] if starts else '?'} (start times). "
            + (f"{busy} of {len(rows)} ran while an eval queue was running on the same machine, so their seconds are "
               "upper bounds." if busy else "None ran while an eval queue was running on the same machine.")), ""]
    out += [f"**Fixed to a full pass: {_rate(judged)}** of the designs that still fail with today's checks.", ""]
    if as_is:
        out += [(f"{len(as_is)} more pass as they are with today's checks (e.g. the support face now follows the "
                 "pose), so they are left out of the rate."), ""]
    if errors:
        out += [f"{len(errors)} could not be reviewed: " + "; ".join(r["error"][:80] for r in errors[:3]), ""]

    out += ["| first failing check | designs | fixed to pass | improved | no gain |", "|---|---|---|---|---|"]
    for b in (*BUCKETS, "other"):
        group = [r for r in judged if _bucket(r["first_failure_before"]) == b]
        if group:
            out.append(f"| {b} | {len(group)} | {_rate(group)} | {sum(r['result'] == 'improved' for r in group)} | "
                       f"{sum(r['result'] == 'no_gain' for r in group)} |")
    zen = [r for r in judged if r.get("placeholder_twin")]
    if zen:
        out += ["", (f"{len(zen)} of them are ZenScreen designs checked against the placeholder twin of that time "
                     f"(fixed to pass: {_rate(zen)}), not the twin the repo has now.")]
    secs = [r["seconds"] for r in rows if r.get("seconds") is not None]
    if secs:
        out += ["", f"Median seconds per review: {statistics.median(secs):.1f} (max {max(secs):.1f})."]
    kept = Counter(rd["kept"] for r in judged for rd in r["rounds"] if rd["kept"])
    if kept:
        out += [f"Fixes kept, per round: {', '.join(f'{s} {n}' for s, n in kept.most_common())}."]

    stuck = [r for r in judged if r["result"] != "passes"]
    if stuck:
        # the check they still fail at the end, with its reason's numbers taken out so alike ones group
        reasons = Counter((r["first_failure_after"], re.sub(r"-?[\d.,]+", "N", r.get("reason_after") or "")[:90])
                          for r in stuck)
        out += ["", "Top reasons the rest stayed failing (check at the end, reason with numbers as N):"]
        for (check, reason), n in reasons.most_common(3):
            out.append(f"- {check} ({n}): {reason}")
    passed = [r for r in judged if r["result"] == "passes"]
    if passed:
        out += ["", "Example chains:"]
        for r in sorted(passed, key=lambda r: -len(r["rounds"]))[:3]:
            out.append(f"- {r['input_id']} ({r['task']}): {r['chain']}")
    return out


def _label(rows: list[dict], default: str) -> str:
    # the fixes a set ran, from its rows; R1's rows predate the fixes column
    fixes = sorted({r["fixes"] for r in rows if r.get("fixes")})
    return " / ".join(f.replace("+", " + ") for f in fixes) if fixes else default


def _kept_sources(rows: list[dict]) -> Counter:
    return Counter(rd["kept"] for r in _judged(rows) for rd in r["rounds"] if rd["kept"])


def _passes_by_qwen(rows: list[dict]) -> int:
    # passes whose last kept fix was Qwen's
    return sum(1 for r in rows if r["result"] == "passes" and [rd["kept"] for rd in r["rounds"] if rd["kept"]][-1:] == ["qwen"])


def _compare(sets: list[tuple[str, str, list[dict]]]) -> list[str]:
    """Every set side by side: the rate, the rate by first failing check, kept fixes by source, Qwen calls, commits."""
    out = ["## All sets side by side", "",
           "Fixed to a full pass: " + "; ".join(f"{name} ({label}) {_rate(_judged(rows))}" for name, label, rows in sets)
           + ".", "",
           "| first failing check | designs | " + " | ".join(f"{name} fixed" for name, _, _ in sets) + " |",
           "|---" * (len(sets) + 2) + "|"]
    for b in (*BUCKETS, "other"):
        groups = [[r for r in _judged(rows) if _bucket(r["first_failure_before"]) == b] for _, _, rows in sets]
        if any(groups):
            # the exact-fix sets review the same designs; a set run on fewer shows its own count in its cell
            out.append(f"| {b} | {max(len(g) for g in groups)} | " + " | ".join(_rate(g) if g else "-" for g in groups) + " |")
    sources = sorted({s for _, _, rows in sets for s in _kept_sources(rows)})
    if sources:
        out += ["", "Fixes kept, per round, by who made them:", "",
                "| set | designs | " + " | ".join(sources) + " | Qwen calls |", "|---" * (len(sources) + 3) + "|"]
        for name, _, rows in sets:
            kept = _kept_sources(rows)
            out.append(f"| {name} | {len(rows)} | " + " | ".join(str(kept.get(s, 0)) for s in sources)
                       + f" | {sum(r.get('qwen_calls') or 0 for r in rows)} |")
    out += ["", "| set | commit (rows) |", "|---|---|"]
    out += [f"| {name} | {', '.join(f'{c} ({n})' for c, n in Counter(str(r.get('commit')) for r in rows).most_common())} |"
            for name, _, rows in sets]
    dirty = [f"{name} ({c})" for name, _, rows in sets for c in sorted({str(r.get("commit")) for r in rows})
             if c.endswith("-dirty")]
    if dirty:
        out += ["", (f"{' and '.join(dirty)}: those rows ran with local edits on top of that commit, which were committed "
                     "afterwards, so the hash is the base they ran on, not the exact code.")]
    return out


def summarize(rows: list[dict], qwen_rows: list[dict] | None = None, stats: dict | None = None,
              rows_v2: list[dict] | None = None, rows_v3: list[dict] | None = None) -> str:
    """RESULTS.md for every R1 set (R1, R1v2, R1v3, and Qwen on top), every number computed from the rows."""
    out = ["# R1: review mode on real failed AI designs", ""]
    out += [
        ("Deterministic: no LLM. Each design that failed at iteration 0 in a real run gets review_design with "
         f"rounds={ROUNDS}: the seat (the device moved along Z onto the part), in R1v2 also the bridge (a box joining "
         "the two closest pieces of a design that doesn't build), in R1v3 also the pose (the device turned to the asked "
         "tilt), and up to 2 set_range moves from the sweep's own samples, each proven by a sweep (k=64) and chained; "
         "Qwen is not asked."),
        "",
    ]
    if qwen_rows:
        out += [("R1 + Qwen then reviews what the exact fixes left failing again, with Qwen asked for fixes next to the "
                 "same exact fixes."), ""]
    if stats:
        dropped = f", dropped: {stats['dropped']}" if stats["dropped"] else ""
        out += [(f"Inputs: {stats['found']} failed iteration-0 templates found, {stats['duplicates']} duplicates, "
                 f"{stats['inputs']} distinct designs{dropped}. Runs from eval/run_eval.py (L1, E3, E2) never saved "
                 "their templates, so they are not here."), ""]
    sets = [(name, _label(r, default), r) for name, default, r in (
        ("R1", "seat + sweep", rows), ("R1v2", "seat + bridge + sweep", rows_v2 or []),
        ("R1v3", "pose + seat + bridge + sweep", rows_v3 or []))]
    sets = [s for s in sets if s[2]]
    if qwen_rows:
        sets.append(("R1 + Qwen", _label(qwen_rows, "exact fixes") + " + Qwen", qwen_rows))
    if len(sets) > 1:
        out += _compare(sets)

    for name, label, set_rows in sets:
        out += ["", f"## {name}: {label}", ""]
        if set_rows is qwen_rows:
            exact = rows_v3 or rows_v2 or rows
            left = sum(r["result"] in ("improved", "no_gain") for r in exact)
            q = _judged(qwen_rows)
            calls = sum(r.get("qwen_calls") or 0 for r in q)
            passes = sum(r["result"] == "passes" for r in q)
            # "stopped before the rest" only while the batch hasn't reached every design
            stopped = " (the batch stopped before the rest)" if len(qwen_rows) < left else ""
            out += [(f"Reviewed {len(qwen_rows)} of the {left} designs the exact fixes left failing{stopped}: "
                     f"fixed to pass {_rate(q)}; {_passes_by_qwen(q)} of the {passes} passes ended on a "
                     f"fix Qwen made; {calls} Qwen calls, {calls / len(q):.1f} per design."), ""]
        out += _section(set_rows)
    return "\n".join(out) + "\n"


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="R1: review mode on real failed AI designs.")
    ap.add_argument("step", choices=("collect", "run", "summarize"))
    ap.add_argument("--out-dir", default=str(OUT))
    ap.add_argument("--qwen", action="store_true", help="run: Qwen on top, for the ones the deterministic pass left failing")
    ap.add_argument("--bridge", action="store_true", help="run: R1v2, the bridge fix too -> runs_v2.jsonl")
    ap.add_argument("--pose", action="store_true", help="run: R1v3, the bridge and the pose fix too -> runs_v3.jsonl")
    ap.add_argument("--limit", type=int, default=0, help="run: at most this many inputs (0 = all)")
    args = ap.parse_args(argv)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if args.step == "collect":
        inputs, stats = collect()
        with (out / "inputs.jsonl").open("w", encoding="utf-8") as f:
            for item in inputs:
                f.write(json.dumps(item) + "\n")
        (out / "inputs_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
        by = Counter((i["task"], i["sources"][0]["kind"]) for i in inputs)
        print(f"{stats['found']} failed iteration-0 templates, {stats['duplicates']} duplicates, dropped {stats['dropped']}"
              f" -> {stats['inputs']} inputs in {out / 'inputs.jsonl'}")
        for (task, kind), n in sorted(by.items()):
            print(f"  {n:3d}  {task} ({kind})")
        return 0

    if args.step == "summarize":
        stats_path = out / "inputs_stats.json"
        stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else None
        text = summarize(_load(out / "runs.jsonl"), _load(out / "runs_qwen.jsonl"), stats, _load(out / "runs_v2.jsonl"),
                         _load(out / "runs_v3.jsonl"))
        (out / "RESULTS.md").write_text(text, encoding="utf-8")
        print(text)
        return 0

    from checks.pool import make_pool
    from llm.client import chat_json

    inputs = _load(out / "inputs.jsonl")
    exact = "runs_v3.jsonl" if args.pose else "runs_v2.jsonl" if args.bridge else "runs.jsonl"
    target = out / ("runs_qwen.jsonl" if args.qwen else exact)
    if args.qwen:
        # only what that deterministic pass left failing
        left = {r["input_id"] for r in _load(out / exact) if r["result"] in ("improved", "no_gain")}
        inputs = [i for i in inputs if i["input_id"] in left]
    done = {r["input_id"] for r in _load(target)}
    todo = [i for i in inputs if i["input_id"] not in done]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(inputs)} inputs, {len(done)} already in {target.name}, {len(todo)} to review "
          f"({'with Qwen' if args.qwen else 'deterministic, no LLM'}{', with the bridge' if args.bridge else ''}"
          f"{', with the bridge and the pose fix' if args.pose else ''}, "
          f"pool of {POOL_WORKERS})", flush=True)
    pool = make_pool(POOL_WORKERS)
    try:
        for n, item in enumerate(todo, 1):
            row = review_one(item, pool, chat=chat_json if args.qwen else None, bridge=args.bridge, pose=args.pose)
            with target.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(f"[{n}/{len(todo)}] {item['input_id']} {item['task']}: {row['result']} "
                  f"({row.get('state_before', '')} -> {row.get('state_after', '')}, {row.get('seconds')} s)", flush=True)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
