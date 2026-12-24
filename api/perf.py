"""Adaptive CAD Performance Platform API routes.

Mounts under /perf:
- GET  /perf/health   -> Runtime health & memory pressure snapshot (stdlib + optional psutil)
- GET  /perf/samples  -> Repo-bundled sample CAD files safe for read-only profiling
- POST /perf/analyze  -> Profile an uploaded CAD file or repo sample (never modifies source)
- POST /perf/lod      -> Compute Task-Aware viewport-only LOD assignments
- POST /perf/dag      -> Analyze a Caliper DesignTemplate dependency DAG + single-param edit simulation
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from perf.dag import analyze_template_dag, build_template_dag
from perf.native import native_capabilities
from perf.optimizer import (
    SceneComponent,
    assess_runtime_health,
    assign_task_aware_lod,
    build_optimization_plan,
)
from perf.profiler import analyze_file

router = APIRouter(prefix="/perf", tags=["perf"])

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIRS = (ROOT / "docs" / "print", ROOT / "exports", ROOT / "grammar" / "examples")
ALLOWED_SUFFIXES = {".stl", ".obj", ".3mf", ".step", ".stp", ".dxf", ".dwg", ".json"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class AnalyzeSampleRequest(BaseModel):
    sample_path: str = Field(min_length=1, max_length=260)


class LodItemInput(BaseModel):
    component_id: str = Field(min_length=1, max_length=120)
    triangles: int = Field(ge=0)
    camera_distance: float = Field(default=100.0, ge=0.0)
    is_selected: bool = False
    is_mating_surface: bool = False
    is_related_assembly: bool = False
    is_visible: bool = True


class LodRequest(BaseModel):
    components: list[LodItemInput] = Field(min_length=1, max_length=50_000)
    near_dist: float = Field(default=200.0, gt=0.0)
    far_dist: float = Field(default=1500.0, gt=0.0)


class DagRequest(BaseModel):
    template: dict[str, Any]
    edit_param: str | None = None
    edit_value: float | str | None = None


def _resolve_safe_sample(rel: str) -> Path:
    candidate = (ROOT / rel).resolve()
    allowed = False
    for base in SAMPLE_DIRS:
        try:
            candidate.relative_to(base.resolve())
            allowed = True
            break
        except ValueError:
            continue
    if not allowed or not candidate.is_file() or candidate.suffix.lower() not in ALLOWED_SUFFIXES:
        raise HTTPException(400, "sample_path must refer to an allowed CAD file under docs/print, exports, or grammar/examples")
    return candidate


@router.get("/health")
async def perf_health() -> dict[str, Any]:
    ram_pct: float | None = None
    try:
        import psutil  # type: ignore

        ram_pct = float(psutil.virtual_memory().percent)
    except Exception:
        pass
    out = assess_runtime_health(ram_percent=ram_pct)
    out["native"] = native_capabilities()
    return out


@router.get("/samples")
async def perf_samples() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for base in SAMPLE_DIRS:
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix.lower() in ALLOWED_SUFFIXES:
                items.append(
                    {
                        "path": p.relative_to(ROOT).as_posix(),
                        "name": p.name,
                        "size_bytes": p.stat().st_size,
                        "suffix": p.suffix.lower(),
                    }
                )
    return {"samples": items}


@router.post("/analyze-sample")
async def perf_analyze_sample(body: AnalyzeSampleRequest) -> dict[str, Any]:
    target = _resolve_safe_sample(body.sample_path)
    try:
        rep = analyze_file(target)
        plan = [a.to_dict() for a in build_optimization_plan(rep)]
        return {"report": rep.to_dict(), "plan": plan}
    except Exception as e:
        raise HTTPException(422, f"Could not analyze sample: {type(e).__name__}: {e}")


@router.post("/analyze")
async def perf_analyze_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(400, f"Unsupported file format {suffix!r}. Allowed: {', '.join(sorted(ALLOWED_SUFFIXES))}")

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload cap.")

    with tempfile.TemporaryDirectory(prefix="caliper_perf_") as tmp:
        out = Path(tmp) / f"input{suffix}"
        out.write_bytes(data)
        try:
            rep = analyze_file(out)
            rep_dict = rep.to_dict()
            rep_dict["filename"] = Path(file.filename or out.name).name
            plan = [a.to_dict() for a in build_optimization_plan(rep)]
            return {"report": rep_dict, "plan": plan}
        except json.JSONDecodeError as e:
            raise HTTPException(422, f"Invalid JSON design template: {e}")
        except Exception as e:
            raise HTTPException(422, f"Could not profile file: {type(e).__name__}: {e}")


@router.post("/lod")
async def perf_lod(body: LodRequest) -> dict[str, Any]:
    comps = [SceneComponent(**c.model_dump()) for c in body.components]
    return assign_task_aware_lod(comps, near_dist=body.near_dist, far_dist=body.far_dist)


@router.post("/dag")
async def perf_dag(body: DagRequest) -> dict[str, Any]:
    stats = analyze_template_dag(body.template)
    dag = build_template_dag(body.template)
    initial = dag.evaluate_all()
    edit_report = None
    if body.edit_param is not None:
        dag.set_input(f"param:{body.edit_param}", body.edit_value)
        edit_report = dag.evaluate_all().to_dict()
    return {
        "stats": stats,
        "initial_build": initial.to_dict(),
        "incremental_edit": edit_report,
    }
