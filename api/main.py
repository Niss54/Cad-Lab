"""Caliper API: REST routes, the run socket and the telemetry sampler (CALIPER_02 §11)."""

import asyncio
import json
import logging
import os
import platform
import re
import secrets
import socket
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from api import access, agent_llm, live, replay, results, review, store, telemetry, voice, voice_tools, ws
from api import collab as collab_api
from api import imports as imports_api
from api import interop as interop_api
from api import perf as perf_api
from api import print as print_api
from api import proof as proof_api
from api import studio as studio_api
from api import verify as verify_api
from grammar.schema import DesignTemplate
from twins.accuracy import twin_accuracy
from twins.models import LIBRARY, NO_DEVICE, ConstraintSheet, DeviceTwin, load_twin, user_twins_dir
from twins.tmp import find_twin, save_temp_twin

ROOT = Path(__file__).resolve().parents[1]
# settings are read when used, so loading .env here covers every module
load_dotenv(ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("api.main")
# the telemetry sampler asks llama-server for /slots twice a second; don't log every request
logging.getLogger("httpx").setLevel(logging.WARNING)

UI_DIST = ROOT / "ui" / "dist"

# running replays, kept here so they aren't garbage collected mid-run
_tasks: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init()
    sampler = asyncio.create_task(telemetry.run())
    yield
    sampler.cancel()
    review.shutdown_pool()
    for task in _tasks:
        task.cancel()
    await asyncio.gather(sampler, *_tasks, return_exceptions=True)


app = FastAPI(title="Caliper", lifespan=lifespan)
# CORS_ORIGINS, the visitors' rate limits and where a phone call may be asked from; no passcode, anyone can run Caliper
app.add_middleware(access.Access)
app.include_router(ws.router)
app.include_router(imports_api.router)
# Caliper Voice (ElevenLabs): optional, off without a key in .env
app.include_router(voice.router)
# the phone agent's answers come from Qwen here; closed without CALIPER_LLM_TOKEN in .env
app.include_router(agent_llm.router)
# Talk to Caliper: the tools the phone and browser agent calls (token only)
app.include_router(voice_tools.router)
# the "running on the GX10" proof panel: live readings and one tiny prompt
app.include_router(proof_api.router)
# Adaptive CAD Performance Platform: read-only profiler, LOD planner, incremental DAG
app.include_router(perf_api.router)
# CAD Collaboration: content-addressed revisions, branches, semantic diff/merge, review layers & locks
app.include_router(collab_api.router)
# Loss-Aware Multi-CAD Interoperability: format routing, preflight, Canonical CAD-IR, Information Loss Ledger
app.include_router(interop_api.router)
# Zero-Defect CAD Verification: physics fits, stack-ups, MUC/chirality, GD&T audit & CI gates
app.include_router(verify_api.router)
# Prompt-to-CAD Studio: Stitch-style 1BHK/2BHK/3BHK+ architectural generation & DXF export
app.include_router(studio_api.router)


class RunRequest(BaseModel):
    request: str = Field(min_length=1, max_length=2000)
    # a device the person picked; left out or null (the default), the device comes from the request itself: a
    # library device it names, a device whose sizes it gives, or no device at all
    device_id: str | None = None
    # "eval" is a run started by a script: a newer request doesn't take its place
    source: Literal["live", "eval"] = "live"
    # left out, the demo settings apply (DEMO_N, DEMO_ITERS, DEMO_BUDGET_S in .env)
    n_designers: int | None = Field(None, ge=1, le=64)
    max_iters: int | None = Field(None, ge=1, le=10)
    time_budget_s: float | None = Field(None, gt=0, le=1800)
    mode: Literal["grammar", "freeform"] = "grammar"


def _setting(name: str, default: float, cast=int):
    # read on every run, so a changed .env applies after an API restart without code changes
    try:
        return cast(os.getenv(name, default))
    except ValueError:
        log.warning("%s=%r isn't a number; using %s", name, os.getenv(name), default)
        return cast(default)


def demo_settings() -> dict:
    # designers, iterations per designer (the first one is its own template) and the time budget
    return {
        "n": _setting("DEMO_N", 8),
        "max_iters": _setting("DEMO_ITERS", 5),
        "budget_s": _setting("DEMO_BUDGET_S", 600, float),
    }


def _replay_mode() -> bool:
    # REPLAY=true in .env plays the recorded run instead of calling Qwen (CALIPER_02 §15)
    return os.getenv("REPLAY", "false").strip().lower() in ("1", "true", "yes")


def _start(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


@app.post("/runs")
async def create_run(body: RunRequest) -> dict:
    """Start a run: {run_id}. Or, when the request lacks a number only the person knows, {question, missing_info}."""
    twin = None
    if body.device_id is not None:
        # a missing twin means the run can't start (CALIPER_02 §5 row 6)
        try:
            twin = load_twin(body.device_id)
        except (OSError, ValueError):
            raise HTTPException(404, f"unknown device_id {body.device_id!r}")
    run_id = f"run_{secrets.token_hex(4)}"
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    demo = demo_settings()
    n = body.n_designers or demo["n"]

    if _replay_mode():
        store.save_run(run_id, body.request, body.device_id, body.mode, n, started_at, source="replay")
        ws.open_run(run_id)
        telemetry.mark_replay(run_id)
        _start(replay.play(run_id, speed=replay.speed()))
        return {"run_id": run_id}

    # one job at a time: it uses all 16 checker workers and Qwen's slots. The newest request wins over a live
    # run; a review, or a run a script started, is never pushed aside
    review_id, going = live.current_review(), live.current()
    if review_id is not None:
        raise HTTPException(409, _busy_message(("review", review_id), "press Run again"))
    if going is not None and not live.replaceable(going):
        raise HTTPException(409, f"An evaluation run ({going}) is going and can't be replaced: wait for it to finish.")

    # every request is read by one Qwen call (agents/spec_agent.py), with the picked device when one was picked:
    # the part, its device and every size it gives come from the request. Loaded here so a broken agents/ or llm/
    # import can't stop the API from starting
    from agents import spec_agent
    from llm.client import LLMError

    try:
        plan = await spec_agent.plan_request(body.request, twin)
    except LLMError as e:
        raise HTTPException(503, f"Couldn't read the request: Qwen didn't answer ({e})")
    if plan.question:
        # nothing starts and the run that is going stays: the person answers first, and the answer may
        # come at once, so this request doesn't count against the visitor's run limit (api/access.py)
        return JSONResponse(
            {"question": plan.question, "missing_info": plan.missing_info},
            headers={access.NOTHING_STARTED: "1"},
        )
    twin, extra = plan.twin, plan.run_args()
    if plan.new_twin:
        save_temp_twin(twin)

    going = live.current()
    if going is not None and live.replaceable(going):
        await live.replace(going)
    busy = live.claim(run_id)
    if busy:
        raise HTTPException(409, _busy_message(busy, "press Run again"))
    device_id = twin.id if twin is not None else NO_DEVICE
    store.save_run(run_id, body.request, device_id, body.mode, n, started_at, source=body.source)
    ws.open_run(run_id)
    telemetry.start_logging(run_id)
    live.launch(
        run_id, body.request, twin, n, body.max_iters or demo["max_iters"], body.time_budget_s or demo["budget_s"],
        source=body.source, **extra,
    )
    return {"run_id": run_id}


@app.get("/runs/{run_id}/twin")
async def run_twin(run_id: str) -> dict:
    # the device a run was about, in the shape GET /twins gives: a library twin, or one typed in for this run
    run = store.get_run(run_id)
    twin = find_twin(run["run"]["device_id"]) if run is not None else None
    if twin is None:
        raise HTTPException(404, "this run has no device twin")
    return {**twin.model_dump(), "bbox_mm": twin.bbox_mm(), "accuracy": twin_accuracy(twin)}


@app.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict:
    # stops the live run: its lineages are cancelled, run_done follows on its socket, GET /runs/{id} says why
    if live.current() != run_id or not live.cancel(run_id):
        raise HTTPException(409, f"{run_id} isn't running, so there is nothing to stop")
    return {"run_id": run_id, "stopped": True}


@app.get("/status")
async def status(request: Request) -> dict:
    # what scripts/preflight.sh checks before a demo; host and machine let the UI name the box it really runs on
    return {
        "live_run": live.current(), "review": live.current_review(), "replay": _replay_mode(), "demo": demo_settings(),
        "host": socket.gethostname(), "machine": platform.machine(),
        # whether this client may ask for a phone call: only the GX10 itself and its local network (api/access.py)
        "call_allowed": access.is_local(request.scope),
    }


def _busy_message(busy: tuple[str, str], then: str) -> str:
    kind, job_id = busy
    what = f"A live run ({job_id}) is still going" if kind == "run" else f"A review ({job_id}) is running"
    return f"{what}. Caliper does one job at a time on the GX10: wait for it to finish, then {then}."


FIT_TASKS = ROOT / "eval" / "fit_tasks"


class ReviewRequest(BaseModel):
    template: DesignTemplate
    twin_id: str
    # a fit task's name (e.g. "01_zenscreen_stand") for its constraint sheet, or the sheet itself
    task: str | None = None
    sheet: ConstraintSheet | None = None
    # recommend-and-prove rounds; review_design's own default when left out
    rounds: int | None = Field(None, ge=1, le=5)


@app.post("/review")
async def review_design(body: ReviewRequest) -> dict:
    try:
        twin = load_twin(body.twin_id)
    except (OSError, ValueError):
        # not in the library: a twin typed in for a run, or "none" for a part that fits no device
        twin = find_twin(body.twin_id)
        if twin is None and body.twin_id != NO_DEVICE:
            raise HTTPException(404, f"unknown twin_id {body.twin_id!r}")
    sheet = body.sheet
    if sheet is None and not body.task and any(op.op == "imported" for op in body.template.ops):
        sheet = imported_sheet(twin)
    if sheet is None:
        if not body.task:
            raise HTTPException(422, "give either task (a fit task name) or sheet")
        path = FIT_TASKS / f"{body.task}.json"
        if not re.fullmatch(r"[A-Za-z0-9_-]+", body.task) or not path.is_file():
            raise HTTPException(404, f"unknown task {body.task!r} (see eval/fit_tasks/)")
        sheet = ConstraintSheet.model_validate(json.loads(path.read_text(encoding="utf-8"))["sheet"])

    review_id = f"review_{secrets.token_hex(4)}"
    busy = live.claim(review_id, kind="review")
    if busy:
        raise HTTPException(409, _busy_message(busy, "review again"))
    # loaded here so a broken llm/ import can't stop the API from starting
    from llm.client import LLMError

    try:
        # review_design does CPU work and waits of its own: a worker thread with its own event loop, like a live run
        return await asyncio.to_thread(review.run, review_id, body.template, twin, sheet, body.rounds)
    except LLMError as e:
        raise HTTPException(503, f"The review couldn't reach Qwen: {e}")
    except Exception as e:
        log.exception("review %s failed", review_id)
        raise HTTPException(500, f"The review failed: {type(e).__name__}: {e}")
    finally:
        live.release(review_id)


@app.get("/results")
async def eval_results() -> dict:
    # only what's in RESULTS_DIR (the eval queue's eval/results/); {"empty": true} when there's nothing yet
    return results.collect()


@app.get("/results/files/{name:path}")
async def eval_result_file(name: str) -> FileResponse:
    path = results.file_path(name)
    if path is None:
        raise HTTPException(404, "no such PNG, CSV or MD in the results folder")
    return FileResponse(path, media_type=results.SERVED[path.suffix.lower()])


@app.get("/review/examples")
async def review_examples() -> list[dict]:
    # the real failed designs in grammar/examples/review/, each with its twin and task, for "Load example"
    return review.examples()


@app.get("/tasks")
async def fit_tasks() -> list[dict]:
    # the fit tasks in eval/fit_tasks/, for pickers
    tasks = []
    for path in sorted(FIT_TASKS.glob("*.json")):
        task = json.loads(path.read_text(encoding="utf-8"))
        sheet = task.get("sheet", {})
        tasks.append({
            "name": path.stem, "device_id": task.get("device_id"), "request": task.get("request"),
            "part_type": sheet.get("part_type"),
        })
    return tasks


def _print_lookup(lookup, key: str):
    try:
        return lookup(key)
    except print_api.NotFound as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, f"the STL couldn't be checked for printing: {e}")


async def _print_file(lookup, key: str, suffix: str) -> FileResponse:
    # the mesh work runs in a thread so the event loop keeps serving the run sockets
    report, folder = await asyncio.to_thread(_print_lookup, lookup, key)
    if suffix == ".3mf" and not report.three_mf:
        raise HTTPException(404, report.three_mf_note or "no 3MF for this design")
    path = folder / f"{key}_print{suffix}"
    if not path.is_file():
        raise HTTPException(404, f"no placed {suffix[1:].upper()} file for {key}")
    media = {".stl": "model/stl", ".3mf": "model/3mf"}[suffix]
    return FileResponse(path, media_type=media, filename=f"{key}_print{suffix}")


# print checks on a passed design's or a review's STL (api/print.py). These come before /reviews/{review_id}/{kind},
# which would otherwise take "print" as a kind.
@app.get("/designs/{design_id}/print")
async def design_print(design_id: str) -> dict:
    report, _ = await asyncio.to_thread(_print_lookup, print_api.design_report, design_id)
    return report.model_dump(mode="json")


@app.get("/designs/{design_id}/print.stl")
async def design_print_stl(design_id: str) -> FileResponse:
    return await _print_file(print_api.design_report, design_id, ".stl")


@app.get("/designs/{design_id}/print.3mf")
async def design_print_3mf(design_id: str) -> FileResponse:
    return await _print_file(print_api.design_report, design_id, ".3mf")


@app.get("/designs/{design_id}/print.md")
async def design_print_md(design_id: str) -> PlainTextResponse:
    # PRINT.md from the print report, the same text scripts/print_bundle.py writes into a bundle
    import importlib.util

    report, _ = await asyncio.to_thread(_print_lookup, print_api.design_report, design_id)
    spec = importlib.util.spec_from_file_location("print_bundle", ROOT / "scripts" / "print_bundle.py")
    bundle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bundle)
    text = bundle.print_md(report.model_dump(mode="json"))
    return PlainTextResponse(text, media_type="text/markdown", headers=_attachment(f"{design_id}_PRINT.md"))


