"""Request fidelity, live: each request in TESTS goes through a running API's POST /runs exactly like the website's
Run, one at a time; what the spec understood, the designers' ideas and the outcome go to
eval/results_request_fidelity/, with the lightest passing design's picture."""
# usage, on the GX10 under the Qwen lock, against an API started from this checkout:
#   flock ~/qwen.lock python scripts/request_fidelity_test.py --api http://127.0.0.1:8093
#   flock ~/qwen.lock python scripts/request_fidelity_test.py --api ... --only rf4_door_hook --note "why again"
#   python scripts/request_fidelity_test.py --report        only rebuild RESULTS.md from the rows

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "results_request_fidelity"
ROWS = OUT / "rows.jsonl"
# the settings every request runs with: 4 designers, a 180 s budget, the website's own iteration count
SETTINGS = {"n_designers": 4, "time_budget_s": 180}
# made up for this test: different objects, some with sizes and some without, one device stand (a picked device,
# like the demo), one figure made of basic shapes
TESTS = [
    {"id": "rf1_monitor_stand", "device_id": "zenscreen",
     "request": "A desk stand that leans this monitor back 20 degrees and keeps its USB-C port free"},
    {"id": "rf2_robot_figure", "device_id": None,
     "request": "A small toy robot figure built from basic shapes: a box body, a smaller box head with two round "
                "eyes, two cylinder arms and two block legs"},
    {"id": "rf3_plant_pot", "device_id": None,
     "request": "A round plant pot 90 mm across and 75 mm tall with a drainage hole in the bottom"},
    {"id": "rf4_door_hook", "device_id": None,
     "request": "A hook that hangs over the top of a 40 mm thick door, for hanging a backpack"},
    {"id": "rf5_bookend", "device_id": None, "request": "A bookend that keeps a row of books standing upright on a shelf"},
    {"id": "rf6_toothbrush_holder", "device_id": None,
     "request": "A wall-mounted toothbrush holder with three 15 mm holes in a row and two screw holes to fix it to the wall"},
    {"id": "rf7_soap_dish", "device_id": None, "request": "A soap dish with raised ridges and slots so the water drains away"},
    {"id": "rf8_pencil_tray", "device_id": None,
     "request": "A rectangular pencil tray 180 mm long with 3 mm walls and two dividers inside"},
]


def commit() -> str | None:
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return head or None


def wait_idle(client: httpx.Client, api: str, give_up_s: float = 1800) -> None:
    """Wait until neither this API nor the live one on :8080 is running anything, so a test never shares Qwen."""
    t0 = time.monotonic()
    while True:
        busy = []
        for url in (api, "http://127.0.0.1:8080"):
            try:
                s = client.get(f"{url}/status", timeout=5).json()
                if s.get("live_run") or s.get("review"):
                    busy.append(url)
            except httpx.HTTPError:
                pass
        if not busy:
            return
        if time.monotonic() - t0 > give_up_s:
            raise RuntimeError(f"still busy after {give_up_s:g} s: {busy}")
        time.sleep(5)


class Yielded(Exception):
    """The live API on :8080 started a job, so this test run was stopped to leave Qwen and the CPU to it."""


def live_busy(client: httpx.Client) -> bool:
    try:
        s = client.get("http://127.0.0.1:8080/status", timeout=5).json()
    except httpx.HTTPError:
        return False
    return bool(s.get("live_run") or s.get("review"))


def events_of(api: str, run_id: str, stop=None, timeout_s: float = 900) -> list[dict]:
    """Every event of the run, from the run's own socket (a late listener gets the ones so far first).
    stop() is asked every 10 s; when it says yes the run is cancelled and Yielded raised."""
    from websockets.sync.client import connect

    out: list[dict] = []
    deadline = time.monotonic() + timeout_s
    check = time.monotonic() + 10
    with connect(api.replace("http", "ws", 1) + f"/ws/runs/{run_id}", open_timeout=10) as sock:
        while time.monotonic() < deadline:
            if stop is not None and time.monotonic() > check:
                check = time.monotonic() + 10
                if stop():
                    httpx.post(f"{api}/runs/{run_id}/cancel", timeout=10)
                    raise Yielded(run_id)
            try:
                e = json.loads(sock.recv(timeout=5))
            except TimeoutError:
                continue
            if e.get("type") == "telemetry":
                continue
            out.append(e)
            if e.get("type") == "run_done":
                break
    return out


def summarize(test: dict, events: list[dict]) -> dict:
    sheet = next((e["sheet"] for e in events if e["type"] == "spec_ready"), None)
    ideas = {e["designer_id"]: e["hint"] for e in events if e["type"] == "designer_started"}
    passed = [e for e in events if e["type"] == "candidate_passed"]
    dead = {e["designer_id"]: e["reason"] for e in events if e["type"] == "designer_dead"}
    # each designer's latest report, for the ones that never passed
    last = {}
    for e in events:
        if e["type"] == "iteration_done":
            last[e["designer_id"]] = e["report"]
    best = min(passed, key=lambda e: e["report"].get("grams_est") or float("inf")) if passed else None
    row = {
        "sheet": sheet, "ideas": [ideas[k] for k in sorted(ideas)], "winners": len(passed),
        "first_pass_s": min(e["t"] for e in passed) if passed else None,
        "best": None, "dead": [f"d{k}: {v}" for k, v in sorted(dead.items())],
    }
    if best is not None:
        r = best["report"]
        row["best"] = {"design_id": best["design_id"], "hint": ideas.get(best["designer_id"]), "grams": r.get("grams_est"),
                       "bbox_mm": r.get("bbox_mm"), "sizes_match": r.get("sizes_match"), "tilt_deg": r.get("tilt_deg")}
    else:
        reasons = [r["reasons"][-1] for r in last.values() if r.get("reasons")]
        row["closest_failure"] = reasons[0] if reasons else ""
    return row


