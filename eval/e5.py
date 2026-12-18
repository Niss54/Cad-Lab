"""Experiment E5 (and E1 again on the same prompts): a fixed subset of the public CADPrompt benchmark, with no
device. Qwen writes each part twice, as a DesignTemplate in our grammar and as free-form CadQuery code, and both
are scored against the mesh the benchmark's own expert script builds."""
# usage, on the GX10 (the dataset is not in this repo: eval/cadprompt/README.md says where it comes from):
#   python eval/e5.py subset --data ~/CAD_Code_Generation/CADPrompt    40 ids, random.Random(0) -> eval/cadprompt/subset.json
#   python eval/e5.py truth --data ...                                  each expert script, in the sandbox -> ground_truth.jsonl
#   flock ~/qwen.lock python eval/e5.py run --data ...                  both modes on every prompt -> eval/results_e5/runs.jsonl
#   python eval/e5.py summarize                                         eval/results_e5/RESULTS.md and fig_e5_cadprompt.png
# rerunning `run` skips rows already there; nothing here is used by the app

import argparse
import asyncio
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# the scorer: one closed solid, and the Chamfer distance on normalized surface points (eval/cadprompt/score.py)
from eval.cadprompt.score import N_POINTS, POINT_SEED, chamfer  # noqa: F401
from eval.cadprompt.score import one_solid as _one_solid
from eval.cadprompt.score import shape_points as _points

# keep the top level light: spawned pool workers re-run it before their thread caps are set
SOURCE = "https://github.com/Kamel773/CAD_Code_Generation"
SUBSET = ROOT / "eval" / "cadprompt" / "subset.json"
OUT = ROOT / "eval" / "results_e5"
ARTIFACTS = ROOT / "artifacts" / "e5"
CONDITIONS = ("grammar", "freeform")
# the benchmark's prompt that states sizes; without sizes a shape's proportions can't be scored
PROMPT_FILE = "Natural_Language_Descriptions_Prompt_with_specific_measurements.txt"
CODE_FILE = "Python_Code.py"
NEEDED = (PROMPT_FILE, CODE_FILE)
SUBSET_N = 40
SUBSET_SEED = 0
# the benchmark's sizes are in "units" (its parts are about 1 unit across); both modes are told this scale
UNIT_MM = 100.0
SWEEP_K = 32
# the same sampling settings as E1
MAX_TOKENS = 3000
TEMPERATURE = 0.7
SEED = 0
CONCURRENCY = 8
# seconds one compile, one sandboxed script and one meshing job may take
COMPILE_S, SANDBOX_S, MESH_S = 10, 30, 60

SCALE_NOTE = (
    f"Units are mm and degrees. The request gives sizes in units: use 1 unit = {UNIT_MM:g} mm.\n"
    "There is no device: the part stands alone. Build it where the request puts it and apply any rotation it asks\n"
    "for; when it names no plane or axis, sketch on the XY plane and extrude along +Z."
)
GRAMMAR_EXAMPLE = {
    "strategy": "a plate with one round hole through it",
    "params": [
        {"name": "length", "min": 72, "max": 88, "default": 80, "unit": "mm"},
        {"name": "width", "min": 45, "max": 55, "default": 50, "unit": "mm"},
        {"name": "thick", "min": 5.4, "max": 6.6, "default": 6, "unit": "mm"},
        {"name": "hole_r", "min": 7.2, "max": 8.8, "default": 8, "unit": "mm"},
    ],
    "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
    "ops": [
        {"op": "box", "id": "plate", "size": ["$length", "$width", "$thick"], "at": [0, 0, "$thick / 2"], "centered": True},
        {"op": "hole", "id": "part", "target": "plate", "at": [0, 0, "$thick / 2"], "radius": "$hole_r",
         "depth": "$thick + 2", "axis": "Z"},
    ],
    "output": "part",
}
FREEFORM_EXAMPLE = '''import cadquery as cq

length, width, thick, hole_r = 80, 50, 6, 8
plate = cq.Workplane("XY").box(length, width, thick).translate((0, 0, thick / 2))
result = plate.faces(">Z").workplane().hole(2 * hole_r)
'''
_EXPORTED = re.compile(r"cq\.exporters\.export\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,")
_STATED = re.compile(r"(\d+(?:\.\d+)?)\s*units?\b")


