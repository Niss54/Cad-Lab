"""Copies what the UI reads from the GX10 into fixtures/static/, so the website can replay when the GX10 is offline.

Every file is the API's own answer (GET /twins, /tasks, /review/examples, /results, /runs/{id}, /designs/{id}/print*)
for the run in fixtures/demo_run.jsonl, fetched from the API that recorded it. ui/scripts/build_static_data.mjs
bundles them with the site.

usage: python scripts/export_static.py [--api http://169.233.72.176:8080] [--check]
"""

import argparse
import re
import filecmp
import json
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "fixtures" / "demo_run.jsonl"
ASSETS = ROOT / "fixtures" / "demo_assets"
OUT = ROOT / "fixtures" / "static"


def get(api: str, path: str) -> bytes:
    with urllib.request.urlopen(api + path, timeout=120) as res:
        return res.read()


def get_json(api: str, path: str):
    return json.loads(get(api, path))


def save_json(folder: Path, name: str, value) -> None:
    (folder / name).write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def recorded_run() -> tuple[str, list[str], list[str]]:
    """The run id, its winners, and every design id its events name (the ones a replay can select)."""
    run_id, winners, designs = None, [], set()
    for line in EVENTS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        run_id = run_id or event["run_id"]
        if event["type"] == "run_done":
            winners = event["winners"]
        for design_id in (event.get("design_id"), (event.get("report") or {}).get("design_id")):
            if design_id:
                designs.add(design_id)
        for url in event.get("png_urls") or []:
            if m := re.fullmatch(r"/designs/([^/]+)/png", url):
                designs.add(m.group(1))
    if not run_id:
        sys.exit(f"{EVENTS} has no events")
    return run_id, winners, sorted(designs)


def export(api: str, folder: Path) -> None:
    run_id, winners, design_ids = recorded_run()
    try:
        record = get_json(api, f"/runs/{run_id}")
    except urllib.error.HTTPError as e:
        sys.exit(f"{api} doesn't know {run_id} ({e.code}): export from the API that recorded it (the GX10's)")
    status = get_json(api, "/status")

    # the run as a replay: its own record, the machine that recorded it, and only the files the site carries
    assets = {p.name for p in ASSETS.iterdir()} if ASSETS.is_dir() else set()
    record["run"]["source"] = "replay"
    record["recorded_on"] = {"host": status.get("host"), "machine": status.get("machine")}
    record["designs"] = [
        {"id": d["id"], "has_stl": f"{d['id']}.stl" in assets, "has_png": f"{d['id']}.png" in assets} for d in record["designs"]
    ]
    save_json(folder, "run.json", record)
    for name, path in (("twins.json", "/twins"), ("tasks.json", "/tasks"), ("review_examples.json", "/review/examples")):
        save_json(folder, name, get_json(api, path))
    save_json(folder, "results.json", get_json(api, "/results"))
    # Recent runs, as a replay knows them: only the recorded run
    runs = [r for r in get_json(api, "/runs?limit=200") if r.get("id") == run_id]
    save_json(folder, "runs.json", [{**r, "source": "replay"} for r in runs])

    # each design's own files (report, design file, dimensions), for the ones the API keeps
    designs = folder / "designs"
    designs.mkdir(exist_ok=True)
    for design_id in design_ids:
        for name in ("report.json", "template.json", "dims.csv"):
            try:
                (designs / f"{design_id}.{name}").write_bytes(get(api, f"/designs/{design_id}/{name}"))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise

    # the print checks for each winner, with the files they offer for download
    prints = folder / "print"
    prints.mkdir(exist_ok=True)
    for design_id in winners:
        try:
            report = get_json(api, f"/designs/{design_id}/print")
        except urllib.error.HTTPError as e:
            print(f"  no print report for {design_id} ({e.code}); skipped")
            continue
        save_json(prints, f"{design_id}.json", report)
        (prints / f"{design_id}_print.stl").write_bytes(get(api, f"/designs/{design_id}/print.stl"))
        if report.get("three_mf"):
            (prints / f"{design_id}_print.3mf").write_bytes(get(api, f"/designs/{design_id}/print.3mf"))
        (prints / f"{design_id}_print.md").write_bytes(get(api, f"/designs/{design_id}/print.md"))
    print(f"exported {run_id} ({len(winners)} winners) from {api} ({status.get('host')}, {status.get('machine')})")


def same(a: Path, b: Path) -> list[str]:
    diff = filecmp.dircmp(a, b)
    out = [f"{n} differs" for n in diff.diff_files] + [f"{n} only in the new export" for n in diff.left_only]
    out += [f"{n} only in fixtures/static" for n in diff.right_only]
    for name, sub in diff.subdirs.items():
        out += [f"{name}/{line}" for line in same(a / name, b / name)]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://169.233.72.176:8080")
    ap.add_argument("--check", action="store_true", help="only say whether fixtures/static/ matches the API now")
    args = ap.parse_args()
    api = args.api.rstrip("/")
    if not args.check:
        shutil.rmtree(OUT, ignore_errors=True)
        OUT.mkdir(parents=True)
        export(api, OUT)
        return
    with tempfile.TemporaryDirectory() as tmp:
        export(api, Path(tmp))
        changes = same(Path(tmp), OUT) if OUT.is_dir() else ["fixtures/static/ is missing"]
    for line in changes:
        print("  " + line)
    print("fixtures/static/ matches the API" if not changes else f"{len(changes)} difference(s): run without --check")
    sys.exit(1 if changes else 0)


if __name__ == "__main__":
    main()