def run_one(client: httpx.Client, api: str, test: dict, why: str = "") -> dict:
    row = {"id": test["id"], "request": test["request"], "device_id": test["device_id"], "commit": commit(),
           "why_again": why, "started_at": datetime.now().isoformat(timespec="seconds"), **SETTINGS}
    wait_idle(client, api)
    t0 = time.monotonic()
    r = client.post(f"{api}/runs", json={"request": test["request"], "device_id": test["device_id"], **SETTINGS},
                    timeout=180)
    r.raise_for_status()
    body = r.json()
    if "question" in body:
        row.update(outcome="question", question=body["question"], seconds=round(time.monotonic() - t0, 1))
        return row
    run_id = body["run_id"]
    row["run_id"] = run_id
    events = events_of(api, run_id, stop=lambda: live_busy(client))
    row.update(summarize(test, events))
    row["outcome"] = "passed" if row["winners"] else "failed"
    row["seconds"] = round(time.monotonic() - t0, 1)
    if row.get("best"):
        png = client.get(f"{api}/designs/{row['best']['design_id']}/png", timeout=30)
        if png.status_code == 200:
            (OUT / "png").mkdir(parents=True, exist_ok=True)
            (OUT / "png" / f"{test['id']}.png").write_bytes(png.content)
            row["png"] = f"png/{test['id']}.png"
    return row


def _sizes(sheet: dict | None) -> str:
    sizes = (sheet or {}).get("sizes") or []
    return ", ".join(f"{s['what']} {s['mm']:g} mm ({s['kind']})" for s in sizes) or "none given"


def _match(best: dict | None) -> str:
    if not best or best.get("sizes_match") is None:
        return "not applicable" if best else ""
    return "; ".join(f"{m['what']} {m['asked_mm']:g} -> {m['got_mm'] if m['got_mm'] is not None else 'none'} "
                     f"({'ok' if m['ok'] else 'off'})" for m in best["sizes_match"])


def cell(text) -> str:
    return " ".join(str(text).replace("|", "/").split())


def report() -> None:
    rows = [json.loads(x) for x in ROWS.read_text(encoding="utf-8").splitlines() if x.strip()] if ROWS.is_file() else []
    latest: dict[str, dict] = {}
    for row in rows:
        latest[row["id"]] = row
    again = sorted({r["id"] for r in rows if r.get("why_again")})
    lines = [
        "# Request fidelity: what each request was read as and what got built", "",
        "Generated by scripts/request_fidelity_test.py from rows.jsonl. Regenerate rather than edit: "
        "`python scripts/request_fidelity_test.py --report`.", "",
        f"Each request went through a live API's POST /runs like the website's Run ({SETTINGS['n_designers']} "
        f"designers, {SETTINGS['time_budget_s']} s), one at a time with no other Qwen job. The table shows each "
        "request's last run" + (f"; run again after a change: {', '.join(again)}." if again else "."), "",
        "| id | request | device | designing | sizes read | ideas | outcome | lightest winner | matches your sizes |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for t in TESTS:
        r = latest.get(t["id"])
        if r is None:
            continue
        sheet = r.get("sheet") or {}
        device = sheet.get("device_id") or t["device_id"] or ""
        if r["outcome"] == "question":
            outcome = f"asked: {r['question']}"
        elif r["outcome"] == "passed":
            outcome = f"passed ({r['winners']} of {r['n_designers']}), first at {r['first_pass_s']:.0f} s"
        else:
            outcome = f"failed: {r.get('closest_failure', '')[:160]}"
        best = r.get("best")
        winner = (f"{best['hint']}; {' x '.join(f'{v:.0f}' for v in best['bbox_mm'])} mm, {best['grams']:.1f} g"
                  if best else "")
        lines.append(" | ".join(["", t["id"], cell(t["request"]), cell(device), cell(sheet.get("part", "")),
                                 cell(_sizes(sheet)), cell(" / ".join(r.get("ideas", []))), cell(outcome),
                                 cell(winner), cell(_match(best)), ""]).strip())
    lines += ["", "## Pictures of the lightest passing design", ""]
    lines += [f"- {t['id']}: ![{t['id']}](png/{t['id']}.png)" for t in TESTS if (latest.get(t["id"]) or {}).get("png")]
    (OUT / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT / 'RESULTS.md'} ({len(latest)} requests)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8093")
    ap.add_argument("--only", default="", help="comma-separated ids")
    ap.add_argument("--note", default="", help="why these run again")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.report:
        only = {x for x in args.only.split(",") if x}
        with httpx.Client() as client:
            for test in TESTS:
                if only and test["id"] not in only:
                    continue
                print(f"{datetime.now():%H:%M:%S} {test['id']}: {test['request']}", flush=True)
                try:
                    for _ in range(4):
                        try:
                            row = run_one(client, args.api, test, args.note)
                            break
                        except Yielded as y:
                            # the live API got a job: this run was stopped; the same request runs again after it
                            print(f"  yielded {y} to a live job on :8080, will run it again", flush=True)
                    else:
                        raise RuntimeError("yielded to live jobs 4 times")
                except Exception as e:
                    row = {"id": test["id"], "request": test["request"], "device_id": test["device_id"],
                           "outcome": "failed", "closest_failure": f"error: {type(e).__name__}: {e}"[:300],
                           "why_again": args.note, **SETTINGS}
                with ROWS.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                print(f"  -> {row['outcome']} {row.get('run_id', '')} {row.get('seconds', '')} s", flush=True)
    report()


if __name__ == "__main__":
    main()
