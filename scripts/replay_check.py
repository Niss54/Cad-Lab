"""Plays an exported run through a temporary API in replay mode and checks what the UI gets from it."""
# usage, on the GX10 from the repo root:
#   python scripts/replay_check.py export/demo/<run_id>/fixtures [--port 8090] [--speed 20] [--hold 0]
#   python scripts/replay_check.py fixtures            the committed fixture
# the folder holds demo_run.jsonl and demo_assets/. The temporary API uses its own empty database and artifacts
# folder (nothing touches caliper.db) and shuts itself down: when the check ends, or after --cap seconds at most.

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def recorded(fixture: Path) -> dict:
    """What the recording itself holds, to compare the replay against."""
    events = [json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines() if line.strip()]
    kinds = Counter(e["type"] for e in events)
    done = next((e for e in events if e["type"] == "run_done"), None)
    spec = next((e for e in events if e["type"] == "spec_ready"), None)
    tel = [e for e in events if e["type"] == "telemetry"]
    return {
        "events": len(events),
        "designers": kinds["designer_started"],
        "passed": kinds["candidate_passed"],
        "winners": done["winners"] if done else [],
        "seconds": done["t"] if done else None,
        "device_id": spec["sheet"]["device_id"] if spec else None,
        "telemetry": len(tel),
        # the UI's Activity line: samples where Qwen and the checker were both working (ChipTimeline.bothBusy)
        "both_busy_pct": round(100 * sum(e["tok_per_s"] > 0 and e["checks_per_s"] > 0 for e in tel) / len(tel), 1)
        if tel else None,
    }


def received(events: list[dict]) -> dict:
    kinds = Counter(e["type"] for e in events)
    done = next((e for e in events if e["type"] == "run_done"), None)
    return {
        "designers": kinds["designer_started"],
        "passed": kinds["candidate_passed"],
        "winners": done["winners"] if done else [],
        "telemetry": kinds["telemetry"],
    }


def _free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def start_api(port: int, folder: Path, speed: float, cap_s: int, work: Path) -> subprocess.Popen:
    env = {
        **os.environ,
        "REPLAY": "true",
        "REPLAY_SPEED": str(speed),
        "REPLAY_FIXTURE": str(folder / "demo_run.jsonl"),
        "DEMO_ASSETS_DIR": str(folder / "demo_assets"),
        # its own database and artifacts: a check never writes into the real ones
        "DB_PATH": str(work / "caliper.db"),
        "ARTIFACT_DIR": str(work / "artifacts"),
    }
    cmd = [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", str(port)]
    if shutil.which("timeout"):
        # coreutils timeout stops it even if this script is killed first
        cmd = ["timeout", str(cap_s)] + cmd
    log = (work / "api.log").open("w")
    return subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)


def check(folder: Path, port: int, speed: float, hold_s: float, cap_s: int) -> int:
    import httpx
    from websockets.sync.client import connect

    fixture = folder / "demo_run.jsonl"
    if not fixture.is_file():
        print(f"FAIL  no {fixture}")
        return 1
    want = recorded(fixture)
    if not _free(port):
        print(f"FAIL  port {port} is already in use; nothing was started")
        return 1
    base = f"http://127.0.0.1:{port}"
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="replay_check_") as tmp:
        work = Path(tmp)
        proc = start_api(port, folder, speed, cap_s, work)
        try:
            with httpx.Client(base_url=base, timeout=30) as http:
                for _ in range(60):
                    try:
                        if http.get("/status").json().get("replay"):
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.5)
                else:
                    print(f"FAIL  the temporary API didn't come up on :{port}:\n{(work / 'api.log').read_text()[-1500:]}")
                    return 1
                run_id = http.post("/runs", json={"request": "replay check", "device_id": want["device_id"]}).json()["run_id"]
                events = []
                # the socket sends the run's backlog first, then the rest as it plays
                deadline = time.monotonic() + (want["seconds"] or 600) / speed + 60
                with connect(f"ws://127.0.0.1:{port}/ws/runs/{run_id}", max_size=None) as sock:
                    while not events or events[-1]["type"] != "run_done":
                        if time.monotonic() > deadline:
                            problems.append("no run_done before the deadline")
                            break
                        events.append(json.loads(sock.recv(timeout=60)))
                got = received(events)
                run = http.get(f"/runs/{run_id}").json()

                print(f"Replay of {fixture} on :{port} at {speed:g}x, run {run_id}")
                print(f"  source: {run['run']['source']}")
                print(f"  tiles (designers): {got['designers']} of {want['designers']} recorded")
                print(f"  winners: {len(got['winners'])} of {len(want['winners'])} recorded")
                print(f"  telemetry samples played: {got['telemetry']} of {want['telemetry']} recorded")
                print(f"  Activity: GPU and CPU both busy for {want['both_busy_pct']}% of the recorded samples")
                if run["run"]["source"] != "replay":
                    problems.append(f"GET /runs says source {run['run']['source']!r}, not 'replay'")
                if got["designers"] != want["designers"]:
                    problems.append(f"{got['designers']} tiles, the recording has {want['designers']}")
                if len(got["winners"]) != len(want["winners"]) or got["passed"] != want["passed"]:
                    problems.append(f"{len(got['winners'])} winners, the recording has {len(want['winners'])}")
                if want["telemetry"] and not got["telemetry"]:
                    problems.append("no telemetry reached the socket, so Activity would be empty")
                # every winner's mesh and render, as the viewer asks for them
                for design_id in got["winners"]:
                    for kind in ("stl", "png"):
                        r = http.get(f"/designs/{design_id}/{kind}")
                        size = len(r.content) if r.status_code == 200 else 0
                        print(f"  {design_id} {kind}: HTTP {r.status_code}, {size:,} bytes")
                        if r.status_code != 200 or not size:
                            problems.append(f"{design_id}.{kind} isn't served")
                if hold_s > 0:
                    print(f"  holding for {hold_s:g} s: http://{socket.gethostname()}:{port}/ (or this machine's IP)")
                    time.sleep(hold_s)
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
    for p in problems:
        print(f"FAIL  {p}")
    print("replay check: OK" if not problems else f"replay check: {len(problems)} problem(s)")
    return 0 if not problems else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Play an exported run through a temporary replay API and check it.")
    ap.add_argument("folder", type=Path, nargs="?", default=ROOT / "fixtures", help="holds demo_run.jsonl and demo_assets/")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--speed", type=float, default=20, help="replay speed (20 = 20x faster than recorded)")
    ap.add_argument("--hold", type=float, default=0, help="keep the API up this many seconds after the check, for a look")
    ap.add_argument("--cap", type=int, default=900, help="the temporary API stops after this many seconds whatever happens")
    args = ap.parse_args(argv)
    return check(args.folder.resolve(), args.port, args.speed, args.hold, args.cap)


if __name__ == "__main__":
    sys.exit(main())
