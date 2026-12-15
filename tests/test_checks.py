import os
import signal
import time
from pathlib import Path

import psutil
import pytest
import trimesh

from checks.geometry import export_stl
from checks.pool import check_many, make_pool
from checks.report import CheckReport
from checks.run_checks import run_checks, run_checks_timed
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, Port, load_twin

GX10 = load_twin("gx10")
# the twin file has no mass yet; the stability tests need one
HEAVY_GX10 = GX10.model_copy(update={"mass_g": 1200.0})
TRAY_PARAMS = [
    {"name": "wall", "min": 2, "max": 6, "default": 3, "unit": "mm"},
    {"name": "floor", "min": 3, "max": 8, "default": 4, "unit": "mm"},
]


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


def template(ops: list[dict], pose_at=(0, 0, 0), rotate=(0, 0, 0)) -> DesignTemplate:
    return DesignTemplate.model_validate(
        {
            "strategy": "test",
            "params": TRAY_PARAMS,
            "device_pose": {"at": list(pose_at), "rotate_deg": list(rotate)},
            "ops": ops,
            "output": ops[-1]["id"],
        }
    )


def box(id_: str, size, at) -> dict:
    return {"op": "box", "id": id_, "size": size, "at": at, "centered": True}


# a tray with a 10 mm rim, @clear away from the device on every side
TRAY_OPS = [
    box("outer", ["@dev.x + 2*@clear + 2*$wall", "@dev.y + 2*@clear + 2*$wall", "$floor + 10"], [0, 0, "($floor + 10) / 2"]),
    box("pocket", ["@dev.x + 2*@clear", "@dev.y + 2*@clear", 20], [0, 0, "$floor + 10"]),
    {"op": "cut", "id": "tray", "a": "outer", "b": "pocket"},
]
# the device sits on the tray floor
TRAY = template(TRAY_OPS, pose_at=(0, 0, "$floor"))
TRAY_W = 150 + 2 * 0.3 + 2 * 3
TRAY_VOLUME = TRAY_W**2 * 14 - (150 + 2 * 0.3) ** 2 * 10


def test_tray_passes_everything(capsys):
    run_checks_timed(TRAY, {}, HEAVY_GX10, sheet())  # warm up OpenCascade before timing
    r, times = run_checks_timed(TRAY, {}, HEAVY_GX10, sheet())
    assert r.passed, r.reasons
    assert r.valid_solid and r.bed_ok and r.supported and r.stable
    assert r.collision_mm3 == pytest.approx(0, abs=1e-6)
    assert r.min_clearance_mm is None  # only enclosures and clips
    assert r.ports_blocked == [] and r.overhang_frac == pytest.approx(0, abs=1e-9)
    assert r.bbox_mm == pytest.approx([TRAY_W, TRAY_W, 14])
    assert r.volume_mm3 == pytest.approx(TRAY_VOLUME, rel=1e-6)
    assert r.grams_est == pytest.approx(TRAY_VOLUME / 1000 * 1.24) and r.score == -r.grams_est
    assert r.reasons == [] and r.params == {"wall": 3, "floor": 4}
    with capsys.disabled():
        print("\nper-check timing, tray on gx10:")
        for name, secs in times.items():
            print(f"  {name:<11}{secs * 1000:8.1f} ms")
        print(f"  {'total':<11}{sum(times.values()) * 1000:8.1f} ms")


def test_unknown_device_mass_is_noted():
    r = run_checks(TRAY, {}, GX10, sheet())
    assert r.passed and r.reasons == ["device mass unknown, stability uses the part only"]


def test_max_wall_scores_volume():
    r = run_checks(TRAY, {"wall": 5}, HEAVY_GX10, sheet(objective="max_wall"))
    assert r.passed and r.score == pytest.approx(r.volume_mm3) and r.params == {"wall": 5, "floor": 4}


def test_block_overlapping_the_device_fails_collision():
    t = template([box("block", [30, 20, 30], [70, 0, 30])])
    r = run_checks(t, {}, GX10, sheet(part_type="bracket", must_be_stable=False))
    assert not r.passed and r.valid_solid and r.bed_ok
    # device spans x -75..75, the block x 55..85: 20 x 20 x 30 overlap toward +X
    assert r.collision_mm3 == pytest.approx(12000, rel=1e-6)
    assert r.reasons == ["collision 12000 mm3 on +X side (limit 1 mm3)"]
    assert r.bbox_mm == pytest.approx([30, 20, 30]) and r.volume_mm3 == pytest.approx(18000)
    assert r.supported is None and r.ports_blocked is None and r.overhang_frac is None and r.grams_est is None


