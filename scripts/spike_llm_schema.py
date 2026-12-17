"""Spike S2: ask Qwen (llama-server :8001) for DesignTemplates; count valid replies and measure throughput."""
# usage, on the GX10 with llama-server already up (bash scripts/start_qwen.sh):
#   python scripts/spike_llm_schema.py [--n 10] [--levels 1,4,8,16]

import argparse
import asyncio
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from grammar.fixup import tidy_template  # noqa: E402
from grammar.schema import DesignTemplate  # noqa: E402
from llm.client import LLMError, base_url, chat_json  # noqa: E402
from twins.models import load_twin  # noqa: E402

REQUEST = "a cradle stand for a 150x150x51 mm box"
EXAMPLE = ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"

# kept byte-identical across requests so llama-server can reuse the prompt cache
SYSTEM = """You design 3D-printable stands, mounts, brackets and enclosures as a DesignTemplate: JSON that code
compiles to a CAD solid. Units are mm and degrees. Frame: +Z up, X = width, Y = front to back.
- params: 1 to 8 tunable numbers {name, min, max, default, unit}, with min <= default <= max.
- Any value is a number or an expression using $param, @dev.x / @dev.y / @dev.z (the device's size in mm) and
  @clear (the fit clearance in mm).
- device_pose: where the device sits; it is turned by rotate_deg about world X, then Y, then Z, then moved to `at`.
- ops are built in order and each has its own unique id. box (centered: true means `at` is the box center),
  cylinder, polygon_extrude, hole, union / cut / intersect (a, b), fillet / chamfer / shell (target, selector),
  translate, rotate (about a world axis through the origin), mirror. target, a and b must name an EARLIER op.
- output is the id of the op that is the finished part.
Here is a finished template for a different device (a monitor); write a new one, don't copy it:
""" + EXAMPLE.read_text(encoding="utf-8")


def _messages() -> list[dict]:
    twin = load_twin("gx10")
    x, y, z = twin.bbox_mm()
    user = (
        f"Device: {twin.name}, {x:g} x {y:g} x {z:g} mm (@dev.x x @dev.y x @dev.z), shown lying on its -Z face.\n"
        f"Design: {REQUEST}."
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


async def _one(messages: list[dict]) -> dict:
    try:
        _, info = await chat_json(messages, DesignTemplate, fixup=tidy_template)
        return {"ok": True, "error": "", **info}
    except LLMError as e:
        return {"ok": False, "error": str(e), **e.info}


async def _batch(messages: list[dict], n: int, concurrency: int) -> tuple[list[dict], float]:
    gate = asyncio.Semaphore(concurrency)

    async def gated() -> dict:
        async with gate:
            return await _one(messages)

    t0 = time.perf_counter()
    results = await asyncio.gather(*(gated() for _ in range(n)))
    return results, time.perf_counter() - t0


def _counts(results: list[dict]) -> tuple[int, int, int]:
    raw = sum(r["valid_raw"] for r in results)
    # valid after fixup means the first reply passed once tidied, with no retry
    fixed = sum(r["ok"] and r["retries"] == 0 for r in results)
    final = sum(r["ok"] for r in results)
    return raw, fixed, final


def _fix_kind(fix: str) -> str:
    for word, kind in (("twice", "duplicate id"), ("output", "output"), ("clamped", "default clamped"), ("swapped", "min/max swapped")):
        if word in fix:
            return kind
    return "other"


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10, help="templates for the validity count")
    ap.add_argument("--levels", default="1,4,8,16", help="concurrency levels; each runs that many requests at once")
    args = ap.parse_args()
    levels = [int(c) for c in args.levels.split(",")]

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            (await client.get(f"{base_url()}/v1/models")).raise_for_status()
    except httpx.HTTPError as e:
        print(f"llama-server isn't answering at {base_url()}: {type(e).__name__}: {e}")
        return 1

    messages = _messages()
    print(f"server {base_url()}  request: {REQUEST!r}")

    n_conc = min(args.n, max(levels))
    results, wall = await _batch(messages, args.n, n_conc)
    raw, fixed, final = _counts(results)
    print(f"\n{args.n} DesignTemplates ({n_conc} at a time, {wall:.0f} s):")
    print(f"  valid_raw          {raw}/{args.n}")
    print(f"  valid_after_fixup  {fixed}/{args.n}")
    print(f"  valid_after_retry  {final}/{args.n}")
    kinds = Counter(_fix_kind(f) for r in results for f in r["fixed"])
    print(f"  tidy-ups applied: {dict(kinds) or 'none'}")
    for r in results:
        if not r["ok"]:
            print(f"  failed: {r['error'][:200]}")

    print("\nconcurrency  requests  wall_s  agg_tok/s  per_req_tok/s  raw  fixup  retry")
    everything = list(results)
    for c in levels:
        rows, wall = await _batch(messages, c, c)
        everything += rows
        tokens = sum(r["tokens_out"] for r in rows)
        per_req = statistics.mean(r["tok_per_s"] for r in rows)
        raw, fixed, final = _counts(rows)
        print(f"{c:>11}  {c:>8}  {wall:>6.1f}  {tokens / wall:>9.1f}  {per_req:>13.1f}  {raw:>3}  {fixed:>5}  {final:>5}")

    raw, fixed, final = _counts(everything)
    n = len(everything)
    print(f"\nall {n} replies: valid_raw {raw}/{n}, valid_after_fixup {fixed}/{n}, valid_after_retry {final}/{n}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
