"""Bring your own CAD: upload a STEP, STL, 3MF or OBJ file, see its size, then use it as a device twin, a part to
review or a reference. Uploads are only ever read as geometry, in a worker process with a time limit."""

import asyncio
import json
import re
import secrets
import struct
import zipfile
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as PoolTimeout
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from twins.models import DeviceTwin, Face, Port, user_twins_dir
from twins.shapes import import_folder, imports_dir

router = APIRouter()

MAX_BYTES = 50 * 1024 * 1024
MAX_TRIANGLES = 2_000_000
# a 3MF is a zip: refuse one that unpacks past this, packs too tightly, or holds more files than a model needs
MAX_UNZIPPED = 400 * 1024 * 1024
MAX_RATIO = 150
MAX_ENTRIES = 2000
# reading a large STEP can take a while; past this the worker is stopped
READ_TIMEOUT_S = 180
SUFFIXES = (".step", ".stp", ".stl", ".3mf", ".obj")
FORMATS = "STEP (.step, .stp), STL, 3MF or OBJ"
UNITS = {"mm": 1.0, "cm": 10.0, "in": 25.4}
Units = Literal["mm", "cm", "in"]

_pool: ProcessPoolExecutor | None = None


def _workers() -> ProcessPoolExecutor:
    global _pool
    if _pool is None:
        from checks.pool import make_pool

        _pool = make_pool(2)
    return _pool


def _drop_workers() -> None:
    # a worker stuck in OpenCascade can't be cancelled: stop the whole pool, a new one starts on the next upload
    global _pool
    if _pool is not None:
        for proc in list(getattr(_pool, "_processes", {}).values()):
            proc.kill()
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None


async def _in_worker(fn, *args):
    fut = _workers().submit(fn, *args)
    try:
        return await asyncio.to_thread(fut.result, READ_TIMEOUT_S)
    except PoolTimeout:
        _drop_workers()
        raise HTTPException(422, f"Reading the file took over {READ_TIMEOUT_S // 60} minutes, so it was stopped.")
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(422, f"The file couldn't be read as geometry: {type(e).__name__}: {e}")


def _sniff(data: bytes, suffix: str) -> str | None:
    """Why the bytes don't look like the format their name says, or None when they do."""
    head = data[:4096]
    if suffix in (".step", ".stp"):
        return None if head.lstrip().startswith(b"ISO-10303-21") else "it doesn't start like a STEP file (ISO-10303-21)"
    if suffix == ".3mf":
        return None if head.startswith(b"PK\x03\x04") else "a 3MF file is a zip archive, and this isn't one"
    if suffix == ".stl":
        if len(data) >= 84:
            (n,) = struct.unpack_from("<I", data, 80)
            if len(data) == 84 + 50 * n:
                return None if n <= MAX_TRIANGLES else f"it has {n:,} triangles; the limit is {MAX_TRIANGLES:,}"
        if head.lstrip().lower().startswith(b"solid"):
            facets = data.count(b"facet normal")
            return None if facets <= MAX_TRIANGLES else f"it has {facets:,} triangles; the limit is {MAX_TRIANGLES:,}"
        return "it is neither a binary STL nor a text STL"
    if suffix == ".obj":
        if b"\x00" in head:
            return "an OBJ file is text, and this one has binary data in it"
        return None if re.search(rb"(^|\n)\s*v\s", head) or re.search(rb"(^|\n)\s*v\s", data[:1 << 20]) else "no vertices (v lines) near the start"
    return f"Caliper reads {FORMATS}"


