"""Prompt-to-CAD Studio API routes (`/studio/*`) backing the Stitch-inspired UI."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from cad_studio.floorplan import generate_bhk_floorplan
from cad_studio.tools import validate_geometry

router = APIRouter(prefix="/studio", tags=["studio"])


class FloorplanRequest(BaseModel):
    bhk: int = Field(default=3, ge=1, le=5)
    width_mm: float | None = None
    depth_mm: float | None = None
    title: str | None = None


@router.post("/generate")
async def studio_generate(body: FloorplanRequest) -> dict[str, Any]:
    doc, sched = generate_bhk_floorplan(
        bhk=body.bhk,
        width_mm=body.width_mm,
        depth_mm=body.depth_mm,
        title=body.title,
    )
    return {
        "summary": doc.summary(),
        "schedule": sched,
        "validation": validate_geometry(doc),
        "entities": doc.entities,
        "dxf": doc.to_dxf(),
    }


@router.post("/export-dxf", response_class=PlainTextResponse)
async def studio_export_dxf(body: FloorplanRequest) -> str:
    doc, _ = generate_bhk_floorplan(
        bhk=body.bhk,
        width_mm=body.width_mm,
        depth_mm=body.depth_mm,
        title=body.title,
    )
    return doc.to_dxf()
