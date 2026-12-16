"""The morning health check on the GX10: one PASS/FAIL line per part, exit code 0 only if all pass."""
# usage: bash scripts/smoke.sh          (runs this from the demo checkout, ~/caliper-api)
#        python scripts/smoke.py --api http://127.0.0.1:8080 --llm http://127.0.0.1:8001
# read-only: it starts nothing that stays up; the replay check's temporary API on :8091 stops itself, and the
# print bundle and the review write only into a temporary folder

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ACCURACIES = ("measured", "estimated", "placeholder")
REPLAY_PORT = 8091
_ASSET = re.compile(r"assets/[A-Za-z0-9_.-]+\.(?:js|css)")


class Fail(Exception):
    pass


def get(url: str, timeout: float = 10) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read()


def get_json(url: str, timeout: float = 10):
    status, body = get(url, timeout)
    if status != 200:
        raise Fail(f"{url} answered HTTP {status}")
    return json.loads(body)


def llm_line(health: dict) -> str:
    if health.get("status") != "ok":
        raise Fail(f"llama-server /health says {health}")
    return "llama-server /health ok"


def status_line(status: dict) -> str:
    missing = [k for k in ("live_run", "replay") if k not in status]
    if missing:
        raise Fail(f"/status has no {missing}")
    live = status["live_run"] or "none"
    return f"/status: live run {live}, replay {status['replay']}, review {status.get('review') or 'none'}"


def twins_line(twins: list[dict]) -> str:
    if not twins:
        raise Fail("/twins is empty")
    bad = [t.get("id") for t in twins if t.get("accuracy") not in ACCURACIES]
    if bad:
        raise Fail(f"/twins has no accuracy for {bad}")
    return "/twins: " + ", ".join(f"{t['id']} {t['accuracy']}" for t in twins)


def results_line(results: dict) -> str:
    if results.get("empty") or not results.get("commit"):
        raise Fail(f"/results has no commit (empty={results.get('empty')})")
    if not results.get("figures"):
        raise Fail(f"/results at {results['commit']} has no figures")
    return f"/results: commit {results['commit']}, {len(results['figures'])} figures"


def tasks_line(tasks: list[dict]) -> str:
    if not tasks or not all("name" in t and "device_id" in t for t in tasks):
        raise Fail(f"/tasks gave {len(tasks or [])} tasks, or ones without a name and device")
    return f"/tasks: {len(tasks)} fit tasks"


def bundle_names(html: str) -> list[str]:
    """The hashed scripts and styles an index.html loads, e.g. ['assets/index-DiLvZ4kE.js']."""
    return sorted(set(_ASSET.findall(html)))


def ui_line(served: str, built: str) -> str:
    want, got = bundle_names(built), bundle_names(served)
    if not want:
        raise Fail("ui/dist/index.html loads no hashed bundle; build the UI first")
    if got != want:
        raise Fail(f"GET / loads {got or 'no bundle'}, ui/dist has {want}: restart the api session to serve the build")
    return "GET /: " + ", ".join(n.removeprefix("assets/") for n in want)


def git_line(head: str, remote: str) -> str:
    if not head or not remote:
        raise Fail(f"couldn't read the commits (here {head or '?'}, origin/main {remote or '?'})")
    if head != remote:
        raise Fail(f"this checkout is at {head[:7]}, origin/main is at {remote[:7]}: git pull (and restart if code changed)")
    return f"commit {head[:7]} == origin/main"


def fixture_winner(fixture: Path, print_dir: Path | None = None) -> tuple[str, str, str]:
    """(winner design id, device id, part type) of the recorded run: the winner a committed print bundle under
    print_dir was made for, else the first one to pass."""
    events = [json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines() if line.strip()]
    done = next((e for e in events if e["type"] == "run_done"), None)
    spec = next((e for e in events if e["type"] == "spec_ready"), None)
    if not done or not done.get("winners") or not spec:
        raise Fail(f"{fixture} has no run_done with a winner, or no spec_ready")
    printed = []
    for report in sorted(print_dir.glob("*/print_report.json")) if print_dir and print_dir.is_dir() else []:
        printed.append(json.loads(report.read_text(encoding="utf-8")).get("design_id"))
    winner = next((w for w in printed if w in done["winners"]), done["winners"][0])
    return winner, spec["sheet"]["device_id"], spec["sheet"]["part_type"]


