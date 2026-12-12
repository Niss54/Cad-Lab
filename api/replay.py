"""Plays a recorded run over a new run's socket with the recorded timings."""

import asyncio
import logging
import os
import re
import time
from pathlib import Path

from pydantic import ValidationError

from api import ws
from api.events import (
    CandidatePassedEvent,
    IterationDoneEvent,
    RunDoneEvent,
    parse_event,
)
from api.recorder import Recorder

log = logging.getLogger(__name__)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def fixture_path() -> Path:
    # REPLAY_FIXTURE plays another events file (scripts/replay_check.py checks an export before it is committed);
    # else a real run exported with scripts/export_run.py, else the made-up 16-designer sample
    if os.getenv("REPLAY_FIXTURE"):
        return Path(os.environ["REPLAY_FIXTURE"])
    demo = FIXTURES / "demo_run.jsonl"
    return demo if demo.exists() else FIXTURES / "sample_events.jsonl"


def speed() -> float:
    # REPLAY_SPEED=40 plays 40x faster (tests use it); anything odd means real time
    try:
        value = float(os.getenv("REPLAY_SPEED", "1"))
    except ValueError:
        return 1.0
    return value if value > 0 else 1.0


def _report_ids(report, prefix: str):
    ids = {k: prefix + v for k, v in (("design_id", report.design_id), ("sample_id", report.sample_id)) if v}
    return report.model_copy(update=ids)


def renamed(event, run_id: str):
    """The event with design and sample ids prefixed by run_id, so replays never collide."""
    prefix = f"{run_id}-"
    if isinstance(event, CandidatePassedEvent):
        design_id = prefix + event.design_id
        report = _report_ids(event.report, prefix).model_copy(update={"design_id": design_id})
        return event.model_copy(update={"design_id": design_id, "stl_url": f"/designs/{design_id}/stl", "report": report})
    if isinstance(event, IterationDoneEvent):
        urls = [re.sub(r"^/designs/", f"/designs/{prefix}", url) for url in event.png_urls]
        return event.model_copy(update={"report": _report_ids(event.report, prefix), "png_urls": urls})
    if isinstance(event, RunDoneEvent):
        return event.model_copy(update={"winners": [prefix + w for w in event.winners]})
    return event


async def play(run_id: str, path: Path | None = None, speed: float = 1.0) -> None:
    path = path or fixture_path()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        log.error("replay for %s can't read %s: %s", run_id, path, e)
        return
    recorder = Recorder(run_id)
    start = time.monotonic()
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = renamed(parse_event(line).model_copy(update={"run_id": run_id}), run_id)
        except ValidationError as e:
            log.warning("%s line %d skipped: %s", path.name, n, e)
            continue
        wait = start + event.t / speed - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        ws.publish(run_id, event.model_dump_json(), keep=event.type != "telemetry")
        recorder.see(event)
    log.info("replay for %s done (%s)", run_id, path.name)
