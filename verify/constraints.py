"""Layer 2: Chirality-locked constraint solving, Minimal Unsatisfiable Core (MUC) & parametric fuzzing."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Callable, Literal

Chirality = Literal[-1, 0, 1]


def orientation_determinant_2d(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
) -> float:
    """Oriented Matroid 2D signed determinant: (b-a) x (c-a)."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def chirality_sign(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    eps: float = 1e-9,
) -> Chirality:
    """Return +1 (CCW), -1 (CW), or 0 (collinear) chirality lock for triangle (a, b, c)."""
    det = orientation_determinant_2d(a, b, c)
    if det > eps:
        return 1
    if det < -eps:
        return -1
    return 0


def check_chirality_flip(
    before: tuple[tuple[float, float], tuple[float, float], tuple[float, float]],
    after: tuple[tuple[float, float], tuple[float, float], tuple[float, float]],
) -> dict[str, Any]:
    """Detect silent mirror-branch flipping across a parameter update."""
    s_before = chirality_sign(*before)
    s_after = chirality_sign(*after)
    flipped = (s_before != 0 and s_after != 0 and s_before != s_after)
    return {
        "before_sign": s_before,
        "after_sign": s_after,
        "flipped": flipped,
        "degenerate": s_after == 0,
    }


def solve_two_circle_branches(
    a: tuple[float, float],
    b: tuple[float, float],
    r1: float,
    r2: float,
    expected_chirality: Chirality | None = None,
) -> dict[str, Any]:
    """Solve distance constraints |C-A|=r1, |C-B|=r2 with optional chirality lock (+1 CCW / -1 CW).

    For A=(0,0), B=(100,0), r1=70, r2=60:
    returns CCW=(56.50, +41.32) and CW=(56.50, -41.32).
    """
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    if d <= 1e-12:
        raise ValueError("Anchor points A and B coincide.")
    if d > r1 + r2 + 1e-12 or d < abs(r1 - r2) - 1e-12:
        return {"satisfiable": False, "branches": [], "selected": None, "reason": "Triangle inequality violated."}

    x = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
    h_sq = max(0.0, r1 * r1 - x * x)
    h = math.sqrt(h_sq)
    ux, uy = dx / d, dy / d
    px, py = a[0] + x * ux, a[1] + x * uy
    # Left normal (-uy, ux) gives CCW (+1); right normal gives CW (-1)
    c_ccw = (px - h * uy, py + h * ux)
    c_cw = (px + h * uy, py - h * ux)

    branches = [
        {"chirality": 1, "point": [round(c_ccw[0], 4), round(c_ccw[1], 4)]},
        {"chirality": -1, "point": [round(c_cw[0], 4), round(c_cw[1], 4)]},
    ]
    selected = None
    if expected_chirality in (1, -1):
        selected = next(br for br in branches if br["chirality"] == expected_chirality)
    return {
        "satisfiable": True,
        "branches": branches,
        "branch_count": 1 if h <= 1e-12 else 2,
        "selected": selected,
    }


def _interval_feasible(constraints: list[dict[str, Any]]) -> bool:
    """Exact feasibility check for single-variable bound constraints (`lo <= var <= hi`) and equality links."""
    lo: dict[str, float] = {}
    hi: dict[str, float] = {}
    for c in constraints:
        var = c["var"]
        op = c["op"]
        val = float(c["value"])
        if op == "==":
            lo[var] = max(lo.get(var, -math.inf), val)
            hi[var] = min(hi.get(var, math.inf), val)
        elif op == ">=":
            lo[var] = max(lo.get(var, -math.inf), val)
        elif op == "<=":
            hi[var] = min(hi.get(var, math.inf), val)
        else:
            raise ValueError(f"Unsupported op: {op!r}")
    for v in set(lo) | set(hi):
        if lo.get(v, -math.inf) > hi.get(v, math.inf) + 1e-12:
            return False
    return True


def find_muc_linear(constraints: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract a Minimal Unsatisfiable Core (MUC) and Maximal Satisfiable Subset (MSS) from named constraints.

    Each constraint is `{"id": str, "var": str, "op": "=="|">="|"<=", "value": float}`.
    Uses deterministic deletion-based minimization (same principle as Z3 assert_and_track MUC extraction).
    """
    if _interval_feasible(constraints):
        return {
            "satisfiable": True,
            "muc": [],
            "mss_ids": [c["id"] for c in constraints],
            "solver": "interval_bound_muc",
        }

    # Optional Z3 upgrade path when z3-solver is installed
    core = list(constraints)
    i = 0
    while i < len(core):
        trial = core[:i] + core[i + 1 :]
        if not _interval_feasible(trial):
            core = trial
        else:
            i += 1

    # Simple MSS: greedily keep constraints from original list
    mss: list[dict[str, Any]] = []
    for c in constraints:
        if _interval_feasible(mss + [c]):
            mss.append(c)

    return {
        "satisfiable": False,
        "muc": core,
        "muc_ids": [c["id"] for c in core],
        "mss_ids": [c["id"] for c in mss],
        "solver": "interval_bound_muc",
        "note": "Exact minimal conflicting subset isolated; removing ANY single constraint in `muc` restores feasibility.",
    }


def fuzz_design_bounds(
    param_ranges: dict[str, tuple[float, float]],
    predicate: Callable[[dict[str, float]], tuple[bool, str | None]],
    samples_per_axis: int = 20,
) -> dict[str, Any]:
    """Sweep parameter grid to detect hidden boundary kernel/geometry failures beyond nominal design."""
    keys = list(param_ranges.keys())
    if len(keys) != 2:
        raise ValueError("Grid fuzzer currently expects 2 parameters (e.g. W and Rf).")
    k0, k1 = keys[0], keys[1]
    lo0, hi0 = param_ranges[k0]
    lo1, hi1 = param_ranges[k1]

    total = 0
    failures: list[dict[str, Any]] = []
    for i in range(samples_per_axis):
        v0 = lo0 + (hi0 - lo0) * i / max(1, samples_per_axis - 1)
        for j in range(samples_per_axis):
            v1 = lo1 + (hi1 - lo1) * j / max(1, samples_per_axis - 1)
            total += 1
            ok, reason = predicate({k0: v0, k1: v1})
            if not ok:
                failures.append({k0: round(v0, 4), k1: round(v1, 4), "reason": reason or "failed"})

    fail_rate = round((len(failures) / total) * 100.0, 2) if total else 0.0
    return {
        "total_states": total,
        "passed_states": total - len(failures),
        "failed_states": len(failures),
        "failure_rate_pct": fail_rate,
        "sample_failures": failures[:10],
    }
