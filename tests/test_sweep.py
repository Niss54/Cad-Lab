import math
import os
import signal

import numpy as np
import pytest

from checks.pool import make_pool
from checks.report import CheckReport
from checks.run_checks import run_checks
from grammar.schema import DesignTemplate
from search.fitness import HARD_CHECKS, first_failure, fitness
from search.sweep import sample_params, sweep
from twins.models import ConstraintSheet, Port, load_twin

GX10 = load_twin("gx10")
# the twin file has no mass yet; stability needs one
HEAVY_GX10 = GX10.model_copy(update={"mass_g": 1200.0})


def sheet(**kw) -> ConstraintSheet:
    base = {
        "part_type": "stand",
        "device_id": "gx10",
        "orientation": {"tilt_deg": None, "face_up": "+Z"},
        "open_ports": [],
        "must_be_stable": True,
        "objective": "min_material",
        "notes": "",
    }
    return ConstraintSheet(**{**base, **kw})


def template(params: list[dict], ops: list[dict], pose_at) -> DesignTemplate:
    return DesignTemplate.model_validate(
        {
            "strategy": "test",
            "params": params,
            "device_pose": {"at": list(pose_at), "rotate_deg": [0, 0, 0]},
            "ops": ops,
            "output": ops[-1]["id"],
        }
    )


def box(id_: str, size, at) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": True}


def param(name: str, lo: float, hi: float, default: float) -> dict:
    return {"name": name, "min": lo, "max": hi, "default": default, "unit": "mm"}


TRAY_PARAMS = [param("wall", 2, 6, 3), param("floor", 3, 8, 4)]
TRAY_OPS = [
    box("outer", ["@dev.x + 2*@clear + 2*$wall", "@dev.y + 2*@clear + 2*$wall", "$floor + 10"], [0, 0, "($floor + 10) / 2"]),
    box("pocket", ["@dev.x + 2*@clear", "@dev.y + 2*@clear", 20], [0, 0, "$floor + 10"]),
    {"op": "cut", "id": "tray", "a": "outer", "b": "pocket"},
]
# every sample of this one passes
TRAY = template(TRAY_PARAMS, TRAY_OPS, (0, 0, "$floor"))

# the device sits on a T (a 20 mm column under a 60 x 150 plate), slid sideways by $shift; it only
# stays standing while the center of mass is over the column, which needs |shift| < 8.47 mm
NARROW = template(
    [param("shift", -100, 100, 60)],
    [
        box("column", [20, 20, 31], [0, 0, 15.5]),
        box("plate", [60, 150, 5], [0, 0, 32.5]),
        {"op": "union", "id": "tee", "a": "column", "b": "plate"},
    ],
    ("$shift", 0, 35),
)
# the plate overhangs; this one is about stability
NARROW_SHEET = sheet(max_overhang_frac=1.0)
NARROW_LIMIT = 8 * (1200 + 57000 / 1000 * 1.24) / 1200

# a block that always sits inside the device: it can never pass, and only $s changes the overlap
NEVER = template(
    [param("s", 10, 50, 30), param("y_off", -10, 10, 0)],
    [box("block", ["$s", "$s", "$s"], [0, "$y_off", "$s / 2"])],
    (0, 0, 0),
)
NEVER_SHEET = sheet(part_type="bracket", must_be_stable=False)


@pytest.fixture(scope="module")
def pool():
    p = make_pool(4)
    yield p
    p.shutdown(wait=True, cancel_futures=True)


def test_samples_start_with_defaults_and_repeat_with_the_seed():
    a, b, c = sample_params(NEVER, 64, seed=0), sample_params(NEVER, 64, seed=0), sample_params(NEVER, 64, seed=1)
    assert len(a) == 65 and a[0] == {"s": 30.0, "y_off": 0.0}
    assert a == b and a[1:] != c[1:]
    # Latin hypercube: each param's 64 values land one per 1/64 slice of its range
    for name, lo, hi in (("s", 10, 50), ("y_off", -10, 10)):
        x = np.array([s[name] for s in a[1:]])
        assert sorted(np.floor((x - lo) / (hi - lo) * 64).astype(int).tolist()) == list(range(64))