def grammar_system() -> str:
    """E1's grammar prompt without the device: the same description of the grammar, word for word."""
    from eval import e1

    full = e1.grammar_system()
    start, end = full.index("A DesignTemplate has:"), full.index("Example, for a different device")
    return (
        "You design 3D-printable parts. You answer with ONE DesignTemplate as JSON: a parametric design in a CAD\n"
        "grammar that code builds with CadQuery.\n\n"
        f"{SCALE_NOTE}\n\n"
        f"{full[start:end]}"
        'device_pose is not used here: write {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]} and never use @dev or @clear.\n'
        "Give every size the request states its own param, with the stated size as its default and min and max\n"
        "about 10% either side.\n\n"
        f"Example, for a different request:\n{json.dumps(GRAMMAR_EXAMPLE)}"
    )


def freeform_system() -> str:
    return (
        "You design 3D-printable parts. You answer with ONE Python script that builds the part with CadQuery.\n\n"
        f"{SCALE_NOTE}\n\n"
        "The script:\n"
        "- uses only `import cadquery as cq` and `import math`;\n"
        "- puts the finished part in a variable named `result`: a cq.Workplane or cq.Shape holding exactly one solid;\n"
        "- reads no files, uses no network and prints nothing.\n"
        "Reply with the script in one ```python block and nothing else.\n\n"
        f"Example, for a different request:\n```python\n{FREEFORM_EXAMPLE}```"
    )


def brief(prompt: str) -> str:
    """The user message; both modes send exactly this."""
    return f"Request: {prompt.strip()}"


def stated_mm(prompt: str) -> list[float]:
    """Every size the prompt states ("0.75 units"), in mm."""
    return [float(x) * UNIT_MM for x in _STATED.findall(prompt)]


def pick_sample(samples: list[dict], stated: list[float]) -> int | None:
    """Which swept sample to keep: the valid one whose numbers sit closest to the sizes the prompt states, the
    defaults (sample 0) winning a tie; with nothing stated, the defaults, else the first valid sample.
    Each sample is {"valid": bool, "params": {name: value}, "bbox": [x, y, z]}. Never looks at the expert's part."""
    valid = [i for i, s in enumerate(samples) if s["valid"]]
    if not valid:
        return None
    if not stated:
        return valid[0]

    def miss(i: int) -> float:
        numbers = [abs(v) for v in samples[i]["params"].values()] + list(samples[i]["bbox"])
        return sum(min(abs(n - s) for n in numbers) / s for s in stated if s > 0)

    return min(valid, key=lambda i: (round(miss(i), 9), i))


def with_result(code: str) -> tuple[str | None, str | None]:
    """An expert script plus one line, `result = <what it exports>`, so the sandbox can pick the part up.
    The script itself is not changed. Returns (code, None) or (None, why)."""
    names = _EXPORTED.findall(code)
    if not names:
        return None, "the script has no cq.exporters.export(...) line"
    return f"{code.rstrip()}\n\nresult = {names[-1]}\n", None


class _TookTooLong(BaseException):
    pass


def _alarm(signum, frame):
    raise _TookTooLong