@app.get("/reviews/{review_id}/print")
async def review_print(review_id: str) -> dict:
    report, _ = await asyncio.to_thread(_print_lookup, print_api.review_report, review_id)
    return report.model_dump(mode="json")


@app.get("/reviews/{review_id}/print.stl")
async def review_print_stl(review_id: str) -> FileResponse:
    return await _print_file(print_api.review_report, review_id, ".stl")


@app.get("/reviews/{review_id}/print.3mf")
async def review_print_3mf(review_id: str) -> FileResponse:
    return await _print_file(print_api.review_report, review_id, ".3mf")


def _step_in_pool(template: DesignTemplate, params: dict, twin: DeviceTwin, sheet: ConstraintSheet, path: Path) -> Path:
    from checks.geometry import export_step

    return review.shared_pool().submit(export_step, template, params, twin, sheet, str(path)).result(timeout=180)


async def _step_file(template: dict, params: dict, twin_id: str, sheet: dict, path: Path, name: str) -> FileResponse:
    if not path.is_file():
        try:
            tpl = DesignTemplate.model_validate(template)
            twin = load_twin(twin_id)
            await asyncio.to_thread(_step_in_pool, tpl, params, twin, ConstraintSheet.model_validate(sheet), path)
        except (OSError, ValueError) as e:
            raise HTTPException(422, f"No STEP file: the design doesn't build ({e})")
        except Exception as e:
            log.exception("STEP export for %s failed", name)
            raise HTTPException(500, f"The STEP export failed: {type(e).__name__}: {e}")
    return FileResponse(path, media_type="model/step", filename=name)


