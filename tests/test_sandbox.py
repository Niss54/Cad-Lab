import importlib.util
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from eval.sandbox import check_freeform, device_pose, run_freeform

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or importlib.util.find_spec("cadquery") is None,
    reason="the sandbox uses Linux rlimits and CadQuery (runs on the GX10)",
)

ROOT = Path(__file__).resolve().parents[1]
BOX = """import cadquery as cq
result = cq.Workplane("XY").box(10, 20, 30)
device_pose = {"at": [0, 0, 100], "rotate_deg": [0, 0, 0]}
"""


def _task(name: str):
    from twins.models import ConstraintSheet, load_twin

    data = json.loads((ROOT / "eval" / "fit_tasks" / f"{name}.json").read_text(encoding="utf-8"))
    return load_twin(data["device_id"]), ConstraintSheet.model_validate(data["sheet"])


def test_simple_box_gives_an_stl(tmp_path):
    stl, error = run_freeform(BOX, out_dir=tmp_path)
    assert error is None
    assert stl.is_file() and stl.stat().st_size > 0
    assert device_pose(stl) == {"at": [0.0, 0.0, 100.0], "rotate_deg": [0.0, 0.0, 0.0]}


def test_infinite_loop_is_killed_on_timeout(tmp_path):
    t0 = time.monotonic()
    stl, error = run_freeform("while True:\n    pass\n", timeout_s=3, out_dir=tmp_path)
    assert stl is None
    assert "timeout" in error or "CPU time" in error
    assert time.monotonic() - t0 < 10


def test_sleeping_code_is_killed_on_timeout(tmp_path):
    stl, error = run_freeform("import time\ntime.sleep(60)\n", timeout_s=3, out_dir=tmp_path)
    assert stl is None and error == "timeout after 3 s"


def test_socket_connection_is_blocked(tmp_path):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(8)
    got = []
    threading.Thread(target=lambda: got.append(_accept(listener)), daemon=True).start()
    port = listener.getsockname()[1]
    code = f"import socket\nsocket.create_connection(('127.0.0.1', {port}), timeout=2)\n"
    stl, error = run_freeform(code, out_dir=tmp_path)
    listener.close()
    assert stl is None
    assert "sandbox: socket" in error and "blocked" in error
    assert got in ([], [None])


def _accept(listener: socket.socket):
    try:
        return listener.accept()
    except OSError:
        return None


@pytest.mark.parametrize(
    "code, expected",
    [
        ("import subprocess\nsubprocess.run(['true'])\n", "sandbox: subprocess.Popen is blocked"),
        ("import os\nos.system('true')\n", "sandbox: os.system is blocked"),
        ("import ctypes\nctypes.CDLL(None)\n", "blocked"),
    ],
)
def test_processes_and_ctypes_are_blocked(tmp_path, code, expected):
    stl, error = run_freeform(code, out_dir=tmp_path)
    assert stl is None and expected in error


def test_writes_outside_the_run_folder_are_blocked(tmp_path):
    outside = tmp_path / "outside.txt"
    code = f"open({str(outside)!r}, 'w').write('x')\n"
    stl, error = run_freeform(code, out_dir=tmp_path / "run")
    assert stl is None and "blocked" in error
    assert not outside.exists()


@pytest.mark.parametrize(
    "code, expected",
    [
        ("x = 1\nraise ValueError('boom')\n", "line 2: ValueError: boom"),
        ("def f(:\n", "SyntaxError"),
        ("raise SystemExit(3)\n", "SystemExit: 3"),
        ("import os\nos._exit(3)\n", "exited with code 3"),
        ("x = 1\n", "never set `result`"),
        ("result = 42\n", "not a CadQuery shape"),
        ("x = bytearray(6 << 30)\n", "MemoryError"),
    ],
)
def test_errors_come_back_as_text_never_raised(tmp_path, code, expected):
    stl, error = run_freeform(code, out_dir=tmp_path)
    assert stl is None and expected in error


