"""Per-run event fan-out for WS /ws/runs/{id}."""

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()

# live run ids, which also name their event log files
_RUN_ID = re.compile(r"^run_[0-9a-f]{8}$")


@dataclass
class _Run:
    started: float = field(default_factory=time.monotonic)
    # events so far, sent first to anyone who connects late (live telemetry isn't kept)
    history: list[str] = field(default_factory=list)
    listeners: set[asyncio.Queue] = field(default_factory=set)


_runs: dict[str, _Run] = {}


def open_run(run_id: str) -> None:
    _runs[run_id] = _Run()


def publish(run_id: str, text: str, keep: bool = True) -> None:
    """Send one JSON event to everyone watching this run."""
    run = _runs.get(run_id)
    if run is None:
        return
    if keep:
        run.history.append(text)
    for queue in run.listeners:
        queue.put_nowait(text)


def elapsed(run_id: str) -> float | None:
    """Seconds since the run started, or None if this process doesn't know it."""
    run = _runs.get(run_id)
    return round(time.monotonic() - run.started, 2) if run else None


def live_runs() -> list[tuple[str, float]]:
    """(run_id, seconds since it started) for every run with an open socket."""
    now = time.monotonic()
    return [(run_id, round(now - run.started, 2)) for run_id, run in _runs.items() if run.listeners]


async def _send(websocket: WebSocket, backlog: list[str], queue: asyncio.Queue, scope: anyio.CancelScope) -> None:
    try:
        for text in backlog:
            await websocket.send_text(text)
        while True:
            await websocket.send_text(await queue.get())
    except WebSocketDisconnect:
        scope.cancel()


async def _until_closed(websocket: WebSocket, scope: anyio.CancelScope) -> None:
    # the UI never sends anything; this just notices when it goes away
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass
    scope.cancel()


def state(run_id: str) -> str | None:
    """'running' or 'finished' for a run this server holds in memory (run_done seen), else None."""
    run = _runs.get(run_id)
    if run is None:
        return None
    return "finished" if any('"type":"run_done"' in text.replace(" ", "") for text in run.history[-3:]) else "running"


async def _send_log(websocket: WebSocket, path: Path) -> None:
    # every event the run logged (telemetry too), in time order, then the socket closes
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append((json.loads(line).get("t", 0.0), line))
        except json.JSONDecodeError:
            continue
    events.sort(key=lambda e: e[0])
    await websocket.accept()
    try:
        for _, line in events:
            await websocket.send_text(line)
        await websocket.close()
    except (WebSocketDisconnect, RuntimeError):
        pass


@router.websocket("/ws/runs/{run_id}")
async def run_socket(websocket: WebSocket, run_id: str) -> None:
    run = _runs.get(run_id)
    if run is None:
        # a finished live run from before the API restarted: its event log has everything it sent
        from api import store

        path = store.run_log_path(run_id) if _RUN_ID.match(run_id) else None
        if path is not None and path.is_file():
            await _send_log(websocket, path)
        else:
            await websocket.close(code=4404, reason="unknown run")
        return
    await websocket.accept()
    queue: asyncio.Queue = asyncio.Queue()
    # no await between copying the backlog and subscribing, so no event is lost or sent twice
    backlog = list(run.history)
    run.listeners.add(queue)
    try:
        # one scope for both sides: the client leaving or a failed send stops the other cleanly
        async with anyio.create_task_group() as tg:
            tg.start_soon(_send, websocket, backlog, queue, tg.cancel_scope)
            tg.start_soon(_until_closed, websocket, tg.cancel_scope)
    finally:
        run.listeners.discard(queue)
