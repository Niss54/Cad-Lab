"""2 Hz chip sampler: per-core CPU, memory, GPU, Qwen tokens/s and checks/s, pushed to live runs' sockets."""

import asyncio
import contextlib
import logging
import os
import time
from collections import deque

import httpx
import psutil

from api import store, ws
from api.events import TelemetryEvent

log = logging.getLogger(__name__)

PERIOD_S = 0.5
GPU_QUERY = ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"]
# checks/s is averaged over this window
RATE_WINDOW_S = 2.0

_latest: dict | None = None
# replay runs; their sockets get the recorded telemetry instead of ours
_replays: set[str] = set()
# live runs still going; their telemetry also goes into their run log, so an export replays it
_logged: set[str] = set()


def mark_replay(run_id: str) -> None:
    _replays.add(run_id)


def start_logging(run_id: str) -> None:
    _logged.add(run_id)


def stop_logging(run_id: str) -> None:
    _logged.discard(run_id)


class CheckRate:
    """Samples checked per second, from the live runs' sweep_progress events."""

    def __init__(self) -> None:
        self.last: dict[tuple[str, int], int] = {}
        self.done: deque[tuple[float, int]] = deque()

    def note(self, run_id: str, designer_id: int, evaluated: int, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        key = (run_id, designer_id)
        prev = self.last.get(key, 0)
        # evaluated counts up within one sweep and starts over with the next template
        self.done.append((now, evaluated - prev if evaluated >= prev else evaluated))
        self.last[key] = evaluated

    def rate(self, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        while self.done and self.done[0][0] < now - RATE_WINDOW_S:
            self.done.popleft()
        return sum(n for _, n in self.done) / RATE_WINDOW_S


class TokenRate:
    """Tokens per second from llama-server's /slots: how much each slot's n_decoded grew since the last look."""

    def __init__(self) -> None:
        self.seen: dict[int, tuple[int | None, int]] = {}
        self.at: float | None = None

    def update(self, slots: list[dict], now: float) -> float:
        grown, seen = 0, {}
        for slot in slots:
            nxt = slot.get("next_token") or [{}]
            n = int((nxt[0] if isinstance(nxt, list) else nxt).get("n_decoded") or 0)
            task = slot.get("id_task")
            prev_task, prev_n = self.seen.get(slot.get("id"), (None, 0))
            # a slot that just took a new task counts from this reading on: its first n_decoded can still be the
            # old task's (that read as 5,000-9,000 tok/s spikes); it misses at most one sample of the new task
            grown += n - prev_n if task == prev_task and n >= prev_n else 0
            seen[slot.get("id")] = (task, n)
        rate = grown / (now - self.at) if self.at is not None and now > self.at else 0.0
        self.seen, self.at = seen, now
        return rate


checks = CheckRate()
tokens = TokenRate()
_slots_failing = False


def _slots_url() -> str:
    base = os.getenv("LLM_URL", "http://127.0.0.1:8001").rstrip("/")
    return base.removesuffix("/v1") + "/slots"


async def tok_per_s(client: httpx.AsyncClient) -> float:
    global _slots_failing
    try:
        r = await client.get(_slots_url(), timeout=1.0)
        r.raise_for_status()
        rate = tokens.update(r.json(), time.monotonic())
    except (httpx.HTTPError, ValueError) as e:
        if not _slots_failing:
            log.warning("llama-server /slots unreachable, tok/s reads 0: %s", e)
        _slots_failing = True
        return 0.0
    _slots_failing = False
    return rate


async def gpu_util() -> float | None:
    """GPU utilization in %, or None if nvidia-smi is missing, stuck or prints no number."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *GPU_QUERY, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError:
        return None
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=2)
    except TimeoutError:
        return None
    finally:
        # don't leave nvidia-smi running after a timeout or on shutdown
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
    if proc.returncode != 0:
        return None
    try:
        # one line per GPU; the GX10 has one
        return float(out.decode().split()[0])
    except (ValueError, IndexError):
        return None


async def sample(client: httpx.AsyncClient | None = None) -> dict:
    global _latest
    # GB10 reports GPU memory as N/A (it's unified), so memory comes from psutil
    mem = psutil.virtual_memory()
    if client is None:
        async with httpx.AsyncClient() as own:
            tok = await tok_per_s(own)
    else:
        tok = await tok_per_s(client)
    _latest = {
        "gpu_util": await gpu_util(),
        "tok_per_s": round(tok, 1),
        "cpu_cores": psutil.cpu_percent(percpu=True),
        "checks_per_s": round(checks.rate(), 1),
        "mem_used_gb": round((mem.total - mem.available) / 2**30, 2),
    }
    return _latest


def latest() -> dict | None:
    return _latest


def event_json(run_id: str, t: float, s: dict) -> str:
    return TelemetryEvent(run_id=run_id, t=t, **s).model_dump_json()


async def run() -> None:
    # psutil's first per-core reading is always 0, so take a throwaway one
    psutil.cpu_percent(percpu=True)
    async with httpx.AsyncClient() as client:
        while True:
            started = time.monotonic()
            try:
                s = await sample(client)
                for run_id, t in ws.live_runs():
                    if run_id not in _replays:
                        ws.publish(run_id, event_json(run_id, t, s), keep=False)
                for run_id in list(_logged):
                    t = ws.elapsed(run_id)
                    if t is not None:
                        store.append_run_log(run_id, event_json(run_id, t, s))
            except Exception:
                log.exception("telemetry sample failed")
            await asyncio.sleep(max(0.0, PERIOD_S - (time.monotonic() - started)))
