"""Proof that Caliper runs on this machine: live GPU, llama-server and CPU readings, and one tiny prompt to Qwen."""

import asyncio
import contextlib
import os
import platform
import socket
import time
from pathlib import Path

import httpx
import psutil
from fastapi import APIRouter, HTTPException, Request

from api import access, telemetry

router = APIRouter()

NOTE = "No cloud AI is used for design or checking."
GPU_QUERY = ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"]
# fixed here on the server: the route takes no text from the page
PING_PROMPT = "In one short sentence, greet the judges of the UCSC AI Hackathon."
PING_MAX_TOKENS = 48
PING_TIMEOUT_S = 20.0
# per visitor: one tiny prompt every 3 s and 60 an hour
PING_RULES = [(1, 3.0), (60, 3600.0)]
# a core counts as busy above this load, the same rule as the status bar
BUSY_PCT = 50.0

_ping_lock = asyncio.Lock()
# tokens/s of the last tiny prompt, used when llama-server's /slots is off
_last_ping_tok_s: float | None = None


def _llm_base() -> str:
    # LLM_URL works with or without a trailing /v1; /props and /slots live at the server's root
    return os.getenv("LLM_URL", "http://127.0.0.1:8001").rstrip("/").removesuffix("/v1")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=2.0)


def _num(text: str) -> float | None:
    # the GB10's memory is unified, so nvidia-smi prints [N/A] for it
    try:
        return float(text)
    except ValueError:
        return None


async def gpu() -> dict | None:
    """Name, utilization and memory from one nvidia-smi call, or None when it's missing, stuck or fails."""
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
        # don't leave nvidia-smi running after a timeout
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
    if proc.returncode != 0:
        return None
    lines = out.decode(errors="replace").strip().splitlines()
    # one line per GPU; the GX10 has one
    parts = [p.strip() for p in lines[0].rsplit(",", 3)] if lines else []
    if len(parts) != 4 or not parts[0]:
        return None
    return {
        "name": parts[0],
        "utilization_pct": _num(parts[1]),
        "memory_used_mb": _num(parts[2]),
        "memory_total_mb": _num(parts[3]),
    }


async def llm() -> dict:
    """What llama-server says about itself; fields it can't give stay None."""
    base = _llm_base()
    out = {
        "url": base, "model": None, "n_ctx": None, "slots_total": None, "slots_busy": None,
        "tokens_per_s": None, "error": None,
    }
    slots = None
    try:
        async with _client() as client:
            r = await client.get(f"{base}/props")
            r.raise_for_status()
            props = r.json()
            out["model"] = props.get("model_alias") or Path(props.get("model_path") or "").name or None
            out["n_ctx"] = (props.get("default_generation_settings") or {}).get("n_ctx")
            out["slots_total"] = props.get("total_slots")
            # /slots can be switched off (501); the rest still stands
            r = await client.get(f"{base}/slots")
            if r.status_code == 200 and isinstance(r.json(), list):
                slots = r.json()
    except (httpx.HTTPError, ValueError, AttributeError) as e:
        if out["model"] is None:
            out["error"] = f"llama-server at {base} didn't answer: {type(e).__name__}"
            return out
    if slots is not None:
        out["slots_busy"] = sum(1 for s in slots if isinstance(s, dict) and s.get("is_processing"))
        out["slots_total"] = out["slots_total"] or len(slots)
        # this llama-server runs without --metrics, so tokens/s is the 2 Hz sampler's reading of /slots
        latest = telemetry.latest()
        out["tokens_per_s"] = latest["tok_per_s"] if latest else None
    else:
        out["tokens_per_s"] = _last_ping_tok_s
    return out


def cpu() -> dict:
    latest = telemetry.latest()
    # the sampler's per-core readings; before its first sample, a short one of our own (psutil's first reading is 0)
    cores = (latest or {}).get("cpu_cores") or psutil.cpu_percent(interval=0.1, percpu=True)
    return {
        "cores": os.cpu_count() or len(cores),
        "cores_busy": sum(1 for c in cores if c > BUSY_PCT),
        "busy_pct": round(sum(cores) / len(cores), 1) if cores else None,
    }


def memory() -> dict:
    # the GX10's memory is shared by the CPU and the GPU
    mem = psutil.virtual_memory()
    return {"used_gb": round((mem.total - mem.available) / 2**30, 2), "total_gb": round(mem.total / 2**30, 2)}


def checker_pool_size() -> int:
    # read the way api/review.py and checks/pool.py size the pool
    try:
        return int(os.getenv("N_WORKERS", "16"))
    except ValueError:
        return 16


@router.get("/proof")
async def proof() -> dict:
    card, model = await asyncio.gather(gpu(), llm())
    return {
        "hostname": socket.gethostname(),
        "machine": platform.machine(),
        "gpu": card,
        "memory": memory(),
        "llm": model,
        "cpu": cpu(),
        "checker_pool_size": checker_pool_size(),
        # how long this API process has been up
        "uptime_s": round(time.time() - psutil.Process().create_time()),
        "note": NOTE,
    }


async def _gpu_util() -> float | None:
    card = await gpu()
    return card["utilization_pct"] if card else None


async def _watch_gpu(peak: list[float]) -> None:
    # keeps the highest reading until it's cancelled
    while True:
        util = await _gpu_util()
        if util is not None:
            peak.append(util)
        await asyncio.sleep(0.15)


@router.post("/proof/ping")
async def ping(request: Request) -> dict:
    """One fixed sentence to Qwen: its reply, tokens/s and the GPU's utilization before and at its peak."""
    global _last_ping_tok_s
    wait = access.limiter.take(f"proof_ping:{access.client_ip(request.scope)}", PING_RULES)
    if wait is not None or _ping_lock.locked():
        raise HTTPException(429, "A tiny prompt just ran. Try again in a few seconds.")
    out = {
        "prompt": PING_PROMPT, "reply": None, "tokens": None, "seconds": None, "tokens_per_s": None,
        "gpu_before": None, "gpu_peak": None, "error": None,
    }
    async with _ping_lock:
        out["gpu_before"] = await _gpu_util()
        seen: list[float] = []
        watcher = asyncio.create_task(_watch_gpu(seen))
        try:
            # loaded here so a broken llm/ import can't stop the API from starting; thinking is off in chat_text
            from llm.client import chat_text

            messages = [{"role": "user", "content": PING_PROMPT}]
            text, info = await asyncio.wait_for(chat_text(messages, max_tokens=PING_MAX_TOKENS), PING_TIMEOUT_S)
            out["reply"] = text.strip()
            out["tokens"] = info["tokens_out"]
            out["seconds"] = info["seconds"]
            out["tokens_per_s"] = _last_ping_tok_s = info["tok_per_s"]
            # nvidia-smi averages over its last sample period, so the spike can show just after the reply
            await asyncio.sleep(0.3)
        except TimeoutError:
            out["error"] = f"Qwen didn't answer within {PING_TIMEOUT_S:.0f} s."
        except Exception as e:
            # anything else (llama-server down, a bad reply) is shown in the panel, not raised
            out["error"] = f"Couldn't reach Qwen: {type(e).__name__}: {str(e)[:200]}"
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        if seen:
            out["gpu_peak"] = max(seen)
    return out
