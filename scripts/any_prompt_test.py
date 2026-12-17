"""Runs every request in eval/any_prompt_tests.json through the general pipeline, one at a time, and writes
eval/results_any_prompt/RESULTS.md from what happened."""
# usage, on the GX10 under the Qwen lock:
#   flock ~/qwen.lock python scripts/any_prompt_test.py                  every request not run yet
#   flock ~/qwen.lock python scripts/any_prompt_test.py --retry-failed   once more for the ones that failed
#   flock ~/qwen.lock python scripts/any_prompt_test.py --again --only a,b --note "why"   chosen ones once more
#   python scripts/any_prompt_test.py --report                           only rebuild RESULTS.md from the rows
# --report also copies the one results sentence into README.md and docs/DEMO_CHECKLIST.md, between
# <!-- any-prompt:line --> and <!-- /any-prompt:line -->, so nobody retypes a number

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TESTS = ROOT / "eval" / "any_prompt_tests.json"
OUT = ROOT / "eval" / "results_any_prompt"
# not runs.jsonl: these rows aren't an experiment of eval/run_eval.py, and eval/build_final.py must not read them
ROWS = OUT / "any_prompt.jsonl"
KINDS = {"device": "Device prompts", "freestanding": "Freestanding prompts", "edge": "Hard cases"}
DOCS = ("README.md", "docs/DEMO_CHECKLIST.md")
_LINE = re.compile(r"(<!-- any-prompt:line -->).*?(<!-- /any-prompt:line -->)", re.S)


def commit() -> str | None:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10, check=True).stdout

    try:
        head = git("rev-parse", "--short", "HEAD").strip()
        dirty = git("status", "--porcelain", "--untracked-files=no").strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return (head + ("-dirty" if dirty else "")) or None


def load_rows() -> list[dict]:
    if not ROWS.is_file():
        return []
    return [json.loads(line) for line in ROWS.read_text(encoding="utf-8").splitlines() if line.strip()]


def latest(rows: list[dict]) -> dict[str, dict]:
    """Each test's last attempt."""
    out: dict[str, dict] = {}
    for row in rows:
        out[row["id"]] = row
    return out


async def wait_for_qwen(quiet_polls: int = 2, every_s: float = 5, give_up_s: float = 1800) -> None:
    """Wait until no llama-server slot is busy, so a test never shares Qwen with another job."""
    import httpx

    from llm.client import base_url

    quiet, t0 = 0, time.monotonic()
    async with httpx.AsyncClient(timeout=5) as client:
        while quiet < quiet_polls:
            try:
                slots = (await client.get(f"{base_url()}/slots")).json()
                busy = sum(bool(s.get("is_processing")) for s in slots)
            except (httpx.HTTPError, ValueError):
                busy = -1
            quiet = quiet + 1 if busy == 0 else 0
            if quiet < quiet_polls:
                if time.monotonic() - t0 > give_up_s:
                    raise RuntimeError(f"Qwen stayed busy or unreachable for {give_up_s:g} s")
                await asyncio.sleep(every_s)


def stl_size(path: Path) -> list[float] | None:
    """The part's outer size in mm (x, y, z) measured on its STL; None when there is no file to measure."""
    if not path.is_file():
        return None
    import trimesh

    lo, hi = trimesh.load(path, force="mesh").bounds
    return [round(float(b - a), 1) for a, b in zip(lo, hi)]


def said(spec: dict | None, picked: str | None) -> str:
    """What the spec call made of the request, in one line."""
    if spec is None:
        return f"picked device: {picked}"
    if not spec["clear"]:
        return "not a part it can make out"
    kind = spec["device_kind"]
    if kind == "library":
        what = f"library device: {spec['device_id']}"
    elif kind == "new":
        sizes = []
        for label in ("width", "height", "thickness"):
            m = spec[f"device_{label}"]
            sizes.append(f"{label} {m['value']:g} {m['unit']}" if m else f"{label} not given")
        what = f"new device: {spec['device_name']} ({', '.join(sizes)})"
    else:
        what = "no device"
    return f"{what}; {spec['part']}"