def _zip_ok(data: bytes) -> str | None:
    """Why a 3MF zip is refused (a zip bomb, or too many files), or None."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            infos = z.infolist()
    except zipfile.BadZipFile as e:
        return f"the zip archive is broken: {e}"
    if len(infos) > MAX_ENTRIES:
        return f"the archive holds {len(infos)} files; a 3MF needs far fewer"
    total = sum(i.file_size for i in infos)
    packed = max(1, sum(i.compress_size for i in infos))
    if total > MAX_UNZIPPED or total / packed > MAX_RATIO:
        return f"it would unpack to {total / 1e6:.0f} MB from {packed / 1e6:.1f} MB, which looks like a zip bomb"
    return None


def _bbox(size: list[float]) -> dict:
    return {u: [round(v / f, 4 if u == "in" else 3) for v in size] for u, f in UNITS.items()}


def read_upload(folder: str, suffix: str, scale: float) -> dict:
    """In a worker: read original<suffix> in folder, scaled to mm and moved so its bottom center sits at the origin;
    write model.stl (to show), check.brep (to check) and, for a STEP, model.step. Returns what was measured."""
    import cadquery as cq
    import trimesh

    from twins.shapes import check_solid

    folder = Path(folder)
    original = folder / f"original{suffix}"
    if suffix in (".step", ".stp"):
        shapes = cq.importers.importStep(str(original)).vals()
        solids = [s for shape in shapes for s in shape.Solids()]
        if not solids:
            raise ValueError("there is no solid body in this STEP file, only surfaces or curves")
        shape = solids[0] if len(solids) == 1 else solids[0].fuse(*solids[1:]).clean()
        if scale != 1:
            shape = shape.scale(scale)
        bb = shape.BoundingBox()
        shape = shape.translate(cq.Vector(-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin))
        shape.exportBrep(str(folder / "check.brep"))
        cq.exporters.export(shape, str(folder / "model.step"))
        cq.exporters.export(shape, str(folder / "model.stl"), tolerance=0.05, angularTolerance=0.1)
        shown = trimesh.load(str(folder / "model.stl"), force="mesh")
        bb = shape.BoundingBox()
        return {
            "kind": "solid", "bodies": len(solids), "watertight": True, "triangles": int(len(shown.faces)),
            "size_mm": [bb.xlen, bb.ylen, bb.zlen], "check_note": "", "volume_mm3": shape.Volume(),
        }

    data = original.read_bytes()
    mesh = trimesh.load(BytesIO(data), file_type=suffix[1:], force="mesh", process=True)
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError("there are no triangles in this file")
    if len(mesh.faces) > MAX_TRIANGLES:
        raise ValueError(f"it has {len(mesh.faces):,} triangles; the limit is {MAX_TRIANGLES:,}")
    mesh.merge_vertices()
    trimesh.repair.fix_normals(mesh)
    if scale != 1:
        mesh.apply_scale(scale)
    lo, hi = mesh.bounds
    mesh.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    mesh.export(str(folder / "model.stl"))
    solid, note = check_solid(mesh)
    solid.exportBrep(str(folder / "check.brep"))
    return {
        "kind": "mesh", "bodies": len(mesh.split(only_watertight=False)), "watertight": bool(mesh.is_watertight),
        "triangles": int(len(mesh.faces)), "size_mm": [float(v) for v in mesh.extents], "check_note": note,
        "volume_mm3": float(solid.Volume()),
    }


def _meta_path(import_id: str) -> Path:
    try:
        return import_folder(import_id) / "meta.json"
    except ValueError:
        raise HTTPException(404, f"unknown import {import_id!r}")


def _meta(import_id: str) -> dict:
    path = _meta_path(import_id)
    if not path.is_file():
        raise HTTPException(404, f"unknown import {import_id!r}: upload the file again")
    return json.loads(path.read_text(encoding="utf-8"))


def _answer(meta: dict) -> dict:
    return {
        **meta,
        "bbox_mm": meta["size_mm"],
        "bbox": _bbox(meta["size_mm"]),
        "stl_url": f"/imports/{meta['id']}/stl",
        "step_url": f"/imports/{meta['id']}/step" if meta["kind"] == "solid" else None,
    }


async def _read(meta: dict, units: str) -> dict:
    folder = import_folder(meta["id"])
    measured = await _in_worker(read_upload, str(folder), meta["suffix"], UNITS[units])
    meta.update(measured)
    # a STEP file says its own units (OpenCascade reads them as mm); a mesh has none, so mm is assumed
    meta["units_assumed"] = units if meta["kind"] == "mesh" or units != "mm" else "mm (from the STEP file)"
    meta["units"] = units
    (folder / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return _answer(meta)


@router.post("/imports")
async def upload(request: Request, file: UploadFile = File(...), units: Units = Form("mm")) -> dict:
    name = Path(file.filename or "").name
    suffix = Path(name).suffix.lower()
    if suffix not in SUFFIXES:
        raise HTTPException(415, f"Caliper reads {FORMATS} files, not {suffix or 'files without an extension'}.")
    declared = int(request.headers.get("content-length") or 0)
    if declared > MAX_BYTES + 1024 * 1024:
        raise HTTPException(413, f"The file is over {MAX_BYTES // 2**20} MB.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"The file is over {MAX_BYTES // 2**20} MB.")
    why = _sniff(data, suffix) or (_zip_ok(data) if suffix == ".3mf" else None)
    if why:
        raise HTTPException(415, f"{name} can't be read: {why}.")
    import_id = f"imp_{secrets.token_hex(6)}"
    folder = import_folder(import_id)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / f"original{suffix}").write_bytes(data)
    meta = {
        "id": import_id, "name": re.sub(r"[^\w .()-]", "_", name)[:120], "suffix": suffix, "bytes": len(data),
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return await _read(meta, units)


@router.get("/imports/{import_id}")
async def get_import(import_id: str) -> dict:
    return _answer(_meta(import_id))


class UnitsRequest(BaseModel):
    units: Units


@router.post("/imports/{import_id}/units")
async def set_units(import_id: str, body: UnitsRequest) -> dict:
    # re-read the original at another scale: a mesh made in inches shows 25.4 times too small as mm
    return await _read(_meta(import_id), body.units)


@router.get("/imports/{import_id}/stl")
async def import_stl(import_id: str) -> FileResponse:
    meta = _meta(import_id)
    return FileResponse(import_folder(import_id) / "model.stl", media_type="model/stl", filename=f"{import_id}.stl",
                        headers={"X-Caliper-Name": meta["name"].encode("ascii", "replace").decode()})


@router.get("/imports/{import_id}/step")
async def import_step(import_id: str) -> FileResponse:
    _meta(import_id)
    path = import_folder(import_id) / "model.step"
    if not path.is_file():
        raise HTTPException(404, "a mesh upload has no STEP of its own; designs and reviews made from it do")
    return FileResponse(path, media_type="model/step", filename=f"{import_id}.step")


# the twin frame for each face that can rest on the desk: the turn (world X, then Y) that points it down
DOWN_TURNS: dict[str, tuple[float, float]] = {
    "-Z": (0, 0), "+Z": (180, 0), "-Y": (90, 0), "+Y": (-90, 0), "-X": (0, -90), "+X": (0, 90),
}


def make_twin(source: str, target: str, down_face: str) -> dict:
    """In a worker: turn an import so down_face rests on the desk, put it in the twin frame (bottom center at the
    origin) and write body.brep (checked) and body.stl (shown) into target. Returns the body's size in mm."""
    import cadquery as cq
    import numpy as np
    import trimesh

    from twins.shapes import load_shape

    src, dst = Path(source), Path(target)
    rx, ry = DOWN_TURNS[down_face]
    shape = load_shape(src / "check.brep")
    shown = trimesh.load(str(src / "model.stl"), force="mesh")
    for axis, deg in ((cq.Vector(1, 0, 0), rx), (cq.Vector(0, 1, 0), ry)):
        if deg:
            shape = shape.rotate(cq.Vector(0, 0, 0), axis, deg)
            shown.apply_transform(trimesh.transformations.rotation_matrix(np.radians(deg), [axis.x, axis.y, axis.z]))
    bb = shape.BoundingBox()
    move = [-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin]
    shape = shape.translate(cq.Vector(*move))
    shown.apply_translation(move)
    dst.mkdir(parents=True, exist_ok=True)
    shape.exportBrep(str(dst / "body.brep"))
    shown.export(str(dst / "body.stl"))
    return {"size_mm": [bb.xlen, bb.ylen, bb.zlen]}


