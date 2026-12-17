"""Time to first green: from a run's events, when the first design passed, how many won, total time, Qwen tokens/s."""
# usage: python scripts/first_green.py run_ab12cd34             a live run on this machine (artifacts/runs/<id>.jsonl)
#        python scripts/first_green.py fixtures/demo_run.jsonl   any events file, e.g. an exported run
# times are seconds since the run started, as the events record them

import argparse
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def summarize(lines: list[str]) -> dict:
    from pydantic import ValidationError

    from api.events import parse_event

    events, bad = [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            events.append(parse_event(line))
        except ValidationError:
            bad += 1
    events.sort(key=lambda e: e.t)
    passed = [e for e in events if e.type == "candidate_passed"]
    done = next((e for e in events if e.type == "run_done"), None)
    steps = [e for e in events if e.type != "telemetry"]
    total = done.t if done else (steps[-1].t if steps else 0.0)
    # telemetry counts every request llama-server serves, not only this run's
    tok = [e.tok_per_s for e in events if e.type == "telemetry" and e.t <= total]
    busy = [x for x in tok if x > 0]
    return {
        "run_id": events[0].run_id if events else None,
        "designers": len({e.designer_id for e in events if e.type == "designer_started"}),
        "finished": done is not None,
        "first_green_s": passed[0].t if passed else None,
        "first_green_design": passed[0].design_id if passed else None,
        "winners": len(done.winners) if done else len(passed),
        "total_s": total,
        "tok_per_s_mean": mean(tok) if tok else None,
        "tok_per_s_generating": mean(busy) if busy else None,
        "tok_per_s_peak": max(tok) if tok else None,
        "telemetry_samples": len(tok),
        "bad_lines": bad,
    }


def _events_file(arg: str) -> Path:
    path = Path(arg)
    if path.is_file():
        return path
    from api import store

    return store.run_log_path(arg)


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Time to first passed design, winners, total time and tokens/s of a run.")
    ap.add_argument("run", help="a run id (its log in ARTIFACT_DIR/runs/) or an events .jsonl file")
    args = ap.parse_args(argv)
    path = _events_file(args.run)
    if not path.is_file():
        print(f"no events at {path}: give a live run's id on the machine that ran it, or a .jsonl file")
        return 1
    s = summarize(path.read_text(encoding="utf-8").splitlines())

    print(f"run {s['run_id']}, {s['designers']} designers, {'finished' if s['finished'] else 'NOT finished yet'}")
    if s["first_green_s"] is None:
        print("first green: none, no design passed")
    else:
        print(f"first green: {s['first_green_s']:.1f} s ({s['first_green_design']})")
    print(f"winners: {s['winners']}")
    print(f"total: {s['total_s']:.1f} s")
    if s["telemetry_samples"]:
        print(
            f"Qwen tokens/s: {s['tok_per_s_generating'] or 0:.0f} while generating, {s['tok_per_s_mean']:.0f} mean over the run, "
            f"{s['tok_per_s_peak']:.0f} peak ({s['telemetry_samples']} samples; counts every request on llama-server)"
        )
    else:
        print("Qwen tokens/s: no telemetry in these events")
    if s["bad_lines"]:
        print(f"({s['bad_lines']} lines didn't parse and were skipped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
