"""Run model-written CadQuery code in a locked-down child process and check what it built."""
# this path exists only for experiment E1 (free-form code); the main pipeline never runs model code

import json
import os
import signal
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from checks.report import CheckReport
from twins.models import ConstraintSheet, DeviceTwin

MEM_BYTES = 4 << 30
CODE_NAME = "model_code.py"
NO_POSE = "no device pose"

# the trusted runner: limits, then CadQuery, then a guard, then the model's code; it reports through files only.
# python -I ignores sitecustomize on PYTHONPATH, so the runner installs the network guard itself, as an audit
# hook (it can't be removed and also catches raw sockets) that also blocks processes, ctypes and outside writes
_RUNNER = r'''
import json, os, resource, sys, traceback
code_path, out_dir, cpu_s, mem = sys.argv[1], os.path.realpath(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 2))
resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
import cadquery as cq

def report(**kw):
    with open(os.path.join(out_dir, "child.json"), "w") as f:
        json.dump(kw, f)

BLOCKED = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork",
           "os.forkpty", "pty.spawn", "os.kill", "os.killpg", "signal.pthread_kill", "ctypes.", "webbrowser.")
PATH_EVENTS = {"os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.chmod": 1, "os.chown": 1, "os.truncate": 1,
               "os.utime": 1, "shutil.rmtree": 1, "os.rename": 2, "os.link": 2, "os.symlink": 2}
WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

def inside(path):
    if isinstance(path, int):
        return True
    real = os.path.realpath(os.fsdecode(path))
    return real == out_dir or real.startswith(out_dir + os.sep)

def guard(event, args):
    if event.startswith(BLOCKED):
        raise PermissionError(f"sandbox: {event} is blocked")
    if event == "open" and len(args) > 2 and isinstance(args[2], int) and args[2] & WRITE and not inside(args[0]):
        raise PermissionError(f"sandbox: writing {args[0]!r} is blocked")
    if event in PATH_EVENTS and not all(inside(a) for a in args[: PATH_EVENTS[event]] if a is not None):
        raise PermissionError(f"sandbox: {event} outside the run folder is blocked")

def where(e):
    lines = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == "model_code.py"]
    return f"line {lines[-1]}: " if lines else ""

sys.addaudithook(guard)
ns = {"__name__": "__freeform__"}
try:
    with open(code_path) as f:
        source = f.read()
    exec(compile(source, "model_code.py", "exec"), ns)
    result = ns.get("result")
    if result is None:
        raise NameError("the code never set `result`")
    if isinstance(result, cq.Workplane):
        shapes = [v for v in result.vals() if isinstance(v, cq.Shape)]
        if not shapes:
            raise TypeError("`result` is a Workplane with no shapes")
        shape = shapes[0] if len(shapes) == 1 else cq.Compound.makeCompound(shapes)
    elif isinstance(result, cq.Shape):
        shape = result
    else:
        raise TypeError(f"`result` is a {type(result).__name__}, not a CadQuery shape")
    pose = ns.get("device_pose")
    shape.exportBrep(os.path.join(out_dir, "result.brep"))
    shape.exportStl(os.path.join(out_dir, "result.stl"), 0.1, 0.2)
    try:
        json.dumps(pose)
    except (TypeError, ValueError):
        pose = repr(pose)[:200]
    report(ok=True, device_pose=pose)
except BaseException as e:
    report(ok=False, error=f"{where(e)}{type(e).__name__}: {e}"[:400])
'''


def _kill(proc: subprocess.Popen) -> None:
    # the child leads its own process group, so this also gets anything it managed to start
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()
    proc.wait()