def task_for(device_id: str, part_type: str, task_dir: Path) -> str | None:
    """The fit task for this device and part type, whose sheet sets the bed and overhang limits."""
    for path in sorted(task_dir.glob("*.json")):
        task = json.loads(path.read_text(encoding="utf-8"))
        if task["device_id"] == device_id and task["sheet"]["part_type"] == part_type:
            return path.stem
    return None


def print_line(report: dict, print_md: str) -> str:
    from twins.accuracy import CHECK_BEFORE_PRINTING

    if not report.get("print_ready"):
        raise Fail(f"print_ready is false: {'; '.join(report.get('reasons') or [])}")
    accuracy = report.get("twin_accuracy")
    if accuracy not in ACCURACIES:
        raise Fail(f"print_report.json has no twin accuracy ({accuracy!r})")
    if accuracy == "estimated" and not print_md.startswith(CHECK_BEFORE_PRINTING):
        raise Fail("the twin is estimated but PRINT.md doesn't start with the CHECK BEFORE PRINTING note")
    if accuracy == "placeholder" and not print_md.startswith("DO NOT PRINT"):
        raise Fail("the twin is a placeholder but PRINT.md doesn't say DO NOT PRINT")
    note = {"estimated": ", note: CHECK BEFORE PRINTING", "placeholder": ", note: DO NOT PRINT"}.get(accuracy, "")
    return f"print_ready true, {report['grams']:g} g, twin {accuracy}{note}"


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, check=False)


def check_replay() -> str:
    done = _run([sys.executable, "scripts/replay_check.py", "fixtures", "--port", str(REPLAY_PORT), "--speed", "40",
                 "--cap", "150"], timeout=170)
    last = (done.stdout.strip().splitlines() or ["(no output)"])[-1]
    if done.returncode != 0:
        fails = [line for line in done.stdout.splitlines() if line.startswith("FAIL")]
        raise Fail("; ".join(fails[:3]) or last)
    designers = next((line.strip() for line in done.stdout.splitlines() if "tiles (designers)" in line), "")
    return f"REPLAY=true API on :{REPLAY_PORT} played fixtures/demo_run.jsonl to run_done ({designers})"


async def _no_llm(messages, model_cls, **kw):
    # geometry only: "no answer" from the LLM, so review mode proves only the seat, bridge, pose and sweep fixes
    from llm.client import LLMError

    raise LLMError("smoke: geometry only, no LLM", {"retries": 0, "ok": False})


def check_review() -> str:
    import asyncio

    from checks.pool import make_pool
    from grammar.schema import DesignTemplate
    from search.review import review_design
    from twins.models import ConstraintSheet, load_twin

    template = DesignTemplate.model_validate_json(
        (ROOT / "grammar" / "examples" / "review" / "failed_collision.json").read_text(encoding="utf-8"))
    task = json.loads((ROOT / "eval" / "fit_tasks" / "04_gx10_vertical.json").read_text(encoding="utf-8"))
    pool = make_pool(4)
    try:
        with tempfile.TemporaryDirectory(prefix="smoke_review_") as tmp:
            result = asyncio.run(review_design(
                template, load_twin("gx10"), ConstraintSheet.model_validate(task["sheet"]), k=64, pool=pool,
                chat=_no_llm, rounds=1, use_render=False, artifact_dir=tmp,
            ))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if result.final is None or result.final.first_failure != "passed":
        raise Fail(f"failed_collision.json didn't reach a pass: {result.chain}")
    return f"failed_collision.json: {result.chain}"


