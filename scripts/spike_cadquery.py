"""Spike S1: CadQuery builds and exports an STL on the GX10, and what a 16-worker pool costs in memory."""

import math
import multiprocessing as mp
import os
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing.synchronize import Barrier
from pathlib import Path

import cadquery as cq
import psutil
import trimesh

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
SIZE = (100.0, 60.0, 20.0)
HOLE_D = 10.0
EXPECTED_VOLUME = SIZE[0] * SIZE[1] * SIZE[2] - math.pi * (HOLE_D / 2) ** 2 * SIZE[2]
N_WORKERS = 16
MB = 2**20


def build_part() -> cq.Workplane:
    # box centered on the origin, with a hole straight through it along Z
    return cq.Workplane("XY").box(*SIZE).faces(">Z").workplane().hole(HOLE_D)


def build_and_export(path: Path) -> dict:
    t0 = time.perf_counter()
    part = build_part()
    solid = part.val()
    # measure before exporting: export meshes the shape, and the mesh pads the bounding box
    bb = solid.BoundingBox()
    out = {"volume": solid.Volume(), "bbox": (bb.xlen, bb.ylen, bb.zlen), "valid": solid.isValid()}
    cq.exporters.export(part, str(path))
    out["secs"] = time.perf_counter() - t0
    return out


_barrier: Barrier | None = None


def init_worker(barrier: Barrier) -> None:
    global _barrier
    _barrier = barrier


def pool_task(i: int) -> dict:
    out = build_and_export(ARTIFACTS / "pool" / f"spike_{i:02d}.stl")
    # a build is faster than a worker start-up, so wait until all 16 workers hold a task;
    # otherwise the first few workers take every task and the rest never get measured
    _barrier.wait(timeout=60)
    proc = psutil.Process()
    mem = proc.memory_full_info()
    out.update(
        pid=os.getpid(),
        threads=proc.num_threads(),
        # psutil has no peak counter; ru_maxrss is the kernel's peak RSS for this process, in KB on Linux
        peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        # uss = memory only this worker uses; pss also counts its fair share of shared libraries
        uss_mb=mem.uss / MB,
        pss_mb=mem.pss / MB,
    )
    return out


def main() -> int:
    (ARTIFACTS / "pool").mkdir(parents=True, exist_ok=True)
    stl = ARTIFACTS / "spike.stl"
    problems = []

    info = build_and_export(stl)
    x, y, z = info["bbox"]
    print(f"volume: {info['volume']:.3f} mm3 (expected {EXPECTED_VOLUME:.3f})")
    print(f"bbox: {x:.3f} x {y:.3f} x {z:.3f} mm")
    print(f"isValid: {info['valid']}")
    print(f"build + export: {info['secs']:.3f} s -> {stl.relative_to(ROOT)}")
    if abs(info["volume"] - EXPECTED_VOLUME) > 1.0:
        problems.append(f"volume {info['volume']:.3f} is not {EXPECTED_VOLUME:.3f}")
    if any(abs(got - want) > 0.01 for got, want in zip(info["bbox"], SIZE)):
        problems.append(f"bbox {info['bbox']} is not {SIZE}")
    if not info["valid"]:
        problems.append("solid is not valid")

    mesh = trimesh.load(stl)
    print(f"trimesh: watertight={mesh.is_watertight} faces={len(mesh.faces)} mesh volume={mesh.volume:.1f} mm3")
    if not mesh.is_watertight:
        problems.append("STL is not watertight")

    # spawn, not fork: the parent already runs ~20-40 threads after importing and using CadQuery,
    # and forking a threaded process can deadlock
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(N_WORKERS)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(N_WORKERS, mp_context=ctx, initializer=init_worker, initargs=(barrier,)) as pool:
        results = list(pool.map(pool_task, range(N_WORKERS), timeout=120))
    total = time.perf_counter() - t0
    print(f"\npool: {N_WORKERS} builds in {N_WORKERS} workers, total {total:.2f} s "
          f"(includes starting the workers and importing CadQuery in each)")

    # a worker can pick up more than one task, so group by pid and keep the latest numbers
    workers: dict[int, dict] = {}
    for r in results:
        w = workers.setdefault(r["pid"], {"tasks": 0})
        w["tasks"] += 1
        w.update({k: r[k] for k in ("threads", "peak_rss_mb", "uss_mb", "pss_mb")})
    print(f"{'pid':>8} {'tasks':>5} {'threads':>7} {'peak RSS MB':>11} {'USS MB':>7} {'PSS MB':>7}")
    for pid, w in sorted(workers.items()):
        print(f"{pid:>8} {w['tasks']:>5} {w['threads']:>7} {w['peak_rss_mb']:>11.0f} "
              f"{w['uss_mb']:>7.0f} {w['pss_mb']:>7.0f}")
    peaks = [w["peak_rss_mb"] for w in workers.values()]
    print(f"peak RSS per worker: min {min(peaks):.0f}, max {max(peaks):.0f} MB "
          f"(RSS counts shared libraries in every worker)")
    print(f"pool memory cost: {sum(w['pss_mb'] for w in workers.values()):.0f} MB total PSS, "
          f"{sum(w['uss_mb'] for w in workers.values()):.0f} MB total USS across {len(workers)} workers")
    build_secs = [r["secs"] for r in results]
    print(f"build + export per task: min {min(build_secs):.3f}, max {max(build_secs):.3f} s")

    if any(abs(r["volume"] - info["volume"]) > 1e-6 or not r["valid"] for r in results):
        problems.append("a pool build differs from the main build")
    if len(workers) != N_WORKERS:
        problems.append(f"only {len(workers)} of {N_WORKERS} workers ran a build")

    if problems:
        print("\nFAIL: " + "; ".join(problems))
        return 1
    print("\nPASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