@app.get("/reviews/{review_id}/step")
async def review_step(review_id: str) -> FileResponse:
    # the review's best design as a STEP solid, for any CAD program
    path = review.file_path(review_id, ".json")
    if path is None or not path.is_file():
        raise HTTPException(404, "unknown review")
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not saved.get("best_template"):
        raise HTTPException(404, "no fix improved this design, so there is no fixed design to export")
    return await _step_file(saved["best_template"], {}, saved["twin_id"], saved["sheet"],
                            review.file_path(review_id, ".step"), f"{review_id}.step")


@app.get("/reviews/{review_id}/{kind}")
async def review_file(review_id: str, kind: Literal["stl", "png", "json"]) -> FileResponse:
    # the best patched design's mesh and render, and the saved result
    path = review.file_path(review_id, f".{kind}")
    if path is None or not path.is_file():
        raise HTTPException(404, f"no {kind} for this review")
    media = {"stl": "model/stl", "png": "image/png", "json": "application/json"}[kind]
    return FileResponse(path, media_type=media)


@app.post("/warmup")
async def warmup() -> dict:
    # loaded here so a broken agents/ or llm/ import can't stop the API from starting
    from api.warmup import warm
    from llm.client import LLMError

    try:
        return await warm()
    except LLMError as e:
        raise HTTPException(503, f"Couldn't warm up Qwen: {e}")


