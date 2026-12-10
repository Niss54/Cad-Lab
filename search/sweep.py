"""Parameter sweep for one template (CALIPER_02 §9.1): defaults first, then a Latin hypercube."""

import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from typing import get_args

import numpy as np
from scipy.stats import qmc

from checks.pool import N_WORKERS, check_many, make_pool
from checks.report import CheckReport
from grammar.patch import Evidence, Recommendation
from grammar.schema import DesignTemplate
from search.fitness import first_failure, fitness
from twins.models import ConstraintSheet, DeviceTwin

BATCH = 64
# below this, no param clearly moves the miss
_MIN_RHO = 0.1


@dataclass
class Sample:
    params: dict[str, float]
    report: CheckReport
    fitness: tuple[int, float, float]


@dataclass
class SweepResult:
    best_params: dict[str, float]
    best_report: CheckReport
    best_fitness: tuple[int, float, float]
    n_evaluated: int
    n_passed: int
    seconds: float
    samples_per_s: float
    failure_summary: str | None
    first_fail_counts: dict[str, int]
    # every sample in the order it was evaluated, defaults first
    samples: list[Sample] = field(default_factory=list)
    # keep using this pool: it's a new one if the one passed in broke
    pool: ProcessPoolExecutor | None = None

    def top(self, n: int = 5) -> list[Sample]:
        return sorted(self.samples, key=lambda s: s.fitness, reverse=True)[:n]


def sample_params(template: DesignTemplate, k: int, seed: int = 0) -> list[dict[str, float]]:
    """The template's defaults, then k Latin hypercube samples over each param's [min, max]."""
    samples = [{p.name: float(p.default) for p in template.params}]
    # an imported part has no params: the one sample is the part as it is
    if k > 0 and template.params:
        lo = np.array([p.min for p in template.params], dtype=float)
        hi = np.array([p.max for p in template.params], dtype=float)
        unit = qmc.LatinHypercube(d=len(lo), rng=seed).random(k)
        # scale by hand: qmc.scale refuses a param whose min equals its max
        for row in lo + unit * (hi - lo):
            samples.append({p.name: float(v) for p, v in zip(template.params, row)})
    return samples


def _alive(pool: ProcessPoolExecutor) -> bool:
    # a broken or shut-down pool refuses new work right away
    try:
        pool.submit(int)
    except (BrokenProcessPool, RuntimeError):
        return False
    return True


def _replace(pool: ProcessPoolExecutor) -> ProcessPoolExecutor:
    pool.shutdown(wait=False, cancel_futures=True)
    return make_pool(getattr(pool, "_max_workers", N_WORKERS))


def sweep(
    template: DesignTemplate,
    twin: DeviceTwin | None,
    sheet: ConstraintSheet,
    pool: ProcessPoolExecutor,
    k: int = 256,
    seed: int = 0,
    timeout_s: float = 5,
    on_progress: Callable[[int, int], None] | None = None,
) -> SweepResult:
    t0 = time.perf_counter()
    samples: list[Sample] = []
    n_passed = 0
    todo = sample_params(template, k, seed)
    for start in range(0, len(todo), BATCH):
        if not _alive(pool):
            # a worker crashed in the last batch; its lost samples already came back as failed reports
            pool = _replace(pool)
        batch = todo[start : start + BATCH]
        reports = check_many(pool, [(template, p, twin, sheet) for p in batch], timeout_s)
        for params, report in zip(batch, reports):
            samples.append(Sample(params, report, fitness(report)))
            n_passed += report.passed
        if on_progress:
            on_progress(len(samples), n_passed)
    if not _alive(pool):
        pool = _replace(pool)

    seconds = time.perf_counter() - t0
    best = max(samples, key=lambda s: s.fitness)
    counts = Counter(first_failure(s.report).check for s in samples if not s.report.passed)
    return SweepResult(
        best_params=best.params,
        best_report=best.report,
        best_fitness=best.fitness,
        n_evaluated=len(samples),
        n_passed=n_passed,
        seconds=seconds,
        samples_per_s=len(samples) / seconds if seconds > 0 else 0.0,
        failure_summary=None if n_passed else failure_summary(samples),
        first_fail_counts=dict(counts.most_common()),
        samples=samples,
        pool=pool,
    )


