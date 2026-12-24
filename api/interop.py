"""Multi-CAD Interoperability & Information Loss Ledger API routes (`/interop/*`)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from interop.ir import build_ir_from_file
from interop.router import WorkflowIntent, detect_format, preflight_compatibility, recommend_route
from interop.validator import validate_fidelity

router = APIRouter(prefix="/interop", tags=["interop"])

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIRS = (ROOT / "docs" / "print", ROOT / "exports", ROOT / "grammar" / "examples")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class RouteRequest(BaseModel):
    source_app: str = Field(min_length=1, max_length=60)
    target_app: str = Field(min_length=1, max_length=60)
    intent: WorkflowIntent = "editing"
    target_dwg_version: str | None = None


class PreflightRequest(BaseModel):
    source_format: str = Field(min_length=1, max_length=40)
    target_format: str = Field(min_length=1, max_length=40)
    has_pmi: bool = False
    has_feature_history: bool = False
    has_assembly: bool = False


class CompareSamplesRequest(BaseModel):
    source_path: str = Field(min_length=1, max_length=260)
    converted_path: str = Field(min_length=1, max_length=260)
    bbox_tol_mm: float = Field(default=0.05, gt=0.0)


def _resolve_sample(rel: str) -> Path:
    candidate = (ROOT / rel).resolve()
    for base in SAMPLE_DIRS:
        try:
            candidate.relative_to(base.resolve())
            if candidate.is_file():
                return candidate
        except ValueError:
            continue
    raise HTTPException(400, "Path must point to an existing sample file under docs/print, exports, or grammar/examples")


@router.post("/route")
async def interop_route(body: RouteRequest) -> dict[str, Any]:
    return recommend_route(
        body.source_app,
        body.target_app,
        intent=body.intent,
        target_dwg_version=body.target_dwg_version,
    ).to_dict()


@router.post("/preflight")
async def interop_preflight(body: PreflightRequest) -> dict[str, Any]:
    return preflight_compatibility(
        body.source_format,
        body.target_format,
        has_pmi=body.has_pmi,
        has_feature_history=body.has_feature_history,
        has_assembly=body.has_assembly,
    )


@router.post("/inspect")
async def interop_inspect(file: UploadFile = File(...)) -> dict[str, Any]:
    suffix = Path(file.filename or "upload.bin").suffix.lower() or ".bin"
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB cap.")
    with tempfile.TemporaryDirectory(prefix="caliper_interop_") as tmp:
        out = Path(tmp) / f"input{suffix}"
        out.write_bytes(data)
        info = detect_format(out)
        ir = build_ir_from_file(out, format_info=info)
        info_dict = info.to_dict()
        info_dict["filename"] = Path(file.filename or out.name).name
        ir_dict = ir.to_dict()
        ir_dict["source_provenance"]["filename"] = info_dict["filename"]
        return {"format": info_dict, "ir": ir_dict}


@router.post("/compare-samples")
async def interop_compare_samples(body: CompareSamplesRequest) -> dict[str, Any]:
    src = _resolve_sample(body.source_path)
    dst = _resolve_sample(body.converted_path)
    ir_a = build_ir_from_file(src)
    ir_b = build_ir_from_file(dst)
    rep = validate_fidelity(ir_a, ir_b, bbox_tol_mm=body.bbox_tol_mm)
    return {"fidelity": rep.to_dict()}