@app.get("/runs")
async def list_runs(limit: int = 10) -> list[dict]:
    # the latest runs for the UI's Recent runs list; running = the live run, or a replay still playing
    rows = store.list_runs(max(1, min(limit, 50)))
    for row in rows:
        held = ws.state(row["id"])
        row["status"] = "running" if row["id"] == live.current() or held == "running" else "finished"
    return rows


def _design_files(design_id: str) -> dict:
    files = store.design_files(design_id)
    if files is None:
        raise HTTPException(404, f"unknown design {design_id}: only designs a run has checked are saved")
    return files


def _attachment(name: str) -> dict:
    return {"Content-Disposition": f'attachment; filename="{name}"'}


def accuracy_of(twin: DeviceTwin) -> str:
    """placeholder, estimated or measured from the twin's name; "from_cad" for a twin made from someone's CAD file."""
    return "from_cad" if (user_twins_dir() / twin.id / "twin.json").is_file() else twin_accuracy(twin)


def imported_sheet(twin: DeviceTwin) -> ConstraintSheet:
    """The checks for an uploaded part reviewed without a fit task: holds the device steady with every port clear."""
    return ConstraintSheet(
        part_type="stand", device_id=twin.id, orientation={"tilt_deg": None, "face_up": "+Z"},
        open_ports=[p.id for p in twin.ports][:8], must_be_stable=True, objective="min_material",
        notes="review of an uploaded part",
    )