def test_wall_in_front_of_a_port_fails_ports_open():
    port = Port(id="usb_c", face="+Y", center_uv=[0, 25], size_wh=[10, 6], keepout_depth_mm=20)
    twin = GX10.model_copy(update={"ports": [port]})
    wall = box("wall", [80, 12, 40], [0, 84, 20])
    t = template([*TRAY_OPS, wall, {"op": "union", "id": "tray_wall", "a": "tray", "b": "wall"}], pose_at=(0, 0, "$floor"))
    # keep-out: y 75..95, x -5..5, z 26..32 once lifted onto the floor; the wall covers y 78..90 of it
    for open_ports in ([], ["usb_c"]):
        r = run_checks(t, {}, twin, sheet(open_ports=open_ports, must_be_stable=False))
        assert not r.passed and r.collision_mm3 < 1 and r.supported
        assert r.ports_blocked == ["usb_c"]
        assert r.reasons == ["blocks usb_c (720 mm3)"]
        assert r.stable is None and r.overhang_frac is None
    r = run_checks(t, {}, twin, sheet(open_ports=["hdmi", "usb_c"], must_be_stable=False))
    assert r.reasons == ["port hdmi is not on the gx10 twin, skipped", "blocks usb_c (720 mm3)"]


def test_tall_narrow_stand_with_offset_device_fails_stable():
    ops = [
        box("column", [20, 20, 101], [0, 0, 50.5]),
        box("top", [150, 60, 5], [0, 0, 102.5]),
        {"op": "union", "id": "stand", "a": "column", "b": "top"},
    ]
    t = template(ops, pose_at=(40, 0, 105))
    r = run_checks(t, {}, HEAVY_GX10, sheet())
    assert not r.passed and r.collision_mm3 < 1 and r.supported
    assert r.stable is False and r.overhang_frac is None
    # part 85000 mm3 of PLA centered on x=0, device 1200 g at x=40, the foot only reaches x=10
    part_g = 85000 / 1000 * 1.24
    com_x = 1200 * 40 / (1200 + part_g)
    assert len(r.reasons) == 1 and r.reasons[0].startswith(f"unstable: center of mass at ({com_x:.1f}, ")
    assert r.reasons[0].endswith(f"is {com_x - 10:.1f} mm outside the floor contact (need 2 mm inside)")


def test_upside_down_shelf_fails_printable():
    ops = [
        box("post", [20, 20, 61], [0, 0, 30.5]),
        box("shelf", [100, 100, 5], [0, 0, 62.5]),
        {"op": "union", "id": "shelf_up", "a": "post", "b": "shelf"},
    ]
    # the device sits well away from the part
    t = template(ops, pose_at=(300, 0, 0))
    r = run_checks(t, {}, GX10, sheet(part_type="bracket", must_be_stable=False))
    under = 100 * 100 - 20 * 20
    total = 100 * 100 + under + 4 * 100 * 5 + 4 * 20 * 60 + 20 * 20
    assert not r.passed and r.collision_mm3 == 0
    assert r.overhang_frac == pytest.approx(under / total, rel=1e-3)
    assert r.reasons == [f"overhang {under / total:.1%} of the surface faces down more than 45 degrees (limit 10%)"]


def test_stand_with_too_little_contact_fails_supported():
    t = template([box("pillar", [30, 30, 20], [0, 0, 10])], pose_at=(0, 0, 20))
    r = run_checks(t, {}, HEAVY_GX10, sheet())
    assert r.supported is False and r.stable is None
    assert r.reasons == ["not supported: contact 900 mm2 = 4.0% of the -Z face (need 15%)"]