async def run_one(test: dict, settings: dict, attempt: int, pool, art: Path, why: str = "") -> dict:
    from agents import spec_agent
    from llm.client import LLMError
    from search.fitness import first_failure  # noqa: F401  (imported so a broken checker shows up here, not mid-run)
    from search.loop import run_design
    from twins.accuracy import twin_accuracy
    from twins.models import load_twin

    request, picked = test["request"], test.get("device_id")
    row = {
        "id": test["id"], "kind": test["kind"], "expect": test["expect"], "request": request, "device_id": picked,
        "attempt": attempt, "why_again": why, "commit": commit(),
        "started_at": datetime.now().isoformat(timespec="seconds"), **settings, "spec": None, "size_mm": None, "question": None, "missing_info": [], "device": None, "sheet": None,
        "outcome": "failed", "reason": "", "first_pass_s": None, "grams": None, "winners": 0, "seconds": None,
        "lineages": [], "usage": None, "png": None,
    }
    t0 = time.monotonic()
    try:
        # exactly what POST /runs does: every request is read, with the picked device when there is one
        plan = await spec_agent.plan_request(request, load_twin(picked) if picked else None)
        row["spec"] = plan.spec.model_dump(mode="json")
        if plan.question:
            row.update(outcome="question", question=plan.question, missing_info=plan.missing_info)
            return row
        twin, extra = plan.twin, plan.run_args()
        if twin is not None:
            x, y, z = twin.bbox_mm()
            row["device"] = {"id": twin.id, "name": twin.name, "bbox_mm": [x, y, z], "accuracy": twin_accuracy(twin)}
        run_id = f"ap_{test['id']}_a{attempt}"
        result = await run_design(
            request, twin, n=settings["n_designers"], max_iters=settings["max_iters"], k=settings["k"],
            time_budget_s=settings["time_budget_s"], use_render=True, pool=pool, run_id=run_id,
            artifact_dir=str(art), **extra,
        )
        row["sheet"] = result.sheet.model_dump(mode="json") if result.sheet is not None else None
        row["usage"] = result.usage.summary()
        row["lineages"] = [
            {
                "designer_id": lin.designer_id, "hint": lin.hint, "status": lin.status, "reason": lin.reason,
                "passed_at_s": lin.passed_at_s, "winner": lin.winner, "iterations": len(lin.iterations),
                "first_failure": lin.iterations[-1].first_failure if lin.iterations else None,
                "grams": lin.iterations[-1].grams if lin.iterations else None,
                "fitness": list(max(it.fitness for it in lin.iterations)) if lin.iterations else None,
            }
            for lin in result.lineages
        ]
        winners = [lin for lin in result.lineages if lin.winner and lin.passed_at_s is not None]
        row["winners"] = len(winners)
        if winners:
            lightest = min(winners, key=lambda lin: lin.iterations[-1].grams or float("inf"))
            row.update(outcome="passed", first_pass_s=min(lin.passed_at_s for lin in winners),
                       grams=lightest.iterations[-1].grams, size_mm=stl_size(art / f"{lightest.winner}.stl"))
            png = art / f"{lightest.winner}.png"
            if png.is_file():
                (OUT / "png").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(png, OUT / "png" / f"{test['id']}.png")
                row["png"] = f"png/{test['id']}.png"
        else:
            made = [lin for lin in result.lineages if lin.iterations]
            if made:
                # the design that got furthest through the checks says why the run failed
                closest = max(made, key=lambda lin: max(it.fitness for it in lin.iterations))
                last = closest.iterations[-1]
                row["reason"] = f"closest design fails {last.first_failure}: {last.reason}"[:400]
            else:
                reasons = sorted({lin.reason for lin in result.lineages if lin.reason})
                row["reason"] = ("no designer made a template: " + "; ".join(reasons))[:400]
    except LLMError as e:
        row["reason"] = f"Qwen call failed: {e}"[:400]
    except Exception as e:
        row["reason"] = f"error: {type(e).__name__}: {e}"[:400]
    finally:
        row["seconds"] = round(time.monotonic() - t0, 1)
    return row


