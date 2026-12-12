"""Live runs: search.loop.run_design in its own thread and event loop, its events onto the run's socket."""

import asyncio
import json
import logging
import threading
import time

from pydantic import BaseModel, ValidationError

from api import store, telemetry, ws
from api.events import RunDoneEvent, parse_event
from api.recorder import Recorder
from twins.models import ConstraintSheet, DeviceTwin

log = logging.getLogger(__name__)

# samples per sweep (CALIPER_08); designers, iterations and budget come with each run (see api/main.py)
K = 64

_lock = threading.Lock()
# the GX10 does one big job at a time, a live run or a review: ("run" | "review", its id)
_current: tuple[str, str] | None = None
# why a live run ended early, for GET /runs/{id}
errors: dict[str, str] = {}
# what a run stopped with POST /runs/{id}/cancel says there
STOPPED = "stopped by user"
# and what a run says that a newer request took the place of
REPLACED = "replaced by a new request"
# how long a replaced run gets to let go of the slot before the new one starts anyway
REPLACE_WAIT_S = 5.0
# the live run's bridge, so cancel() can reach its thread
_bridges: dict[str, "_Bridge"] = {}


def current() -> str | None:
    """The live run in progress, if any."""
    return _current[1] if _current and _current[0] == "run" else None


def current_review() -> str | None:
    return _current[1] if _current and _current[0] == "review" else None


def claim(job_id: str, kind: str = "run") -> tuple[str, str] | None:
    """Take the one slot for a live run or a review; returns (kind, id) of the job already holding it, if any."""
    global _current
    with _lock:
        if _current is not None:
            return _current
        _current = (kind, job_id)
        return None


def release(job_id: str) -> None:
    global _current
    with _lock:
        if _current and _current[1] == job_id:
            _current = None


def replaceable(run_id: str) -> bool:
    """A new request takes the place of a live run, but never of a run a script started (source "eval")."""
    bridge = _bridges.get(run_id)
    return bridge is None or bridge.source != "eval"


def _load_run_design():
    # imported when a run starts, so a broken pipeline import fails that run, not the API (tests swap this)
    from search.loop import run_design

    return run_design


class _Bridge:
    """Carries events from the run's thread to the API's event loop."""

    def __init__(self, run_id: str, api_loop: asyncio.AbstractEventLoop, source: str = "live") -> None:
        self.run_id = run_id
        self.api_loop = api_loop
        self.source = source
        # why it was stopped, once it was
        self.reason = STOPPED
        # set when a replaced run didn't let go in time: whatever it still sends is dropped
        self.abandoned = False
        self.recorder = Recorder(run_id)
        self.t0 = time.monotonic()
        self.done = False
        # the run's own event loop and task, set on its thread; cancel() stops the run through them
        self.loop: asyncio.AbstractEventLoop | None = None
        self.task: asyncio.Task | None = None
        self.stopped = False
        # designs that passed so far, for the run_done of a run that was stopped
        self.winners: list[str] = []

    def emit(self, raw) -> None:
        # on the run's thread: check the event against api/events.py, then hand it over
        if self.abandoned:
            return
        try:
            data = raw.model_dump(mode="json") if isinstance(raw, BaseModel) else raw
            event = parse_event(json.dumps(data))
        except (ValidationError, TypeError, ValueError) as e:
            log.warning("live %s: dropped an event that doesn't match api/events.py: %s", self.run_id, e)
            return
        if event.type == "run_done":
            self.done = True
        elif event.type == "candidate_passed":
            self.winners.append(event.design_id)
        self.api_loop.call_soon_threadsafe(self._deliver, event)

    def _deliver(self, event) -> None:
        # on the API's event loop: only quick work here
        text = event.model_dump_json()
        ws.publish(self.run_id, text)
        store.append_run_log(self.run_id, text)
        if event.type == "sweep_progress":
            telemetry.checks.note(self.run_id, event.designer_id, event.evaluated)
        try:
            self.recorder.see(event)
        except Exception:
            log.exception("live %s: recording %s failed", self.run_id, event.type)