def test_enclosure_clearance():
    s = sheet(part_type="enclosure", must_be_stable=False)
    # resting on the floor is allowed: only the 0.3 mm gaps at the sides count
    resting = run_checks(TRAY, {}, GX10, s)
    assert resting.passed, resting.reasons
    assert resting.min_clearance_mm == pytest.approx(0.3, abs=1e-6) and resting.supported is None
    floating = run_checks(template(TRAY_OPS, pose_at=(0, 0, "$floor + 0.5")), {}, GX10, s)
    assert floating.passed and floating.min_clearance_mm == pytest.approx(0.3, abs=1e-6)
    # a pocket only 0.1 mm bigger on each side is too tight, floor contact or not
    tight_pocket = box("pocket", ["@dev.x + 0.2", "@dev.y + 0.2", 20], [0, 0, "$floor + 10"])
    tight = run_checks(template([TRAY_OPS[0], tight_pocket, TRAY_OPS[2]], pose_at=(0, 0, "$floor")), {}, GX10, s)
    assert not tight.passed and tight.min_clearance_mm == pytest.approx(0.1, abs=1e-6)
    assert tight.reasons == ["clearance 0.10 mm, need at least 0.3 mm"]


# a plain block, with the device held well away from it at whatever angle the test wants
def _tilted(rotate) -> DesignTemplate:
    return template([box("block", [20, 20, 10], [0, 0, 5])], pose_at=(400, 0, 200), rotate=rotate)


def _angle(tilt) -> dict:
    return {"tilt_deg": tilt, "face_up": "-Y"}


@pytest.mark.parametrize(
    "rotate, tilt",
    [((0, 0, 0), 90), ((-20, 0, 0), 70), ((0, 30, 0), 60), ((0, 0, 45), 90), ((90, 0, 0), 0), ((180, 0, 0), -90)],
)
def test_tilt_is_the_angle_between_the_device_height_and_the_desk(rotate, tilt):
    r = run_checks(_tilted(rotate), {}, GX10, sheet(part_type="bracket", must_be_stable=False, orientation=_angle(tilt)))
    assert r.passed, r.reasons
    assert r.tilt_deg == pytest.approx(tilt, abs=1e-6)


def test_tilt_check_passes_within_3_degrees():
    s = sheet(part_type="bracket", must_be_stable=False, orientation=_angle(70))
    # leaning back 20 degrees from upright = 70 degrees to the desk
    assert run_checks(_tilted((-20, 0, 0)), {}, GX10, s).passed
    near = run_checks(_tilted((-17.5, 0, 0)), {}, GX10, s)
    assert near.passed and near.tilt_deg == pytest.approx(72.5)


def test_tilt_check_fails_at_85_with_the_numbers():
    r = run_checks(_tilted((-5, 0, 0)), {}, GX10, sheet(part_type="bracket", must_be_stable=False, orientation=_angle(70)))
    assert not r.passed and r.tilt_deg == pytest.approx(85)
    assert r.reasons == ["tilt 85.0 deg, wanted 70 +/- 3"]
    # checks after it never ran
    assert r.ports_blocked is None and r.overhang_frac is None


def test_no_tilt_request_leaves_tilt_null():
    r = run_checks(_tilted((-5, 0, 0)), {}, GX10, sheet(part_type="bracket", must_be_stable=False))
    assert r.passed and r.tilt_deg is None


def test_compile_error_is_the_only_reason():
    t = template([box("b", [10, 10, 10], [0, 0, 5]), {"op": "fillet", "id": "f", "target": "b", "selector": ">Z", "radius": -1}])
    r = run_checks(t, {}, GX10, sheet())
    assert not r.valid_solid and not r.passed
    assert len(r.reasons) == 1 and r.reasons[0].startswith("op 1 fillet: radius must be > 0")
    assert r.bbox_mm is None and r.bed_ok is None and r.volume_mm3 is None


def test_too_big_for_the_bed():
    t = template([box("long", [240, 20, 10], [0, 0, 5])], pose_at=(0, 300, 0))
    r = run_checks(t, {}, GX10, sheet(part_type="bracket", must_be_stable=False))
    assert r.bed_ok is False and r.collision_mm3 is None
    assert r.reasons == ["bbox 240.0 x 20.0 x 10.0 mm does not fit the 220 x 220 x 250 mm bed (X over by 20.0 mm)"]


def test_bad_pose_expression_is_reported_not_raised():
    t = template([box("b", [10, 10, 10], [0, 0, 5])], pose_at=("$nope", 0, 0))
    r = run_checks(t, {}, GX10, sheet())
    assert not r.passed and r.bed_ok
    assert r.reasons[0].startswith("place_twin check failed: ExprError: unknown param $nope")


def test_export_stl(tmp_path):
    path = export_stl(TRAY, {}, GX10, sheet(), tmp_path / "out" / "tray.stl")
    mesh = trimesh.load(path)
    assert mesh.is_watertight and mesh.volume == pytest.approx(TRAY_VOLUME, rel=1e-3)