def _cell(text) -> str:
    return " ".join(str(text).replace("|", "/").split())


def _outcome(row: dict) -> str:
    if row["outcome"] == "question":
        return f"asked: {row['question']}"
    if row["outcome"] == "passed":
        return f"passed ({row['winners']} of {row['n_designers']} designers)"
    return f"failed: {row['reason']}"


def _as_expected(row: dict) -> bool:
    expect, got = row["expect"], row["outcome"]
    return expect == "either" or {"design": "passed", "question": "question", "fail": "failed"}[expect] == got


def counts(rows: list[dict]) -> dict:
    ran = [r for r in rows if r["outcome"] != "question"]
    return {
        "n": len(rows), "ran": len(ran), "passed": sum(r["outcome"] == "passed" for r in ran),
        "asked": len(rows) - len(ran), "failed": sum(r["outcome"] == "failed" for r in ran),
    }


def results_line(final: dict[str, dict], first: dict[str, dict] | None = None) -> str:
    """The one sentence the README and the demo checklist quote, counted from the rows.

    final is each request's last run; first is its first run, so a pass that needed the retry is said as one."""
    rows = list(final.values())
    if not rows:
        return "No requests have been run yet."
    first = first or final
    settings = rows[0]
    parts = []
    for kind, label in (("device", "device prompts"), ("freestanding", "freestanding prompts"), ("edge", "hard cases")):
        group = [r for r in rows if r["kind"] == kind]
        c = counts(group)
        if not c["n"]:
            continue
        at_first = sum(first[r["id"]]["outcome"] == "passed" for r in group if r["outcome"] != "question")
        text = f"{c['n']} {label}: {c['passed']} of the {c['ran']} that ran passed every check"
        if at_first != c["passed"]:
            text += f" ({at_first} on the first run)"
        if c["asked"]:
            text += f", {c['asked']} {'was' if c['asked'] == 1 else 'were'} answered with a question"
        parts.append(text)
    again = sum(r["attempt"] > 1 for r in rows)
    commits = sorted({str(r["commit"]) for r in rows})
    wrong = unasked_passes(rows)
    caveat = ""
    if wrong:
        caveat = (
            f"{len(wrong)} of those passes {'is' if len(wrong) == 1 else 'are'} not what was asked "
            f"({', '.join(r['id'] for r in wrong)}: a size that can't be printed was left out of the part). "
        )
    return (
        f"On {len(rows)} varied requests ({settings['n_designers']} designers, {settings['max_iters']} iterations, "
        f"{settings['time_budget_s']:g} s each), " + "; ".join(parts) + ". " + caveat +
        f"Each request counts with its last run"
        + (f" ({again} were run more than once: the ones that failed got one retry, and RESULTS.md lists the rest)" if again else "")
        + ", so this shows what works today, not a rate. (source eval/results_any_prompt/any_prompt.jsonl, "
        f"commit {', '.join(commits)})"
    )


def unasked_passes(rows: list[dict]) -> list[dict]:
    """Passes on requests whose numbers can't be printed: the part can only have passed by not being what was asked."""
    return [r for r in rows if r["expect"] == "fail" and r["outcome"] == "passed"]


def earliest(rows: list[dict]) -> dict[str, dict]:
    """Each test's first attempt."""
    out: dict[str, dict] = {}
    for row in rows:
        out.setdefault(row["id"], row)
    return out