def _limited(seconds: int, fn, *args):
    # pool workers run jobs on their main thread, so an alarm can cut a stuck OpenCascade call short
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(seconds)
    try:
        return fn(*args)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def brep_job(brep_path: str) -> dict:
    """In a pool worker: a B-rep file -> {"valid", "error", "bbox", "points"}."""
    import cadquery as cq

    try:
        shape = _limited(MESH_S, cq.Shape.importBrep, brep_path)
        problem = _one_solid(shape)
        if problem:
            return {"valid": False, "error": problem, "bbox": None, "points": None}
        size, points = _limited(MESH_S, _points, shape)
    except _TookTooLong:
        return {"valid": False, "error": f"timeout after {MESH_S} s", "bbox": None, "points": None}
    except Exception as e:
        return {"valid": False, "error": f"{type(e).__name__}: {e}"[:300], "bbox": None, "points": None}
    return {"valid": True, "error": None, "bbox": size, "points": points}


def _null_twin():
    # the compiler wants a device for @dev and the pose; a 1 mm cube at the origin that no op refers to
    from twins.models import DeviceTwin

    return DeviceTwin(id="none", name="no device", mass_g=None, body=[{"shape": "box", "size": [1, 1, 1], "at": [0, 0, 0.5]}])


def grammar_job(template_json: str, stated: list[float]) -> dict:
    """In a pool worker: build the template at its defaults and at SWEEP_K more samples, keep the one pick_sample
    names, and return its points. {"valid", "error", "bbox", "points", "picked", "n_valid", "defaults_valid"}."""
    from grammar.compile import compile_template
    from grammar.schema import DesignTemplate
    from search.sweep import sample_params

    template = DesignTemplate.model_validate_json(template_json)
    twin = _null_twin()
    built, samples = [], []
    first_error = None
    for params in sample_params(template, SWEEP_K, SEED):
        try:
            result = _limited(COMPILE_S, compile_template, template, params, twin, 0.0)
            solid, error = result.solid, result.error
        except _TookTooLong:
            solid, error = None, f"timeout after {COMPILE_S} s"
        except Exception as e:
            solid, error = None, f"{type(e).__name__}: {e}"[:300]
        if solid is None and first_error is None:
            first_error = error
        bb = solid.BoundingBox() if solid is not None else None
        built.append(solid)
        samples.append({"valid": solid is not None, "params": params, "bbox": [bb.xlen, bb.ylen, bb.zlen] if bb else []})
    info = {"n_valid": sum(s["valid"] for s in samples), "defaults_valid": samples[0]["valid"]}
    picked = pick_sample(samples, stated)
    if picked is None:
        return {"valid": False, "error": first_error or "no sample built", "bbox": None, "points": None, "picked": None, **info}
    try:
        size, points = _limited(MESH_S, _points, built[picked])
    except _TookTooLong:
        return {"valid": False, "error": f"meshing timed out after {MESH_S} s", "bbox": None, "points": None, "picked": picked, **info}
    except Exception as e:
        return {"valid": False, "error": f"{type(e).__name__}: {e}"[:300], "bbox": None, "points": None, "picked": picked, **info}
    return {"valid": True, "error": None, "bbox": size, "points": points, "picked": picked, **info}


def choose_subset(ids: list[str]) -> list[str]:
    return random.Random(SUBSET_SEED).sample(sorted(ids), SUBSET_N)


def dataset_ids(data: Path) -> list[str]:
    return sorted(d.name for d in data.iterdir() if d.is_dir() and all((d / f).is_file() for f in NEEDED))


def _commit_of(folder: Path) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None if done.returncode == 0 else None


def load_subset() -> dict:
    return json.loads(SUBSET.read_text(encoding="utf-8"))


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            # a line cut off mid-write; its job just runs again
            continue
    return rows


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
        f.flush()


async def _in_pool(pool, fn, *args, timeout_s: float):
    return await asyncio.wait_for(asyncio.wrap_future(pool.submit(fn, *args)), timeout_s)