@app.get("/designs/{design_id}/step")
async def design_step(design_id: str) -> FileResponse:
    # the design as checked, as a STEP solid: the template built with the checked sample's values
    f = _design_files(design_id)
    if f["template"] is None or f["sheet"] is None:
        raise HTTPException(404, f"no template was saved for {design_id}")
    path = store.artifact_dir() / "step" / f"{design_id}.step"
    return await _step_file(f["template"], f["params"] or {}, f["device_id"], f["sheet"], path, f"{design_id}.step")


@app.get("/designs/{design_id}/report.json")
async def design_report_json(design_id: str) -> JSONResponse:
    # the design's check report with what it was checked against: params, device twin, run
    f = _design_files(design_id)
    try:
        twin = load_twin(f["device_id"])
        device = {"id": twin.id, "name": twin.name, "accuracy": accuracy_of(twin)}
    except (OSError, ValueError):
        device = {"id": f["device_id"], "name": None, "accuracy": None}
    body = {
        "design_id": f["design_id"], "run_id": f["run_id"], "run_started_at": f["started_at"],
        "run_source": f["source"], "request": f["request"], "designer_hint": f["hint"], "status": f["status"],
        "device": device, "params": f["params"], "report": f["report"],
    }
    return JSONResponse(body, headers=_attachment(f"{design_id}_report.json"))