def report(tests: list[dict]) -> str:
    rows = load_rows()
    final = latest(rows)
    order = [t["id"] for t in tests]
    shown = [final[i] for i in order if i in final]
    retried = sorted({r["id"] for r in rows if r["attempt"] > 1 and not r.get("why_again")})
    changed: dict[str, list[str]] = {}
    for r in rows:
        if r["attempt"] > 1 and r.get("why_again"):
            changed.setdefault(r["why_again"], []).append(r["id"])
    lines = [
        "# Any prompt: what happened on each request", "",
        "Generated by scripts/any_prompt_test.py from eval/results_any_prompt/any_prompt.jsonl. Regenerate rather "
        "than edit: `python scripts/any_prompt_test.py --report`.", "",
        results_line({r["id"]: r for r in shown}, earliest(rows)), "",
        "Every request went through the same pipeline as the website's Run: one spec call reads the request (skipped "
        "when a device is picked), then designers, the parameter sweep, the geometric checks and the fix loop. "
        "Requests ran one at a time with no other Qwen job running.", "",
        "\"Passed\" means the lightest passing design passed every check that applies. For a part with no device "
        "those are: one valid solid, fits the bed, has the outer sizes the request names (within 1 mm, or 2% for a "
        "big size; in runs since the size check was added), stands when it must, prints without supports. No check "
        "looks for the features a request names (a lid, a handle, holes), so the size column gives the part's "
        "measured outer size (from its STL) to read against the request.", "",
    ]
    if retried:
        lines += [f"Run a second time after failing once (the table shows the second run): {', '.join(retried)}.", ""]
    for why, ids in changed.items():
        lines += [f"Run again after a change ({why}; the table shows the last run): {', '.join(sorted(set(ids)))}.", ""]
    missing = [i for i in order if i not in final]
    if missing:
        lines += [f"Not run yet: {', '.join(missing)}.", ""]
    lines += ["| group | requests | ran | passed | failed | asked a question | outcome as expected |", "|---|---|---|---|---|---|---|"]
    for kind, label in KINDS.items():
        group = [r for r in shown if r["kind"] == kind]
        c = counts(group)
        lines.append(f"| {label} | {c['n']} | {c['ran']} | {c['passed']} | {c['failed']} | {c['asked']} | "
                     f"{sum(_as_expected(r) for r in group)} of {c['n']} |")
    for kind, label in KINDS.items():
        group = [r for r in shown if r["kind"] == kind]
        if not group:
            continue
        lines += ["", f"## {label}", "",
                  "| id | request | what the spec said | outcome | s to first pass | grams | size mm | run s | expected |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in group:
            first = f"{r['first_pass_s']:.0f}" if r["first_pass_s"] is not None else ""
            grams = f"{r['grams']:.1f}" if r["grams"] is not None else ""
            size = " x ".join(f"{v:g}" for v in r["size_mm"]) if r.get("size_mm") else ""
            lines.append(
                f"| {r['id']} | {_cell(r['request'])} | {_cell(said(r['spec'], r['device_id']))} | {_cell(_outcome(r))} | "
                f"{first} | {grams} | {size} | {r['seconds']:.0f} | {r['expect']}{'' if _as_expected(r) else ' (not met)'} |"
            )
    wrong = unasked_passes(shown)
    if wrong:
        lines += ["", "## Passed, but not what was asked", ""]
        for r in wrong:
            size = " x ".join(f"{v:g}" for v in r["size_mm"]) + " mm" if r.get("size_mm") else "size not measured"
            lines.append(f"- **{r['id']}** ({_cell(r['request'])}): the passing part measures {size}. The request can't be "
                         "printed as written, and the designer left the size out.")
    failed = [r for r in shown if r["outcome"] == "failed"]
    if failed:
        lines += ["", "## What failed and why", ""]
        for r in failed:
            lines.append(f"- **{r['id']}** ({_cell(r['request'])}): {_cell(r['reason'])}")
            for lin in r["lineages"]:
                lines.append(f"  - designer {lin['designer_id']} ({_cell(lin['hint'])[:60]}): {lin['status']}, "
                             f"{_cell(lin['reason'] or lin['first_failure'] or '')[:200]}")
    pictures = [r for r in shown if r.get("png")]
    if pictures:
        lines += ["", "## Pictures of the lightest passing design", ""]
        lines += [f"- {r['id']}: ![{r['id']}]({r['png']})" for r in pictures]
    return "\n".join(lines) + "\n"


def measure_rows() -> int:
    """Adds size_mm to passed rows that lack it, measured on the lightest winner's STL from that same run."""
    art, rows, filled = ROOT / "artifacts" / "any_prompt", load_rows(), 0
    for row in rows:
        if row["outcome"] != "passed" or row.get("size_mm"):
            continue
        winners = [lin for lin in row["lineages"] if lin["winner"] and lin["grams"] is not None]
        if not winners:
            continue
        lightest = min(winners, key=lambda lin: lin["grams"])
        row["size_mm"] = stl_size(art / f"{lightest['winner']}.stl")
        filled += bool(row["size_mm"])
    if filled:
        ROWS.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return filled


def sync_docs(line: str) -> list[str]:
    """Write the results sentence into every doc that marks a place for it; the docs that changed."""
    changed = []
    for name in DOCS:
        path = ROOT / name
        if not path.is_file():
            continue
        old = path.read_text(encoding="utf-8")
        new = _LINE.sub(lambda m: f"{m.group(1)}{line}{m.group(2)}", old)
        if new != old:
            path.write_text(new, encoding="utf-8")
            changed.append(name)
    return changed


async def main_async(args, tests: list[dict], settings: dict) -> None:
    from checks.pool import make_pool

    final = latest(load_rows())
    todo = []
    for t in tests:
        prev = final.get(t["id"])
        if args.only and t["id"] not in args.only:
            continue
        if prev is None or args.again:
            todo.append((t, (prev["attempt"] + 1) if prev else 1, args.note if prev else ""))
        elif args.retry_failed and prev["outcome"] == "failed" and prev["attempt"] == 1:
            todo.append((t, 2, ""))
    print(f"{len(todo)} of {len(tests)} requests to run ({settings})", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    art = ROOT / "artifacts" / "any_prompt"
    art.mkdir(parents=True, exist_ok=True)
    pool = make_pool()
    try:
        for i, (test, attempt, why) in enumerate(todo, 1):
            await wait_for_qwen()
            row = await run_one(test, settings, attempt, pool, art, why)
            with ROWS.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"[{i}/{len(todo)}] {test['id']}: {_outcome(row)[:150]} ({row['seconds']:.0f} s)", flush=True)
            (OUT / "RESULTS.md").write_text(report(tests), encoding="utf-8")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Any-prompt test: every request through the general pipeline.")
    ap.add_argument("--only", type=lambda s: set(s.split(",")), default=None, help="comma-separated test ids")
    ap.add_argument("--retry-failed", action="store_true", help="run the ones whose only attempt failed once more")
    ap.add_argument("--again", action="store_true", help="run the chosen ones again whatever happened before")
    ap.add_argument("--note", default="a change", help="with --again: why they are run again, for RESULTS.md")
    ap.add_argument("--measure", action="store_true",
                    help="fill in size_mm for passed rows that lack it, from the STLs still in artifacts/any_prompt")
    ap.add_argument("--report", action="store_true", help="only rebuild RESULTS.md from the rows")
    args = ap.parse_args()
    doc = json.loads(TESTS.read_text(encoding="utf-8"))
    tests, settings = doc["tests"], doc["settings"]
    if args.measure:
        print(f"measured {measure_rows()} rows")
    elif not args.report:
        asyncio.run(main_async(args, tests, settings))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "RESULTS.md").write_text(report(tests), encoding="utf-8")
    rows = load_rows()
    final = latest(rows)
    line = results_line({t["id"]: final[t["id"]] for t in tests if t["id"] in final}, earliest(rows))
    print(line)
    print(f"wrote {OUT / 'RESULTS.md'}")
    if args.report:
        for name in sync_docs(line):
            print(f"{name}: updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