def build_truth(data: Path, ids: list[str], pool) -> list[dict]:
    """Run every expert script in the sandbox and keep its points; one row each, built or not."""
    import numpy as np

    from eval.sandbox import run_freeform

    rows = []
    for n, prompt_id in enumerate(ids, 1):
        row = {"task": prompt_id, "built": False, "error": None, "bbox_units": None}
        folder = ARTIFACTS / "truth" / prompt_id
        code, why = with_result((data / prompt_id / CODE_FILE).read_text(encoding="utf-8", errors="replace"))
        if code is None:
            row["error"] = why
        else:
            stl, error = run_freeform(code, SANDBOX_S, folder)
            if stl is None:
                row["error"] = error
            else:
                got = pool.submit(brep_job, str(stl.with_suffix(".brep"))).result(timeout=MESH_S + 30)
                if got["valid"]:
                    np.save(folder / "points.npy", np.array(got["points"]))
                    row.update(built=True, bbox_units=[round(v, 5) for v in got["bbox"]])
                else:
                    row["error"] = got["error"]
        rows.append(row)
        print(f"[{n}/{len(ids)}] {prompt_id}: {'built' if row['built'] else 'DROPPED: ' + str(row['error'])[:120]}", flush=True)
    return rows


class E5:
    """One design attempt per job: Qwen writes the part, then our own code builds it and measures it."""

    def __init__(self, data: Path, pool, commit: str | None) -> None:
        self.data, self.pool, self.commit = data, pool, commit
        self.llm = asyncio.Semaphore(CONCURRENCY)

    async def __call__(self, prompt_id: str, condition: str) -> dict:
        import numpy as np

        prompt = (self.data / prompt_id / PROMPT_FILE).read_text(encoding="utf-8", errors="replace")
        row = {
            "experiment": "E5", "condition": condition, "task": prompt_id, "seed": SEED,
            "run_id": f"E5-{condition}-{prompt_id}", "model": os.getenv("MODEL_NAME", "qwen3.6"), "commit": self.commit,
            "started_at": datetime.now().isoformat(timespec="seconds"), "concurrency": CONCURRENCY,
            "prompt_file": PROMPT_FILE, "prompt_chars": len(prompt), "stated_sizes": len(stated_mm(prompt)),
            "valid_solid": False, "chamfer": None, "tokens_in": 0, "tokens_out": 0, "retries": 0, "llm_seconds": 0.0,
            "geometry_seconds": 0.0, "fail_tag": None, "error": None,
        }
        got = await (self.grammar if condition == "grammar" else self.freeform)(prompt_id, prompt, row)
        row["seconds"] = round(row["llm_seconds"] + row["geometry_seconds"], 2)
        if got and got["valid"]:
            row["valid_solid"] = True
            row["bbox_mm"] = [round(v, 3) for v in got["bbox"]]
            truth = np.load(ARTIFACTS / "truth" / prompt_id / "points.npy")
            row["chamfer"] = round(chamfer(np.array(got["points"]), truth), 6)
        return row

    def _usage(self, row: dict, info: dict) -> None:
        row["tokens_in"], row["tokens_out"] = info["tokens_in"], info["tokens_out"]
        row["retries"], row["llm_seconds"] = info["retries"], round(info["seconds"], 2)

    async def grammar(self, prompt_id: str, prompt: str, row: dict) -> dict | None:
        from grammar.fixup import tidy_template
        from grammar.schema import DesignTemplate
        from llm.client import LLMError, LLMServerError, chat_json

        row["sweep_k"] = SWEEP_K
        messages = [{"role": "system", "content": grammar_system()}, {"role": "user", "content": brief(prompt)}]
        try:
            async with self.llm:
                template, info = await chat_json(messages, DesignTemplate, temperature=TEMPERATURE, max_tokens=MAX_TOKENS,
                                                 fixup=tidy_template, seed=SEED)
        except LLMServerError:
            raise
        except LLMError as e:
            self._usage(row, e.info)
            row["fail_tag"], row["error"] = "schema_retry", str(e)[:400]
            return None
        self._usage(row, info)
        out = ARTIFACTS / "designs"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{prompt_id}_grammar.json").write_text(template.model_dump_json(indent=1), encoding="utf-8")
        t0 = time.perf_counter()
        try:
            got = await _in_pool(self.pool, grammar_job, template.model_dump_json(), stated_mm(prompt),
                                 timeout_s=(SWEEP_K + 1) * COMPILE_S + MESH_S + 30)
        except TimeoutError:
            got = {"valid": False, "error": "the sweep job timed out", "picked": None, "n_valid": 0, "defaults_valid": False}
        row["geometry_seconds"] = round(time.perf_counter() - t0, 2)
        row["n_valid_samples"], row["defaults_valid"], row["picked_index"] = got["n_valid"], got["defaults_valid"], got["picked"]
        if not got["valid"]:
            row["fail_tag"] = "timeout" if "timed out" in str(got["error"]) or "timeout" in str(got["error"]) else "compile"
            row["error"] = str(got["error"])[:400]
        return got

    async def freeform(self, prompt_id: str, prompt: str, row: dict) -> dict | None:
        from agents.freeform import _problem, extract_code
        from eval.sandbox import run_freeform
        from llm.client import chat_text

        messages = [{"role": "system", "content": freeform_system()}, {"role": "user", "content": brief(prompt)}]
        total = {"tokens_in": 0, "tokens_out": 0, "seconds": 0.0, "retries": 0}
        code = problem = None
        # the same single retry agents/freeform.write_code gives: no code block, or code that doesn't parse
        for attempt in range(2):
            async with self.llm:
                text, info = await chat_text(messages, TEMPERATURE, MAX_TOKENS, SEED)
            for key in ("tokens_in", "tokens_out", "seconds"):
                total[key] += info[key]
            code = extract_code(text)
            problem = _problem(code)
            if problem and info["finish_reason"] == "length":
                problem = f"it was cut off at max_tokens={MAX_TOKENS}, keep it shorter; {problem}"
            total["retries"] = attempt
            if problem is None:
                break
            messages = [*messages, {"role": "assistant", "content": text},
                        {"role": "user", "content": f"That reply can't be used: {problem}. Send the full script again in one ```python block."}]
        self._usage(row, total)
        if problem is not None:
            row["fail_tag"], row["error"] = "schema_retry", problem
            return None
        run_dir = ARTIFACTS / "designs" / f"{prompt_id}_freeform"
        t0 = time.perf_counter()
        stl, error = await asyncio.to_thread(run_freeform, code, SANDBOX_S, run_dir)
        got = None
        if stl is not None:
            try:
                got = await _in_pool(self.pool, brep_job, str(stl.with_suffix(".brep")), timeout_s=2 * MESH_S + 30)
            except TimeoutError:
                got = {"valid": False, "error": "the meshing job timed out"}
        row["geometry_seconds"] = round(time.perf_counter() - t0, 2)
        if stl is None:
            row["fail_tag"] = "timeout" if error.startswith("timeout") else "compile"
            row["error"] = error
        elif not got["valid"]:
            row["fail_tag"] = "not_one_solid" if "solid" in str(got["error"]) else "compile"
            row["error"] = str(got["error"])[:400]
        return got


