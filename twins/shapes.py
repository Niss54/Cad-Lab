"""Real shapes from the CAD files people bring (api/imports.py): STEP solids and triangle meshes as OpenCascade solids."""

import functools
import re
from pathlib import Path

import numpy as np

from twins.models import ROOT, imports_dir

IMPORT_ID = re.compile(r"^imp_[0-9a-f]{12}$")
# a mesh with more triangles is simplified before it becomes a solid: OpenCascade booleans on a solid with tens of
# thousands of faces are too slow for a sweep
CHECK_TRIANGLES = 6000
REPAIRED = "repaired (holes filled)"
HULL = "approximate (convex hull)"

__all__ = ["ROOT", "IMPORT_ID", "import_folder", "import_check_file", "load_shape", "mesh_solid", "check_solid"]


def import_folder(import_id: str) -> Path:
    # the id is checked first so it can't point outside the imports folder
    if not IMPORT_ID.fullmatch(import_id):
        raise ValueError(f"not an import id: {import_id!r}")
    return imports_dir() / import_id


def import_check_file(import_id: str) -> Path:
    """The solid the checks use for an import: the STEP's own solid, or the mesh made solid."""
    path = import_folder(import_id) / "check.brep"
    if not path.is_file():
        raise ValueError(f"unknown import {import_id!r}: upload the file again (POST /imports)")
    return path


@functools.lru_cache(maxsize=16)
def _read(path: str, mtime_ns: int):
    import cadquery as cq

    return cq.Shape.importBrep(path)


def load_shape(path: str | Path):
    """The shape in a .brep file, read once per process; a copy, so callers can't change the cached one."""
    p = Path(path)
    return _read(str(p), p.stat().st_mtime_ns).copy()


def mesh_solid(vertices: np.ndarray, faces: np.ndarray):
    """A closed triangle mesh as an OpenCascade solid: a planar face per triangle, sewn into shells, flat
    neighbours merged. None when the faces don't close into a valid solid."""
    import cadquery as cq
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.gp import gp_Pnt
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Compound

    sewing = BRepBuilderAPI_Sewing(1e-6)
    pts = [gp_Pnt(*map(float, v)) for v in vertices]
    for a, b, c in faces:
        if a == b or b == c or a == c:
            continue
        poly = BRepBuilderAPI_MakePolygon(pts[a], pts[b], pts[c], True)
        if not poly.IsDone():
            continue
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True)
        if face.IsDone():
            sewing.Add(face.Face())
    sewing.Perform()
    solids = []
    explorer = TopExp_Explorer(sewing.SewedShape(), TopAbs_SHELL)
    while explorer.More():
        made = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(explorer.Current()))
        if made.IsDone():
            fix = ShapeFix_Solid(made.Solid())
            fix.Perform()
            solids.append(cq.Shape.cast(fix.Solid()))
        explorer.Next()
    if not solids:
        return None
    if len(solids) == 1:
        shape = solids[0]
    else:
        compound = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(compound)
        for s in solids:
            builder.Add(compound, s.wrapped)
        shape = cq.Shape.cast(compound)
    try:
        shape = shape.clean()
    except Exception:
        pass
    if not shape.isValid() or shape.Volume() <= 0:
        return None
    return shape


def _simplify(mesh, faces: int):
    import trimesh

    try:
        import fast_simplification
    except ImportError:
        return None
    points, tris = fast_simplification.simplify(
        np.asarray(mesh.vertices, dtype=np.float32), np.asarray(mesh.faces, dtype=np.int64), 1 - faces / len(mesh.faces)
    )
    out = trimesh.Trimesh(points, tris, process=True)
    trimesh.repair.fix_normals(out)
    return out if out.is_watertight else None


def check_solid(mesh) -> tuple[object, str]:
    """The solid the checks use for a trimesh mesh, and what was done to get it ("" when it is the mesh as is):
    holes filled, simplified, or its convex hull when nothing else closes."""
    import trimesh

    notes = []
    if not mesh.is_watertight:
        fixed = mesh.copy()
        trimesh.repair.fill_holes(fixed)
        trimesh.repair.fix_normals(fixed)
        if fixed.is_watertight:
            mesh = fixed
            notes.append(REPAIRED)
        else:
            mesh = mesh.convex_hull
            notes.append(HULL)
    if len(mesh.faces) > CHECK_TRIANGLES:
        small = _simplify(mesh, CHECK_TRIANGLES)
        if small is not None:
            notes.append(f"simplified from {len(mesh.faces)} to {len(small.faces)} triangles")
            mesh = small
        elif HULL not in notes:
            mesh = mesh.convex_hull
            notes.append(HULL)
    solid = mesh_solid(mesh.vertices, mesh.faces)
    if solid is None and HULL not in notes:
        hull = mesh.convex_hull
        solid = mesh_solid(hull.vertices, hull.faces)
        notes.append(HULL)
    if solid is None:
        raise ValueError("this mesh can't be made into a solid, not even its convex hull")
    return solid, "; ".join(notes)