# pool: these run inside spawned workers, so they live at module level


def nap(seconds: float, params: dict) -> CheckReport:
    time.sleep(seconds)
    return CheckReport(params=params, valid_solid=True, passed=True)


def boom(code: int, params: dict) -> CheckReport:
    raise RuntimeError(f"boom {code}")


def stuck(seconds: float, params: dict) -> CheckReport:
    # like a long OpenCascade call: the worker's alarm can't interrupt it
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
    try:
        time.sleep(seconds)
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGALRM})
    return CheckReport(params=params, valid_solid=True, passed=True)


def check_in(folder: str, n: int, params: dict) -> CheckReport:
    # hold this worker until n different workers have checked in, so all n are started and loaded
    (Path(folder) / str(os.getpid())).touch()
    deadline = time.monotonic() + 30
    while len(list(Path(folder).iterdir())) < n and time.monotonic() < deadline:
        time.sleep(0.01)
    return CheckReport(params=params, valid_solid=True, passed=len(list(Path(folder).iterdir())) >= n)


def test_check_many_turns_slow_and_broken_jobs_into_reports():
    pool = make_pool(2)
    try:
        assert all(r.passed for r in check_many(pool, [(0, {}), (0, {})], fn=nap))  # start both workers

        t0 = time.perf_counter()
        slow = check_many(pool, [(30, {"k": 1.0})], timeout_s=1, fn=nap)
        assert slow[0].passed is False and slow[0].reasons == ["timeout after 1 s"] and slow[0].params == {"k": 1.0}
        # the worker's own alarm stopped it, well before the parent's backstop
        assert time.perf_counter() - t0 < 2.5

        broken = check_many(pool, [(7, {"k": 2.0})], fn=boom)
        assert broken[0].passed is False and broken[0].reasons == ["RuntimeError: boom 7"]

        t0 = time.perf_counter()
        hung = check_many(pool, [(4, {"k": 3.0})], timeout_s=0.5, fn=stuck)
        assert hung[0].reasons == ["timeout after 0.5 s"]
        # here the alarm can't fire, so the parent gives up after timeout + grace
        assert time.perf_counter() - t0 < 3.5

        # the pool still works, and a run_checks job with a broken twin is a failed report, not an exception
        mixed = check_many(pool, [(TRAY, {}, HEAVY_GX10, sheet()), (TRAY, {}, None, sheet())])
        assert mixed[0].passed and not mixed[1].passed
        assert "AttributeError" in mixed[1].reasons[0]
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _worker_threads() -> list[int]:
    counts = []
    for p in psutil.Process().children():
        try:
            if "spawn_main" in " ".join(p.cmdline()):
                counts.append(p.num_threads())
        except psutil.Error:
            pass
    return counts


def test_pool_throughput_with_and_without_thread_cap(capsys, tmp_path):
    jobs = [(TRAY, {"wall": 2 + i % 5, "floor": 3 + i % 6}, HEAVY_GX10, sheet()) for i in range(480)]
    lines = []
    for cap in (True, False):
        folder = tmp_path / f"cap_{cap}"
        folder.mkdir()
        t0 = time.perf_counter()
        pool = make_pool(16, cap_threads=cap)
        try:
            # wait until all 16 workers are up, then one more round so OpenCascade is warm in each
            started = check_many(pool, [(str(folder), 16, {})] * 16, timeout_s=60, fn=check_in)
            warm = check_many(pool, jobs[:16], timeout_s=60)
            start_s = time.perf_counter() - t0
            threads = _worker_threads()
            t0 = time.perf_counter()
            reports = check_many(pool, jobs, timeout_s=60)
            secs = time.perf_counter() - t0
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        assert all(r.passed for r in started) and len(threads) == 16
        assert all(r.passed for r in warm + reports), [r.reasons for r in reports if not r.passed][:3]
        lines.append(
            f"  thread cap {'on ' if cap else 'off'}: {len(jobs) / secs:6.1f} checks/s "
            f"({len(jobs)} checks in {secs:.2f} s), start-up {start_s:.1f} s, "
            f"{len(threads)} workers x {min(threads)}-{max(threads)} threads"
        )
    with capsys.disabled():
        print("\n16-worker pool, tray on gx10:\n" + "\n".join(lines))