def check_print() -> str:
    winner, device_id, part_type = fixture_winner(ROOT / "fixtures" / "demo_run.jsonl", ROOT / "docs" / "print")
    stl = ROOT / "fixtures" / "demo_assets" / f"{winner}.stl"
    if not stl.is_file():
        raise Fail(f"the fixture's winner has no STL at {stl.relative_to(ROOT)}")
    task = task_for(device_id, part_type, ROOT / "eval" / "fit_tasks")
    with tempfile.TemporaryDirectory(prefix="smoke_print_") as tmp:
        cmd = [sys.executable, "scripts/print_bundle.py", str(stl), "--twin", device_id, "--out", tmp, "--no-slice"]
        done = _run(cmd + (["--task", task] if task else []), timeout=120)
        if done.returncode != 0:
            raise Fail(f"print_bundle.py exited {done.returncode}: {(done.stderr or done.stdout).strip()[-300:]}")
        report = json.loads((Path(tmp) / "print_report.json").read_text(encoding="utf-8"))
        md = (Path(tmp) / "PRINT.md").read_text(encoding="utf-8")
    return f"{winner}: " + print_line(report, md)


def remote_main() -> str:
    url = _run(["git", "remote", "get-url", "origin"], timeout=10).stdout.strip()
    out = _run(["git", "ls-remote", url, "refs/heads/main"], timeout=30).stdout.split()
    return out[0] if out else ""


def checks(api: str, llm: str) -> list[tuple[str, Callable[[], str]]]:
    built = ROOT / "ui" / "dist" / "index.html"
    return [
        ("llama-server", lambda: llm_line(get_json(f"{llm}/health"))),
        ("api status", lambda: status_line(get_json(f"{api}/status"))),
        ("api twins", lambda: twins_line(get_json(f"{api}/twins"))),
        ("api results", lambda: results_line(get_json(f"{api}/results"))),
        ("api tasks", lambda: tasks_line(get_json(f"{api}/tasks"))),
        ("replay", check_replay),
        ("review mode", check_review),
        ("print bundle", check_print),
        ("ui", lambda: ui_line(get(f"{api}/")[1].decode("utf-8", "replace"),
                               built.read_text(encoding="utf-8") if built.is_file() else "")),
        ("git", lambda: git_line(_run(["git", "rev-parse", "HEAD"], timeout=10).stdout.strip(), remote_main())),
    ]


def run_all(steps: list[tuple[str, Callable[[], str]]], out=print) -> int:
    """Run each check, print one PASS/FAIL line for it, and return 0 only if every one passed."""
    t0 = time.monotonic()
    failed = 0
    for name, step in steps:
        start = time.monotonic()
        try:
            detail = step()
        except Exception as e:
            failed += 1
            why = str(e) if isinstance(e, Fail) else f"{type(e).__name__}: {e}"
            out(f"FAIL  {name}: {why}")
            continue
        out(f"PASS  {name}: {detail} ({time.monotonic() - start:.1f} s)")
    passed = len(steps) - failed
    out(f"smoke: {passed}/{len(steps)} passed in {time.monotonic() - t0:.0f} s")
    return 0 if not failed else 1


def _api_default() -> str:
    port = os.getenv("API_PORT")
    env = ROOT / ".env"
    if not port and env.is_file():
        port = next((line.split("=", 1)[1].strip() for line in env.read_text(encoding="utf-8").splitlines()
                     if line.startswith("API_PORT=")), None)
    return f"http://127.0.0.1:{port or 8080}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One-command health check: PASS/FAIL per part, exit 0 only if all pass.")
    ap.add_argument("--api", default=_api_default(), help="the live API (default: API_PORT from .env, else :8080)")
    ap.add_argument("--llm", default="http://127.0.0.1:8001", help="llama-server")
    args = ap.parse_args(argv)
    return run_all(checks(args.api.rstrip("/"), args.llm.rstrip("/")))


if __name__ == "__main__":
    sys.exit(main())