def test_prompt_example_builds_and_checks(tmp_path):
    from agents.freeform import EXAMPLE

    stl, error = run_freeform(EXAMPLE, out_dir=tmp_path)
    assert error is None
    twin, sheet = _task("01_zenscreen_stand")
    report = check_freeform(str(stl.with_suffix(".brep")), device_pose(stl), twin, sheet)
    assert report.valid_solid and report.bed_ok


def test_check_catches_a_collision(tmp_path):
    # a 50 mm cube right where the GX10 sits
    code = "import cadquery as cq\nresult = cq.Workplane().box(50, 50, 50)\ndevice_pose = {'at': [0, 0, 0], 'rotate_deg': [0, 0, 0]}\n"
    stl, _ = run_freeform(code, out_dir=tmp_path)
    twin, sheet = _task("06_gx10_tray")
    report = check_freeform(str(stl.with_suffix(".brep")), device_pose(stl), twin, sheet)
    assert report.valid_solid and report.bed_ok
    assert report.collision_mm3 > 1000 and not report.passed


# a 3 mm slab under the GX10, which rests on it lying flat; without a pose the device sits at the origin
SLAB = """import cadquery as cq
result = cq.Workplane("XY").box(170, 170, 3).translate((0, 0, 1.5))
device_pose = {"at": [0, 0, 3], "rotate_deg": [0, 0, 0]}
"""
SLAB_NO_POSE = """import cadquery as cq
result = cq.Workplane("XY").box(170, 170, 3).translate((0, 0, -1.5))
"""


def test_freeform_gets_the_checks_after_collision(tmp_path):
    stl, _ = run_freeform(SLAB, out_dir=tmp_path)
    twin, sheet = _task("06_gx10_tray")
    report = check_freeform(str(stl.with_suffix(".brep")), device_pose(stl), twin, sheet)
    assert report.valid_solid and report.bed_ok and report.collision_mm3 <= 1
    # the stand checks ran on the free-form part, not just the basic three
    assert report.supported is not None
    assert report.params == {}


def test_freeform_without_a_pose_fails_the_later_checks(tmp_path):
    from eval.e1 import _apply_freeform
    from eval.sandbox import NO_POSE

    stl, _ = run_freeform(SLAB_NO_POSE, out_dir=tmp_path)
    assert device_pose(stl) is None
    twin, sheet = _task("06_gx10_tray")
    report = check_freeform(str(stl.with_suffix(".brep")), None, twin, sheet)
    assert not report.passed and NO_POSE in report.reasons
    row = {}
    _apply_freeform(row, report)
    assert row["fail_tag"] == "no_pose" and row["basic_ok"] and not row["passes_all_checks"]


def test_recheck_rewrites_only_freeform_rows(tmp_path, monkeypatch):
    from eval import e1

    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    run_freeform(SLAB, out_dir=tmp_path / "artifacts" / "e1" / "06_gx10_tray_s0_freeform")
    old = {"experiment": "E1", "condition": "freeform", "task": "06_gx10_tray", "seed": 0, "valid_solid": True,
           "basic_ok": True, "passes_all_checks": True, "solved": True, "fail_tag": None, "error": None, "seconds": 9.0,
           "checks": "valid_solid, bed_fit, collision"}
    other = '{"experiment": "L1", "condition": "loop_on", "task": "06_gx10_tray", "seed": 0, "budget_s": 90}\n'
    runs = tmp_path / "runs.jsonl"
    runs.write_text(other + json.dumps(old) + "\n", encoding="utf-8")

    assert e1.recheck_freeform(runs, workers=1) == 0
    lines = runs.read_text(encoding="utf-8").splitlines(keepends=True)
    assert lines[0] == other
    row = json.loads(lines[1])
    assert row["checks"] == e1.FREEFORM_CHECKS and "rechecked_at" in row
    assert row["solved"] == row["passes_all_checks"] and row["valid_solid"] and row["basic_ok"]