@app.get("/designs/{design_id}/template.json")
async def design_template_json(design_id: str) -> JSONResponse:
    # the grammar JSON as checked: the checked sample's values become the defaults, so Review rebuilds this design
    f = _design_files(design_id)
    if f["template"] is None:
        raise HTTPException(404, f"no template was saved for {design_id}")
    template = f["template"]
    checked = f["params"] or {}
    for p in template.get("params", []):
        if p.get("name") in checked:
            p["default"] = min(max(checked[p["name"]], p["min"]), p["max"])
    return JSONResponse(template, headers=_attachment(f"{design_id}_template.json"))


@app.get("/designs/{design_id}/dims.csv")
async def design_dims_csv(design_id: str) -> PlainTextResponse:
    # every parameter's checked value and unit, then the part's size and the device's tilt from the report
    import csv
    import io

    f = _design_files(design_id)
    units = {p["name"]: p.get("unit", "mm") for p in (f["template"] or {}).get("params", [])}
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["name", "value", "unit"])
    for name, value in (f["params"] or {}).items():
        w.writerow([name, value, units.get(name, "mm")])
    report = f["report"] or {}
    for axis, value in zip("xyz", report.get("bbox_mm") or []):
        w.writerow([f"bbox_{axis}", value, "mm"])
    if report.get("tilt_deg") is not None:
        w.writerow(["tilt_deg", report["tilt_deg"], "deg"])
    return PlainTextResponse(out.getvalue(), media_type="text/csv", headers=_attachment(f"{design_id}_dims.csv"))


@app.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(404, "unknown run")
    # why a live run stopped early, if it did (the store still knows after a restart)
    run["run"]["error"] = live.errors.get(run_id) or run["run"]["stopped"]
    return run


@app.get("/designs/{design_id}/png")
async def design_png(design_id: str) -> FileResponse:
    path = store.find_png(design_id)
    if path is None:
        raise HTTPException(404, "no render for this design")
    return FileResponse(path, media_type="image/png")


@app.get("/designs/{design_id}/stl")
async def design_stl(design_id: str) -> FileResponse:
    path = store.find_stl(design_id)
    if path is None:
        raise HTTPException(404, "no STL for this design")
    return FileResponse(path, media_type="model/stl", filename=f"{design_id}.stl")


@app.get("/twins")
async def list_twins() -> list[dict]:
    twins = []
    for path in sorted(LIBRARY.glob("*.json")):
        try:
            twin = load_twin(path.stem)
        except (OSError, ValueError) as e:
            log.warning("skipping twin %s: %s", path.name, e)
            continue
        # accuracy: "placeholder", "estimated" or "measured", so the UI doesn't read it out of the name
        twins.append({**twin.model_dump(), "bbox_mm": twin.bbox_mm(), "accuracy": twin_accuracy(twin)})
    # then the twins people made from their own CAD files (POST /twins/from-import), accuracy "from_cad"
    twins += [imports_api.user_twin_entry(t) for t in imports_api.user_twins()]
    return twins


@app.get("/telemetry")
async def get_telemetry() -> dict:
    return telemetry.latest() or await telemetry.sample()


# the built UI, so the demo can run entirely on the GX10; API routes always win over it
if UI_DIST.is_dir():
    app.frontend("/", directory=UI_DIST)
