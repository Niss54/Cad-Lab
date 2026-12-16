"""The facts finalize_demo.sh needs about one recorded live run, all read from files on this machine."""
# usage (scripts/finalize_demo.sh runs these in order):
#   python scripts/demo_facts.py check <run_id> --out DIR [--allow-placeholder] [--allow-estimated]
#                                           DIR/facts.json; exit 3 = placeholder twin, exit 4 = estimated twin
#   python scripts/demo_facts.py readme DIR                                       DIR/fixtures/README.md
#   python scripts/demo_facts.py summary DIR [--replay-check CODE]                the closing summary
# CALIPER_CHECKOUT names the git checkout the run was made in (default: this repo), for the commit it ran at

import argparse
import json
import math
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PLACEHOLDER_EXIT = 3
ESTIMATED_EXIT = 4

from twins.accuracy import CHECK_BEFORE_PRINTING, accuracy_note, twin_accuracy  # noqa: E402


def checkout() -> Path:
    return Path(os.getenv("CALIPER_CHECKOUT") or ROOT).expanduser()


def _git(*args: str) -> str:
    done = subprocess.run(["git", "-C", str(checkout()), *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def head_at(when: datetime) -> str | None:
    """The commit the checkout had out at `when`, from its HEAD reflog (newest entry first)."""
    for line in _git("log", "-g", "--date=unix", "--format=%h %gd", "HEAD").splitlines():
        sha, ref = line.split(" ", 1)
        # ref looks like HEAD@{1760154672}
        stamp = ref[ref.find("{") + 1 : ref.rfind("}")]
        if stamp.isdigit() and int(stamp) <= when.timestamp():
            return sha
    return None


def twin_at_run(device_id: str, when: datetime, commit: str | None) -> tuple[dict | None, str]:
    """The twin the run loaded (POST /runs reads the twin file at the start) and how we know."""
    from twins.models import LIBRARY

    path = LIBRARY / f"{device_id}.json"
    if path.is_file() and path.stat().st_mtime <= when.timestamp():
        return json.loads(path.read_text(encoding="utf-8")), "the twin file, unchanged since before the run started"
    if commit:
        text = _git("show", f"{commit}:twins/library/{device_id}.json")
        if text:
            return json.loads(text), f"the twin file at commit {commit} (it changed after the run)"
    return None, "unknown: the twin file changed after the run and git has no earlier copy"


def pick_winner(events: list) -> dict | None:
    """The passed design with the fewest grams (to 0.1 g); a tie goes to the one that passed first."""
    passed = [e for e in events if e.type == "candidate_passed"]
    if not passed:
        return None

    def key(e):
        grams = e.report.grams_est
        return (round(grams, 1) if grams is not None else math.inf, e.t)

    best = min(passed, key=key)
    return {"design_id": best.design_id, "grams_est": best.report.grams_est, "t": best.t}


def twin_size(twin: dict) -> str:
    """W x H x D in mm, as the twin frame has it (X width, Z height, Y thickness)."""
    from twins.models import DeviceTwin

    x, y, z = DeviceTwin.model_validate(twin).bbox_mm()
    return f"{x:g}x{z:g}x{y:g}"


def facts(run_id: str) -> dict:
    # first_green.py sits next to this file
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    from api import store
    from first_green import summarize

    run = store.get_run(run_id)
    if run is None:
        raise SystemExit(f"no run {run_id} in {store.db_path()}: give a live run recorded on this machine")
    log_path = store.run_log_path(run_id)
    if not log_path.is_file():
        raise SystemExit(f"no event log for {run_id} at {log_path}")
    lines = log_path.read_text(encoding="utf-8").splitlines()
    stats = summarize(lines)

    from pydantic import ValidationError

    from api.events import parse_event

    events = []
    for line in lines:
        try:
            events.append(parse_event(line))
        except ValidationError:
            pass
    started = datetime.fromisoformat(run["run"]["started_at"])
    commit = head_at(started)
    device_id = run["run"]["device_id"]
    twin, basis = twin_at_run(device_id, started, commit)
    name = twin["name"] if twin else None
    return {
        "run_id": run_id,
        "started_at_utc": started.isoformat(),
        "started_local": started.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
        "commit": commit,
        "commit_basis": f"the HEAD of {checkout()} when the run started, from git reflog",
        "device_id": device_id,
        "twin_name": name,
        "twin_size_whd_mm": twin_size(twin) if twin else None,
        "twin_basis": basis,
        # an unknown twin counts as a placeholder: the final demo has to show which twin it used
        "placeholder": name is None or twin_accuracy(name) == "placeholder",
        "twin_accuracy": twin_accuracy(name) if name else "placeholder",
        "designers": stats["designers"],
        "winners": stats["winners"],
        "finished": stats["finished"],
        "first_green_s": stats["first_green_s"],
        "first_green_design": stats["first_green_design"],
        "total_s": stats["total_s"],
        "tok_per_s_generating": stats["tok_per_s_generating"],
        "tok_per_s_mean": stats["tok_per_s_mean"],
        "winner": pick_winner(events),
    }


def accuracy(f: dict) -> str:
    """The twin accuracy of a facts dict; facts written before the field existed are read by placeholder and name."""
    if f.get("twin_accuracy"):
        return f["twin_accuracy"]
    if f["placeholder"] or not f.get("twin_name"):
        return "placeholder"
    return twin_accuracy(f["twin_name"])


def refusal(f: dict, allow_placeholder: bool, allow_estimated: bool) -> tuple[int, str] | None:
    """(exit code, why) when this run's twin can't stand as the final demo without its flag, else None."""
    acc = accuracy(f)
    if acc == "placeholder" and not allow_placeholder:
        return PLACEHOLDER_EXIT, (
            f"REFUSED: {f['run_id']} used a placeholder twin ({f['twin_name'] or 'unknown'}). The final demo must use "
            "the measured twin. Record a new run with the real twin, or pass --allow-placeholder for a test.")
    if acc == "estimated" and not allow_estimated:
        return ESTIMATED_EXIT, (
            f"REFUSED: {f['run_id']} used a twin whose USB-C position is estimated, not measured ({f['twin_name']}). "
            "Pass --allow-estimated to record it under that label, or measure the port and record a new run.")
    return None


def readme(f: dict) -> str:
    twin = f"\"{f['twin_name']}\", {f['twin_size_whd_mm']} mm (W x H x D)" if f["twin_name"] else "unknown"
    acc = accuracy(f)
    kind = {"placeholder": "placeholder twin", "estimated": "estimated twin"}.get(acc, "twin")
    lines = [
        "# Replay fixture",
        "",
        f"`demo_run.jsonl` is {f['run_id']}, recorded on the GX10 at {f['started_local']} ({f['started_at_utc']}), "
        f"commit {f['commit'] or 'unknown'} ({f['commit_basis']}), {kind} {twin}.",
    ]
    if acc == "placeholder":
        lines.append("To be replaced by the real MB169CK demo recording." if f["device_id"] == "zenscreen"
                     else "To be replaced by a recording made with a measured twin.")
    elif acc == "estimated":
        lines.append(f"Twin accuracy: estimated ({accuracy_note(acc)}). The body size is real; the port's place is a "
                     "guess. To be replaced by a recording made after the port is measured.")
    else:
        lines.append("Twin accuracy: measured.")
    first = f"first green at {f['first_green_s']:.1f} s" if f["first_green_s"] is not None else "no design passed"
    lines += [
        "",
        f"The run: {f['designers']} designers, {f['winners']} winners, {first}, {f['total_s']:.1f} s in all.",
        "With `REPLAY=true` the API plays these events at their recorded times. `demo_assets/` holds each winner's "
        "STL and render and the renders the recommender looked at.",
        "",
        "Made with `scripts/export_run.py` (after a demo: `bash scripts/finalize_demo.sh <run_id>` on the GX10).",
    ]
    return "\n".join(lines) + "\n"


def summary(out: Path, replay_code: int | None) -> str:
    f = json.loads((out / "facts.json").read_text(encoding="utf-8"))
    lines = [f"Demo run {f['run_id']} ({f['started_local']}, twin: {f['twin_name'] or 'unknown'})"]
    acc = accuracy(f)
    lines.append(f"  twin accuracy: {acc}" + (f" ({accuracy_note(acc)})" if accuracy_note(acc) else ""))
    if f["first_green_s"] is not None:
        lines.append(f"  time to first green: {f['first_green_s']:.1f} s ({f['first_green_design']})")
    else:
        lines.append("  time to first green: none, no design passed")
    lines.append(f"  winners: {f['winners']} of {f['designers']} designers")
    lines.append(f"  total: {f['total_s']:.1f} s")
    if f["tok_per_s_generating"] is not None:
        lines.append(f"  Qwen tokens/s: {f['tok_per_s_generating']:.0f} while generating, {f['tok_per_s_mean']:.0f} mean")
    w = f["winner"]
    if w:
        report_path = out / "print" / w["design_id"] / "print_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
        grams = report["grams"] if report else w["grams_est"]
        lines.append(f"  winning design: {w['design_id']}, {grams:.1f} g PLA solid (fewest grams; passed at {w['t']:.1f} s)")
        if report:
            ready = "yes" if report["print_ready"] else "no: " + " ".join(report["reasons"])
            lines.append(f"  print-ready: {ready}")
    else:
        lines.append("  winning design: none")
    if replay_code is not None:
        lines.append(f"  replay check: {'OK' if replay_code == 0 else 'FAILED (see above)'}")
    if acc == "placeholder":
        lines.append("DO NOT PRINT: made for a placeholder device twin, not the real screen.")
    elif acc == "estimated":
        lines.append(CHECK_BEFORE_PRINTING)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Facts about a recorded live run, for finalize_demo.sh.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("run_id")
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--allow-placeholder", action="store_true")
    c.add_argument("--allow-estimated", action="store_true")
    r = sub.add_parser("readme")
    r.add_argument("out", type=Path)
    s = sub.add_parser("summary")
    s.add_argument("out", type=Path)
    s.add_argument("--replay-check", type=int)
    args = ap.parse_args(argv)

    if args.cmd == "check":
        f = facts(args.run_id)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "facts.json").write_text(json.dumps(f, indent=1), encoding="utf-8")
        print(f"{f['run_id']}: started {f['started_local']}, commit {f['commit']}, twin: {f['twin_name']} ({f['twin_basis']})")
        print(f"twin accuracy: {accuracy(f)}")
        refused = refusal(f, args.allow_placeholder, args.allow_estimated)
        if refused:
            print(refused[1])
            return refused[0]
        if accuracy(f) == "placeholder":
            print("placeholder twin allowed for this test run (--allow-placeholder)")
        elif accuracy(f) == "estimated":
            print("estimated twin allowed (--allow-estimated): everything made from this run says so")
        if not f["finished"]:
            print(f"WARNING: {f['run_id']} has no run_done yet; finalize it after the run ends")
        return 0
    if args.cmd == "readme":
        f = json.loads((args.out / "facts.json").read_text(encoding="utf-8"))
        (args.out / "fixtures").mkdir(parents=True, exist_ok=True)
        (args.out / "fixtures" / "README.md").write_text(readme(f), encoding="utf-8")
        return 0
    print(summary(args.out, args.replay_check))
    return 0


if __name__ == "__main__":
    sys.exit(main())