def failure_summary(samples: list[Sample]) -> str:
    """Plain text for a repair prompt: what fails most, the closest miss, and which param to move."""
    fails = [first_failure(s.report) for s in samples]
    check, count = Counter(f.check for f in fails).most_common(1)[0]
    i = max(range(len(samples)), key=lambda j: samples[j].fitness)
    values = ", ".join(f"{name}={value:.3g}" for name, value in samples[i].params.items())
    text = (
        f"{sum(s.report.passed for s in samples)}/{len(samples)} passed. "
        f"Most common first failure: {check} ({count}). "
        f"Closest sample: {fails[i].reason} with {values}."
    )
    hint = _param_hint(samples)
    return f"{text} {hint}" if hint else text


def _ranks(x: np.ndarray) -> np.ndarray:
    # 0-based ranks; tied values share the average of their ranks
    order = np.argsort(x, kind="stable")
    ranks = np.empty(len(x))
    ranks[order] = np.arange(len(x), dtype=float)
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    return (np.bincount(inverse, weights=ranks) / counts)[inverse]


def _rank_correlation(x: np.ndarray, y: np.ndarray) -> float:
    rx, ry = _ranks(x), _ranks(y)
    if rx.std() == 0 or ry.std() == 0:
        return 0.0
    return float(np.corrcoef(rx, ry)[0, 1])


def param_correlations(samples: list[Sample]) -> dict[str, float]:
    """Rank correlation of each param with how badly a sample did: + means bigger values miss by more."""
    # how bad each sample is: its place in the fitness order, worst last; failing at an earlier check
    # counts as worse than any miss at a later one, so different checks' units never get mixed
    order = {f: i for i, f in enumerate(sorted({s.fitness for s in samples}, reverse=True))}
    badness = np.array([order[s.fitness] for s in samples], dtype=float)
    rhos = {}
    for name in samples[0].params:
        x = np.array([s.params[name] for s in samples], dtype=float)
        rhos[name] = _rank_correlation(x, badness)
    return rhos


def range_moves(result: SweepResult, template: DesignTemplate, top: int = 2) -> list[tuple[dict, float]]:
    """set_range patches (with their correlation) that move the params most tied to the miss past their bound.

    No LLM: the sweep's own samples say which way is better. A range that sits on one side of zero stays there.
    """
    if result.n_passed or len(result.samples) < 3:
        return []
    rhos = param_correlations(result.samples)
    moves = []
    for p in template.params:
        rho = rhos.get(p.name, 0.0)
        width = p.max - p.min
        if abs(rho) < _MIN_RHO or width <= 0:
            continue
        # rho > 0: bigger values miss by more, so look below the range; else above it
        lo, hi = (p.min - width / 2, p.min) if rho > 0 else (p.max, p.max + width / 2)
        if p.min >= 0:
            lo = max(lo, 0.0)
        if p.max <= 0:
            hi = min(hi, 0.0)
        if hi - lo > 1e-9:
            moves.append(({"action": "set_range", "name": p.name, "min": round(lo, 4), "max": round(hi, 4)}, rho))
    return sorted(moves, key=lambda m: -abs(m[1]))[:top]


def range_recommendations(result: SweepResult, template: DesignTemplate, top: int = 2) -> list[Recommendation]:
    """range_moves as ordinary Recommendations, so they're applied and proven exactly like Qwen's."""
    check = first_failure(result.best_report).check
    evidence = f"check:{check}" if f"check:{check}" in get_args(Evidence) else "spec"
    recs = []
    for change, rho in range_moves(result, template, top):
        where = "below" if rho > 0 else "above"
        recs.append(Recommendation.model_validate({
            "kind": "fix",
            "issue": f"In the sweep's own samples, {change['name']} tracks the {check} miss (rank correlation {rho:+.2f}), "
                     f"so search {where} its range.",
            "evidence": evidence,
            "change": change,
            "expected": f"a smaller {check} miss",
            "confidence": round(min(abs(rho), 1.0), 2),
        }))
    return recs


def _param_hint(samples: list[Sample]) -> str | None:
    if len(samples) < 3:
        return None
    rhos = param_correlations(samples)
    name = max(rhos, key=lambda n: abs(rhos[n]))
    rho = rhos[name]
    if abs(rho) < _MIN_RHO:
        return f"No single param clearly moves the violation (strongest: {name}, rank correlation {rho:+.2f})."
    # rho > 0: bigger values miss by more, so move it down
    direction = "down" if rho > 0 else "up"
    return f"Moving {name} {direction} reduces the violation most (rank correlation with the miss {rho:+.2f})."