class TwinFromImport(BaseModel):
    import_id: str
    name: str = Field(min_length=1, max_length=60)
    # the face of the upload (as uploaded) that rests on the desk
    down_face: Face = "-Z"
    # in the twin frame after the turn (X width, Y front to back, Z up)
    ports: list[Port] = Field(default_factory=list, max_length=8)
    mass_g: float | None = Field(None, gt=0, le=50_000)


def _twin_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:18] or "device"
    return f"cad_{slug}_{secrets.token_hex(2)}"


def user_twin_entry(twin: DeviceTwin) -> dict:
    """A twin made from a CAD file as GET /twins lists it: no server paths, a link to its mesh, what was approximated."""
    meta_path = user_twins_dir() / twin.id / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    data = twin.model_dump()
    for p in data["body"]:
        if p.get("file"):
            p["file"] = Path(p["file"]).name
    return {
        **data, "bbox_mm": twin.bbox_mm(), "accuracy": "from_cad", "shape_note": meta.get("check_note", ""),
        "stl_url": f"/twins/{twin.id}/stl", "source": meta.get("source_name"),
    }


@router.post("/twins/from-import")
async def twin_from_import(body: TwinFromImport) -> dict:
    meta = _meta(body.import_id)
    twin_id = _twin_id(body.name)
    folder = user_twins_dir() / twin_id
    made = await _in_worker(make_twin, str(import_folder(body.import_id)), str(folder), body.down_face)
    x, y, z = made["size_mm"]
    try:
        twin = DeviceTwin.model_validate({
            "id": twin_id, "name": body.name, "mass_g": body.mass_g,
            "body": [{"shape": "mesh", "file": "body.brep", "size": [x, y, z], "at": [0, 0, z / 2]}],
            "ports": [p.model_dump() for p in body.ports], "support_face": "-Z",
        })
    except ValueError as e:
        raise HTTPException(422, f"That twin isn't valid: {e}")
    (folder / "twin.json").write_text(twin.model_dump_json(indent=1), encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps({
        "source_import": body.import_id, "source_name": meta["name"], "down_face": body.down_face,
        "check_note": meta.get("check_note", ""), "created": datetime.now(UTC).isoformat(timespec="seconds"),
    }, indent=1), encoding="utf-8")
    from twins.models import load_twin

    return user_twin_entry(load_twin(twin_id))


@router.get("/twins/{twin_id}/stl")
async def twin_stl(twin_id: str) -> FileResponse:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", twin_id) or not (user_twins_dir() / twin_id / "body.stl").is_file():
        raise HTTPException(404, f"no mesh for twin {twin_id!r}: only twins made from a CAD file have one")
    return FileResponse(user_twins_dir() / twin_id / "body.stl", media_type="model/stl", filename=f"{twin_id}.stl")


def user_twins() -> list[DeviceTwin]:
    from twins.models import load_twin

    out = []
    root = user_twins_dir()
    for path in sorted(root.glob("*/twin.json")) if root.is_dir() else []:
        try:
            out.append(load_twin(path.parent.name))
        except (OSError, ValueError):
            continue
    return out


__all__ = ["router", "imports_dir", "read_upload", "make_twin", "user_twins", "user_twin_entry"]