def run_freeform(code: str, timeout_s: float = 20, out_dir: str | Path | None = None) -> tuple[Path | None, str | None]:
    """Run code in a sandboxed child; return (result STL, None) or (None, error). Never raises."""
    try:
        out = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="caliper_freeform_"))
        out.mkdir(parents=True, exist_ok=True)
        out = out.resolve()
        for name in ("child.json", "result.stl", "result.brep"):
            (out / name).unlink(missing_ok=True)
        (out / CODE_NAME).write_text(code, encoding="utf-8")
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(out),
            "TMPDIR": str(out),
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        }
        cmd = [sys.executable, "-I", "-B", "-c", _RUNNER, str(out / CODE_NAME), str(out), str(int(timeout_s)), str(MEM_BYTES)]
        proc = subprocess.Popen(
            cmd, cwd=out, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except Exception as e:
        return None, f"could not start the sandbox: {type(e).__name__}: {e}"
    try:
        _, stderr = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _kill(proc)
        return None, f"timeout after {timeout_s:g} s"
    except BaseException:
        _kill(proc)
        raise
    try:
        child = json.loads((out / "child.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tail = stderr.decode("utf-8", "replace").strip().splitlines()[-1:] if stderr else []
        why = {-signal.SIGXCPU: "CPU time limit", -signal.SIGKILL: "killed (memory?)"}.get(proc.returncode, "")
        return None, f"child exited with code {proc.returncode} {why} without a report {' '.join(tail)}".strip()[:400]
    if not child.get("ok"):
        return None, str(child.get("error") or "unknown error")[:400]
    stl = out / "result.stl"
    if not stl.is_file() or not (out / "result.brep").is_file():
        return None, "the child reported success but wrote no STL/BREP"
    return stl, None


def device_pose(stl_path: Path) -> dict | None:
    """The numeric device_pose the code set next to `result`, or None if it set none (or a bad one)."""
    try:
        pose = json.loads((Path(stl_path).parent / "child.json").read_text(encoding="utf-8")).get("device_pose")
        at, rot = pose["at"], pose["rotate_deg"]
        if len(at) == 3 and len(rot) == 3:
            return {"at": [float(v) for v in at], "rotate_deg": [float(v) for v in rot]}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def basic_ok(r: CheckReport) -> bool:
    """Valid solid, fits the bed and doesn't hit the device: the checks every E1 design gets."""
    from checks.geometry import TOUCH_MM3

    return r.valid_solid and bool(r.bed_ok) and r.collision_mm3 is not None and r.collision_mm3 <= TOUCH_MM3


def _shell(pose: dict):
    # a one-op template that only carries the pose, so run_checks places the device as it does for templates
    from grammar.schema import DesignTemplate

    return DesignTemplate.model_validate(
        {
            "strategy": "freeform",
            "params": [{"name": "unused", "min": 0, "max": 1, "default": 0, "unit": "mm"}],
            "device_pose": pose,
            "ops": [{"op": "box", "id": "part", "size": [1, 1, 1], "at": [0, 0, 0], "centered": True}],
            "output": "part",
        }
    )


@contextmanager
def _as_compiled(part) -> Iterator[None]:
    # run_checks builds its part from the template; hand it the free-form solid instead, so every other check
    # runs exactly as it does for grammar designs. Pool workers run one job at a time, and this always undoes itself
    import checks.run_checks as rc

    original = rc.compile_part
    rc.compile_part = lambda *args: (part, None)
    try:
        yield
    finally:
        rc.compile_part = original


def check_freeform(brep_path: str, pose: dict | None, twin: DeviceTwin, sheet: ConstraintSheet) -> CheckReport:
    """Every check that doesn't need template params, on free-form geometry; meant for a checks/pool.py worker."""
    # imported here so the parent and the pool's initializer stay light
    import cadquery as cq

    from checks.geometry import TOUCH_MM3, bbox_mm, bed_fit_reason, overlap
    from checks.run_checks import run_checks_timed
    from grammar.compile import place_twin

    r = CheckReport(params={}, valid_solid=False, passed=False)
    try:
        solids = cq.Shape.importBrep(brep_path).Solids()
        if len(solids) != 1:
            r.reasons.append(f"result must be exactly one solid, got {len(solids)} solids")
            return r
        part = solids[0]
        if not part.isValid():
            r.reasons.append("result is 1 solid but not a valid one")
            return r

        if pose is not None:
            with _as_compiled(part):
                r, _ = run_checks_timed(_shell(pose), {}, twin, sheet)
            r.params = {}
            return r

        # no pose: the basic checks with the device left at the origin, and every check after them fails
        r.valid_solid = True
        r.bbox_mm = bbox_mm(part)
        r.volume_mm3 = float(part.Volume())
        reason = bed_fit_reason(r.bbox_mm, sheet.bed_mm)
        r.bed_ok = reason is None
        if reason:
            r.reasons.append(reason)
            return r
        body, _ = place_twin(twin, _shell({"at": [0, 0, 0], "rotate_deg": [0, 0, 0]}), {}, sheet.clearance_mm)
        vol, _ = overlap(part, body)
        r.collision_mm3 = vol
        if vol > TOUCH_MM3:
            r.reasons.append(f"collision {vol:.0f} mm3 (limit {TOUCH_MM3:g} mm3)")
            return r
        r.reasons.append(NO_POSE)
    except Exception as e:
        r.reasons.append(f"check failed: {type(e).__name__}: {e}"[:300])
    return r