def test_sweep_checks_the_defaults_first(pool):
    seen = []
    r = sweep(NARROW, HEAVY_GX10, NARROW_SHEET, pool, k=7, on_progress=lambda n, p: seen.append((n, p)))
    assert r.n_evaluated == 8 and r.samples[0].params == {"shift": 60.0}
    # the default leans too far
    assert r.samples[0].report.stable is False
    assert seen == [(8, r.n_passed)]


def test_sweep_finds_a_narrow_passing_range(pool):
    r = sweep(NARROW, HEAVY_GX10, NARROW_SHEET, pool, k=64)
    # the passing band is 8.5% of the range, so the hypercube puts at least 5 samples in it
    assert r.n_passed >= 5 and r.best_report.passed and r.failure_summary is None
    assert r.best_fitness[0] == len(HARD_CHECKS)
    for s in r.samples:
        shift = abs(s.params["shift"])
        if shift < NARROW_LIMIT - 0.2:
            assert s.report.passed, (shift, s.report.reasons)
        elif shift > NARROW_LIMIT + 0.2:
            assert not s.report.passed
    assert r.first_fail_counts["stable"] > 0
    assert r.samples_per_s > 0 and r.seconds > 0


def test_never_passing_template_says_why(pool):
    r = sweep(NEVER, GX10, NEVER_SHEET, pool, k=32)
    assert r.n_passed == 0 and r.first_fail_counts == {"collision": 33}
    assert r.failure_summary.startswith("0/33 passed. Most common first failure: collision (33). Closest sample: collision ")
    assert "Moving s down reduces the violation most (rank correlation with the miss +1.00)" in r.failure_summary
    # the closest miss is the smallest block
    assert r.best_params["s"] == min(s.params["s"] for s in r.samples)
    assert r.best_report.collision_mm3 == pytest.approx(r.best_params["s"] ** 3, rel=1e-6)
    assert f"s={r.best_params['s']:.3g}" in r.failure_summary


def test_broken_pool_is_rebuilt():
    pool = make_pool(2)
    killed = []

    def kill_a_worker(evaluated: int, passed: int) -> None:
        # like a worker dying inside OpenCascade, right after the first batch
        if not killed:
            proc = next(iter(pool._processes.values()))
            os.kill(proc.pid, signal.SIGKILL)
            killed.append(proc.pid)

    r = sweep(TRAY, HEAVY_GX10, sheet(), pool, k=191, on_progress=kill_a_worker)
    try:
        assert killed and r.n_evaluated == 192
        assert r.pool is not pool and r.pool.submit(int).result(timeout=60) == 0
        # batch 1 ran before the crash and batch 3 on the new pool; batch 2 may be lost
        assert r.n_passed >= 128
        assert all(first_failure(s.report).check == "error" for s in r.samples if not s.report.passed)
    finally:
        r.pool.shutdown(wait=True, cancel_futures=True)
        pool.shutdown(wait=False, cancel_futures=True)


def test_fitness_order():
    def failed(**kw) -> CheckReport:
        return CheckReport(params={}, valid_solid=True, bed_ok=True, passed=False, **kw)

    cheap = CheckReport(params={}, valid_solid=True, passed=True, score=-10.0)
    heavy = CheckReport(params={}, valid_solid=True, passed=True, score=-20.0)
    ports = failed(collision_mm3=0.0, ports_blocked=["usb_c"], reasons=["blocks usb_c (9 mm3)"])
    small = failed(collision_mm3=5.0, reasons=["collision 5 mm3 on +X side (limit 1 mm3)"])
    big = failed(collision_mm3=500.0, reasons=["collision 500 mm3 on +X side (limit 1 mm3)"])
    broken = CheckReport(params={}, valid_solid=False, passed=False, reasons=["op 1 fillet: OpenCascade failed"])
    shuffled = [big, broken, heavy, small, ports, cheap]
    assert sorted(shuffled, key=fitness, reverse=True) == [cheap, heavy, ports, small, big, broken]


def _ff(ops: list[dict], pose_at, twin=GX10, params=None, **kw):
    t = template(TRAY_PARAMS, ops, pose_at)
    return first_failure(run_checks(t, params or {}, twin, sheet(**kw)))