async def run_all(data: Path, ids: list[str], pool, out: Path, commit: str | None) -> int:
    done = {(r["task"], r["condition"]) for r in _rows(out)}
    jobs = [(i, c) for i in ids for c in CONDITIONS if (i, c) not in done]
    print(f"{len(ids)} prompts x {len(CONDITIONS)} modes = {len(ids) * len(CONDITIONS)} designs; "
          f"{len(done)} already in {out.name}, {len(jobs)} to go ({CONCURRENCY} at a time)", flush=True)
    e5 = E5(data, pool, commit)
    t0, n = time.monotonic(), 0

    async def one(prompt_id: str, condition: str) -> None:
        nonlocal n
        row = await e5(prompt_id, condition)
        _append(out, row)
        n += 1
        what = f"chamfer {row['chamfer']:.4f}" if row["chamfer"] is not None else f"no solid ({row['fail_tag']})"
        print(f"[{n}/{len(jobs)}] {condition} {prompt_id}: {what}, {row['tokens_out']} tokens, {row['seconds']:.0f} s "
              f"| elapsed {time.monotonic() - t0:.0f} s", flush=True)

    await asyncio.gather(*(one(i, c) for i, c in jobs))
    return 0


def summarize(out_dir: Path) -> int:
    """eval/results_e5/RESULTS.md and fig_e5_cadprompt.png, every number from the rows."""
    from eval import build_final, figures
    from eval.run_eval import git_commit

    runs, truth_path = out_dir / "runs.jsonl", out_dir / "ground_truth.jsonl"
    rows = _rows(runs)
    if not rows:
        print(f"no rows in {runs}")
        return 2
    rel = lambda p: str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)  # noqa: E731
    lines = ["# E5: the CADPrompt subset, grammar vs free-form", "",
             f"Generated by eval/e5.py summarize at commit {git_commit()} from `{rel(runs)}` and `{rel(truth_path)}`. "
             "Bootstrap intervals are 95%, over prompts. Regenerate rather than edit.", ""]
    lines += build_final._benchmark_section(rows, rel(runs), _rows(truth_path))
    with figures.plt.rc_context():
        figures._style()
        fig = figures.fig_e5_cadprompt(rows, out_dir)
    if fig:
        lines += [f"![E5](./{fig.name})", ""]
    (out_dir / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {rel(out_dir / 'RESULTS.md')}" + (f" and {rel(fig)}" if fig else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="E5: the CADPrompt subset, grammar vs free-form code, scored against the expert's mesh.")
    ap.add_argument("step", choices=("subset", "truth", "run", "summarize"))
    ap.add_argument("--data", type=Path, help="the dataset's CADPrompt folder (one folder per prompt)")
    ap.add_argument("--out-dir", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.step == "summarize":
        return summarize(args.out_dir)
    data = args.data.expanduser() if args.data else None
    if data is None or not data.is_dir():
        print(f"no dataset at {data}: see eval/cadprompt/README.md")
        return 2

    if args.step == "subset":
        ids = dataset_ids(data)
        chosen = choose_subset(ids)
        SUBSET.parent.mkdir(parents=True, exist_ok=True)
        SUBSET.write_text(json.dumps({
            "source": SOURCE, "commit": _commit_of(data), "prompts_in_dataset": len(ids), "seed": SUBSET_SEED,
            "n": SUBSET_N, "prompt_file": PROMPT_FILE, "ids": chosen,
        }, indent=1) + "\n", encoding="utf-8")
        print(f"{len(ids)} prompts in {data}; {len(chosen)} chosen with random.Random({SUBSET_SEED}) -> {SUBSET}")
        return 0

    from dotenv import load_dotenv

    from checks.pool import N_WORKERS, make_pool
    from eval.run_eval import git_commit

    load_dotenv(ROOT / ".env")
    ids = load_subset()["ids"]
    missing = [i for i in ids if not all((data / i / f).is_file() for f in NEEDED)]
    if missing:
        print(f"{len(missing)} subset prompts are not in {data}: {missing[:5]}")
        return 2
    pool = make_pool(N_WORKERS)
    try:
        truth_path = args.out_dir / "ground_truth.jsonl"
        if args.step == "truth":
            rows = build_truth(data, ids, pool)
            truth_path.parent.mkdir(parents=True, exist_ok=True)
            truth_path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            print(f"{sum(r['built'] for r in rows)} of {len(rows)} expert scripts built -> {truth_path}")
            return 0
        built = [r["task"] for r in _rows(truth_path) if r["built"]]
        if not built:
            print(f"no ground truth in {truth_path}: run `python eval/e5.py truth --data ...` first")
            return 2
        return asyncio.run(run_all(data, built, pool, args.out_dir / "runs.jsonl", git_commit()))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    sys.exit(main())