def _thread(
    bridge: _Bridge, request: str, twin: DeviceTwin | None, n: int, max_iters: int, time_budget_s: float,
    extra: dict,
) -> None:
    run_id = bridge.run_id
    try:
        run_design = _load_run_design()

        async def main():
            bridge.loop, bridge.task = asyncio.get_running_loop(), asyncio.current_task()
            if bridge.stopped:
                # cancelled before the run got going
                raise asyncio.CancelledError
            return await run_design(
                request, twin, n=n, max_iters=max_iters, k=K, time_budget_s=time_budget_s, use_render=True,
                emit=bridge.emit, run_id=run_id, artifact_dir=store.artifact_dir(), **extra,
            )

        result = asyncio.run(main())
        log.info("live %s: %d winners in %.0f s", run_id, len(result.winners), result.seconds)
    except asyncio.CancelledError:
        # POST /runs/{id}/cancel or a newer request: the lineages were cancelled with the run's task
        log.info("live %s: %s", run_id, bridge.reason)
        errors[run_id] = bridge.reason
    except Exception as e:
        log.exception("live run %s failed", run_id)
        errors[run_id] = f"{type(e).__name__}: {e}"[:500]
    finally:
        try:
            if not bridge.done and not bridge.abandoned:
                # the UI waits for run_done, so send one even when the run died early
                winners = list(bridge.winners) if bridge.stopped else []
                bridge.emit(RunDoneEvent(run_id=run_id, t=round(time.monotonic() - bridge.t0, 3), winners=winners))
            bridge.api_loop.call_soon_threadsafe(telemetry.stop_logging, run_id)
        except RuntimeError:
            # the API is shutting down and its event loop is gone
            pass
        _bridges.pop(run_id, None)
        release(run_id)


def cancel(run_id: str, reason: str = STOPPED) -> bool:
    """Stop the live run: cancels its task, so its lineages stop and run_done follows. False if it isn't running."""
    bridge = _bridges.get(run_id)
    if bridge is None or bridge.done:
        return False
    bridge.stopped, bridge.reason = True, reason
    store.set_stopped(run_id, reason)
    if bridge.loop is not None and bridge.task is not None:
        try:
            bridge.loop.call_soon_threadsafe(bridge.task.cancel)
        except RuntimeError:
            # its event loop closed a moment ago: the run is over anyway
            pass
    return True


async def replace(run_id: str) -> None:
    """Stop the live run for a newer request and free the slot, within REPLACE_WAIT_S whatever the old run does."""
    cancel(run_id, REPLACED)
    deadline = time.monotonic() + REPLACE_WAIT_S
    while current() == run_id and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    if current() != run_id:
        return
    # it didn't let go (stuck in a worker): end it for the UI here and drop whatever it still sends
    log.warning("live %s: still busy %.1f s after being replaced; abandoned", run_id, REPLACE_WAIT_S)
    bridge = _bridges.get(run_id)
    if bridge is not None:
        if not bridge.done:
            bridge.emit(RunDoneEvent(run_id=run_id, t=round(time.monotonic() - bridge.t0, 3), winners=list(bridge.winners)))
        bridge.abandoned = True
    telemetry.stop_logging(run_id)
    errors[run_id] = REPLACED
    release(run_id)


def launch(
    run_id: str,
    request: str,
    twin: DeviceTwin | None,
    n: int,
    max_iters: int,
    time_budget_s: float,
    *,
    sheet: ConstraintSheet | None = None,
    hints: list[str] | None = None,
    tell_request: bool = False,
    source: str = "live",
) -> None:
    """Start the run; the caller has claimed the slot and opened the run's socket.

    sheet, hints and tell_request come with a request the general spec read (a typed-in device, or none); left
    out, the run writes its own sheet from the twin, as it always did.
    """
    # the loop does CPU work and blocking waits of its own, so it gets a thread and an event loop to itself
    bridge = _Bridge(run_id, asyncio.get_running_loop(), source)
    _bridges[run_id] = bridge
    # only what the caller set is passed on, so a run with a picked device calls the loop exactly as before
    extra = {k: v for k, v in (("sheet", sheet), ("hints", hints), ("tell_request", tell_request or None)) if v is not None}
    threading.Thread(
        target=_thread, args=(bridge, request, twin, n, max_iters, time_budget_s, extra), name=f"live-{run_id}",
        daemon=True,
    ).start()