def test_first_failure_reads_real_reports():
    bracket = {"part_type": "bracket", "must_be_stable": False}
    # each case: (first failure, hard checks passed before it, violation)
    ff = _ff([box("long", [240, 20, 10], [0, 0, 5])], (0, 300, 0), **bracket)
    assert (ff.check, ff.index, ff.violation) == ("bed_fit", HARD_CHECKS.index("bed_fit"), pytest.approx(20))

    ff = _ff([box("block", [30, 20, 30], [70, 0, 30])], (0, 0, 0), **bracket)
    assert (ff.check, ff.index) == ("collision", HARD_CHECKS.index("collision"))
    assert ff.violation == pytest.approx(12000)

    tight = box("pocket", ["@dev.x + 0.2", "@dev.y + 0.2", 20], [0, 0, "$floor + 10"])
    ff = _ff([TRAY_OPS[0], tight, TRAY_OPS[2]], (0, 0, "$floor"), part_type="enclosure", must_be_stable=False)
    assert (ff.check, ff.index, ff.violation) == ("clearance", HARD_CHECKS.index("clearance"), pytest.approx(0.2, abs=1e-6))

    ff = _ff([box("pillar", [30, 30, 20], [0, 0, 10])], (0, 0, 20), HEAVY_GX10)
    assert (ff.check, ff.index, ff.violation) == ("supported", HARD_CHECKS.index("supported"), pytest.approx(11.0))

    # the tray holds the device flat-bottomed, so it stands at 90 deg: 2 deg past 85 +/- 3
    ff = _ff(TRAY_OPS, (0, 0, "$floor"), HEAVY_GX10, orientation={"tilt_deg": 85, "face_up": "+Z"})
    assert (ff.check, ff.index, ff.violation) == ("orientation", HARD_CHECKS.index("orientation"), pytest.approx(2.0))

    port = Port(id="usb_c", face="+Y", center_uv=[0, 25], size_wh=[10, 6], keepout_depth_mm=20)
    wall = [box("wall", [80, 12, 40], [0, 84, 20]), {"op": "union", "id": "tw", "a": "tray", "b": "wall"}]
    ff = _ff([*TRAY_OPS, *wall], (0, 0, "$floor"), GX10.model_copy(update={"ports": [port]}), must_be_stable=False)
    assert (ff.check, ff.index, ff.violation) == ("ports_open", HARD_CHECKS.index("ports_open"), pytest.approx(720))

    r = run_checks(NARROW, {"shift": 60}, HEAVY_GX10, NARROW_SHEET)
    ff = first_failure(r)
    # 2 mm margin + how far past the column's edge the center of mass sits
    com_x = 60 * 1200 / (1200 + 57000 / 1000 * 1.24)
    assert (ff.check, ff.index) == ("stable", HARD_CHECKS.index("stable")) and ff.violation == pytest.approx(2 + com_x - 10, abs=0.06)

    shelf = [box("post", [20, 20, 61], [0, 0, 30.5]), box("shelf", [100, 100, 5], [0, 0, 62.5])]
    ff = _ff([*shelf, {"op": "union", "id": "s", "a": "post", "b": "shelf"}], (300, 0, 0), **bracket)
    assert (ff.check, ff.index) == ("printable", HARD_CHECKS.index("printable"))
    assert ff.violation == pytest.approx(9600 / 26800 - 0.10, rel=1e-3)

    fillet = {"op": "fillet", "id": "f", "target": "b", "selector": ">Z", "radius": -1}
    ff = _ff([box("b", [10, 10, 10], [0, 0, 5]), fillet], (0, 0, 0))
    assert (ff.check, ff.index, ff.violation) == ("valid_solid", HARD_CHECKS.index("valid_solid"), math.inf)

    ff = _ff([box("b", [10, 10, 10], [0, 0, 5])], ("$nope", 0, 0))
    assert (ff.check, ff.index) == ("error", HARD_CHECKS.index("collision")) and "place_twin check failed" in ff.reason

    timeout = CheckReport(params={}, valid_solid=False, passed=False, reasons=["timeout after 5 s"])
    assert first_failure(timeout).check == "timeout"
