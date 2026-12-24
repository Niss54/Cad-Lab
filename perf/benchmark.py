"""Phase 0 Benchmark Harness: reproducible, honest timing and memory measurements.

Uses warmup passes, `time.perf_counter_ns()`, and `tracemalloc` peak memory tracking.
Never fabricates speedup claims — reports exact measured baseline vs candidate deltas.
"""

from __future__ import annotations

import json
import math
import time
import tracemalloc
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from perf.dag import build_template_dag
from perf.profiler import analyze_file


@dataclass
class BenchmarkResult:
    name: str
    target: str
    repeats: int
    median_ms: float
    p95_ms: float
    p99_ms: float
    min_ms: float
    max_ms: float
    peak_python_bytes: int
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def _summarize(name: str, target: str, samples_ms: list[float], peak_bytes: int, metadata: dict[str, Any]) -> BenchmarkResult:
    s = sorted(samples_ms)
    return BenchmarkResult(
        name=name,
        target=target,
        repeats=len(s),
        median_ms=round(_percentile(s, 50.0), 4),
        p95_ms=round(_percentile(s, 95.0), 4),
        p99_ms=round(_percentile(s, 99.0), 4),
        min_ms=round(s[0], 4),
        max_ms=round(s[-1], 4),
        peak_python_bytes=peak_bytes,
        metadata=metadata,
    )


def run_profile_benchmark(path: str | Path, warmup: int = 1, repeats: int = 5) -> BenchmarkResult:
    """Measure read-only profiling latency and peak Python memory across repeated runs."""
    p = Path(path).resolve()
    for _ in range(max(0, warmup)):
        analyze_file(p)

    samples: list[float] = []
    tracemalloc.start()
    try:
        last_report = None
        for _ in range(max(1, repeats)):
            t0 = time.perf_counter_ns()
            last_report = analyze_file(p)
            samples.append((time.perf_counter_ns() - t0) / 1e6)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    meta = {
        "format": last_report.format if last_report else "unknown",
        "size_bytes": last_report.size_bytes if last_report else 0,
        "source_sha256": last_report.source_sha256 if last_report else "",
    }
    return _summarize("file_profile", str(p), samples, peak, meta)


def run_dag_benchmark(
    template_path: str | Path,
    param_to_change: str | None = None,
    repeats: int = 10,
) -> dict[str, Any]:
    """Compare full DAG evaluation vs single-parameter incremental evaluation."""
    p = Path(template_path).resolve()
    tpl = json.loads(p.read_text(encoding="utf-8"))
    params = tpl.get("params", [])

    # Full rebuild benchmark
    full_samples: list[float] = []
    tracemalloc.start()
    try:
        for _ in range(max(1, repeats)):
            dag = build_template_dag(tpl)
            t0 = time.perf_counter_ns()
            rep_full = dag.evaluate_all()
            full_samples.append((time.perf_counter_ns() - t0) / 1e6)
        _, full_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    baseline = _summarize(
        "dag_full_rebuild",
        str(p),
        full_samples,
        full_peak,
        {"recomputed": len(rep_full.recomputed), "cache_hits": len(rep_full.cache_hits)},
    )

    if not params:
        return {"baseline": baseline.to_dict(), "candidate": None, "comparison": None}

    chosen = param_to_change or params[0]["name"]
    target_param = next((x for x in params if x["name"] == chosen), params[0])
    orig_val = target_param["default"]
    alt_val = target_param["max"] if orig_val != target_param["max"] else target_param["min"]

    # Incremental single-param edit benchmark
    inc_samples: list[float] = []
    dag = build_template_dag(tpl)
    dag.evaluate_all()
    tracemalloc.start()
    try:
        rep_inc = None
        for i in range(max(1, repeats)):
            dag.set_input(f"param:{target_param['name']}", alt_val if i % 2 == 0 else orig_val)
            t0 = time.perf_counter_ns()
            rep_inc = dag.evaluate_all()
            inc_samples.append((time.perf_counter_ns() - t0) / 1e6)
        _, inc_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    candidate = _summarize(
        "dag_incremental_edit",
        str(p),
        inc_samples,
        inc_peak,
        {
            "param": target_param["name"],
            "recomputed": len(rep_inc.recomputed) if rep_inc else 0,
            "cache_hits": len(rep_inc.cache_hits) if rep_inc else 0,
            "backdated": len(rep_inc.backdated) if rep_inc else 0,
        },
    )
    return {
        "baseline": baseline.to_dict(),
        "candidate": candidate.to_dict(),
        "comparison": compare_benchmarks(baseline, candidate),
    }


def compare_benchmarks(baseline: BenchmarkResult, candidate: BenchmarkResult) -> dict[str, Any]:
    """Compute exact delta between baseline and candidate without inflating or rounding away regressions."""
    med_delta = candidate.median_ms - baseline.median_ms
    med_pct = ((baseline.median_ms - candidate.median_ms) / baseline.median_ms * 100.0) if baseline.median_ms > 0 else 0.0
    mem_delta = candidate.peak_python_bytes - baseline.peak_python_bytes
    return {
        "median_delta_ms": round(med_delta, 4),
        "median_improvement_pct": round(med_pct, 2),
        "peak_memory_delta_bytes": mem_delta,
        "improved_latency": candidate.median_ms < baseline.median_ms,
        "note": "Measured on current host with Python perf_counter_ns + tracemalloc; not a cross-vendor claim.",
    }
