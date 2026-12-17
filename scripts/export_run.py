"""Export a live run for offline replay: its events to fixtures/demo_run.jsonl, its STL/PNG files to fixtures/demo_assets/."""
# usage, on the GX10 where the run's files are: python scripts/export_run.py run_ab12cd34
# then REPLAY=true in .env plays it back, files included, with no network or Qwen

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def export(run_id: str, out_dir: Path) -> dict:
    from pydantic import ValidationError

    from api import store
    from api.events import parse_event

    log_path = store.run_log_path(run_id)
    if not log_path.is_file():
        raise FileNotFoundError(f"no event log for {run_id} at {log_path} (only live runs have one)")
    events, skipped = [], 0
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            events.append(parse_event(line))
        except ValidationError:
            skipped += 1
    # the loop's events and the telemetry come from two threads; replay wants them in time order
    events.sort(key=lambda e: e.t)

    assets = out_dir / "demo_assets"
    assets.mkdir(parents=True, exist_ok=True)
    (out_dir / "demo_run.jsonl").write_text("".join(e.model_dump_json() + "\n" for e in events), encoding="utf-8")

    # winners need their STL and render; designs the recommender looked at need their render
    winners = {e.design_id for e in events if e.type == "candidate_passed"}
    reviewed = {
        m.group(1)
        for e in events
        if e.type == "iteration_done"
        for url in e.png_urls
        if (m := re.match(r"^/designs/([^/]+)/png$", url))
    }
    copied, missing = [], []
    for design_id in sorted(winners | reviewed):
        for suffix in (".stl", ".png") if design_id in winners else (".png",):
            src = store.artifact_dir() / f"{design_id}{suffix}"
            if src.is_file():
                shutil.copy2(src, assets / src.name)
                copied.append(src.name)
            else:
                missing.append(src.name)
    return {
        "events": len(events),
        "skipped": skipped,
        "finished": any(e.type == "run_done" for e in events),
        "winners": len(winners),
        "copied": copied,
        "missing": missing,
    }


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Export a live run for offline replay.")
    ap.add_argument("run_id")
    ap.add_argument("--out", default=str(ROOT / "fixtures"), help="folder for demo_run.jsonl and demo_assets/")
    args = ap.parse_args()
    try:
        r = export(args.run_id, Path(args.out))
    except FileNotFoundError as e:
        print(e)
        return 1
    print(f"{r['events']} events -> {Path(args.out) / 'demo_run.jsonl'}" + (f" ({r['skipped']} bad lines skipped)" if r["skipped"] else ""))
    print(f"{r['winners']} winners; copied {len(r['copied'])} files to {Path(args.out) / 'demo_assets'}")
    if r["missing"]:
        print(f"missing (the viewer will show no mesh/render for these): {', '.join(r['missing'])}")
    if not r["finished"]:
        print("warning: the run has no run_done yet; export again once it finishes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
