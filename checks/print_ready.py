"""Print-ready checks on an exported STL: one closed body that fits the bed, sits flat and needs no supports."""

# trimesh + numpy only (no CadQuery), so this is safe and cheap to run in a pool worker
from pathlib import Path
from typing import Literal

import numpy as np
import trimesh
from pydantic import BaseModel

from checks.printability import overhang_fraction
from checks.report import CheckReport
from twins.accuracy import Accuracy, twin_accuracy
from twins.models import NO_DEVICE, ConstraintSheet, DeviceTwin

# g/cm3. PLA datasheets give 1.24 (e.g. Prusament PLA's), the same figure checks/stability.py uses for grams_est
DENSITY_G_CM3 = {"PLA": 1.24}
# free room on each side of the bed in X and Y; the height may use the full build height
BED_MARGIN_MM = 5.0
# a face lies on the bed when its normal points straight down and all its corners are this close to z = 0
BED_NZ = -0.99
BED_GAP_MM = 0.05
# our rule of thumb for a first layer that stays stuck while the part prints (not from a datasheet)
MIN_BED_CONTACT_MM2 = 200.0
# how close the mesh's grams must be to the checker's grams_est to call them the same part
GRAMS_AGREE_FRAC = 0.05


class PrintReport(BaseModel):
    """Whether one STL can go to the printer as it is, with the numbers behind each answer."""

    stl: str
    design_id: str | None = None
    # the sheet's part_type ("stand", "mount"...), when the sheet is known
    part_type: str | None = None
    material: str
    density_g_cm3: float
    watertight: bool
    # closed, consistently wound and with a positive volume (trimesh is_volume)
    is_volume: bool
    # edges with only one face: 0 for a closed mesh
    open_edges: int
    bodies: int
    faces: int
    degenerate_faces: int
    volume_mm3: float
    grams: float
    # the checker's own estimate for the same design (CheckReport.grams_est), when known
    grams_est: float | None = None
    grams_agree: bool | None = None
    # after placement: lowest point at z = 0, the XY box centered on the origin, never rotated
    bbox_mm: list[float]
    moved_mm: list[float]
    bed_mm: list[float]
    bed_margin_mm: float
    fits_bed: bool
    bed_contact_mm2: float
    min_bed_contact_mm2: float
    bed_contact_ok: bool
    overhang_frac: float
    max_overhang_frac: float
    # what run_checks measured on the B-rep's own tessellation, when known
    overhang_frac_check: float | None = None
    needs_supports: bool
    # "sheet" when bed and overhang limits came from the design's ConstraintSheet, else the sheet's defaults
    limits_from: Literal["sheet", "defaults"]
    # where the sheet came from, e.g. "run run_ab12cd34" or "fit task 01_zenscreen_stand"
    sheet_from: str | None = None
    print_ready: bool
    # one sentence per failed item, with its numbers
    reasons: list[str] = []
    # True for a part that fits no device (sheet.device_id "none"): the twin fields below are None because
    # there is no twin, not because nobody knows which one it was
    no_device: bool = False
    twin_id: str | None = None
    twin_name: str | None = None
    # None when nobody knows which twin the design was made for
    placeholder_twin: bool | None = None
    # "placeholder", "estimated" (real body size, guessed port position) or "measured"; None like placeholder_twin
    twin_accuracy: Accuracy | None = None
    # the twin's file changed after this STL was made, so the design may fit an older twin
    twin_newer_than_design: bool | None = None
    three_mf: bool = False
    three_mf_note: str | None = None
    # filled in by scripts/print_bundle.py from the G-code's own comments; never estimated here
    slicer: Literal["sliced", "failed", "not sliced"] = "not sliced"
    slicer_time: str | None = None
    slicer_grams: float | None = None
    slicer_version: str | None = None
    slicer_error: str | None = None
    slicer_settings: dict[str, str] | None = None


def load(stl_path: str | Path) -> trimesh.Trimesh:
    # process=True merges the STL's repeated corners, so faces share edges and watertightness can be judged
    mesh = trimesh.load(str(stl_path), file_type="stl", force="mesh")
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError(f"{stl_path} has no triangles")
    return mesh


def place(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, list[float]]:
    """The mesh moved so its lowest point is at z = 0 and its XY box is centered on the origin (no rotation)."""
    lo, hi = mesh.bounds
    shift = np.array([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    out = mesh.copy()
    out.apply_translation(shift)
    # + 0.0 turns -0.0 into 0.0
    return out, [round(float(v), 4) + 0.0 for v in shift]


def bed_contact_mm2(mesh: trimesh.Trimesh) -> float:
    """Area of the faces that lie flat on z = 0, facing down: the first layer's footprint."""
    flat = mesh.face_normals[:, 2] < BED_NZ
    low = mesh.triangles[:, :, 2].max(axis=1) <= BED_GAP_MM
    return float(mesh.area_faces[flat & low].sum())


def open_edges(mesh: trimesh.Trimesh) -> int:
    return len(trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1))


def body_count(mesh: trimesh.Trimesh) -> int:
    """Separate pieces: groups of faces joined by shared edges (not mesh.split, which needs networkx for open meshes)."""
    groups = trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces)))
    return len(groups)


def _limits(sheet: ConstraintSheet | None) -> tuple[list[float], float, str]:
    if sheet is not None:
        return [float(v) for v in sheet.bed_mm], float(sheet.max_overhang_frac), "sheet"
    fields = ConstraintSheet.model_fields
    return [float(v) for v in fields["bed_mm"].default], float(fields["max_overhang_frac"].default), "defaults"


def _mm(values) -> str:
    return " x ".join(f"{v:.1f}" for v in values)


def check_placed(
    mesh: trimesh.Trimesh,
    moved: list[float],
    sheet: ConstraintSheet | None = None,
    material: str = "PLA",
    *,
    name: str = "part.stl",
    design_id: str | None = None,
    sheet_from: str | None = None,
    grams_est: float | None = None,
    overhang_frac_check: float | None = None,
    twin: DeviceTwin | None = None,
) -> PrintReport:
    """The checks on a mesh place() has already moved onto the bed; grams_est and overhang_frac_check are the
    checker's own numbers for the same design, shown next to the mesh's."""
    if material not in DENSITY_G_CM3:
        raise ValueError(f"unknown material {material!r}; known: {', '.join(DENSITY_G_CM3)}")
    density = DENSITY_G_CM3[material]
    bed, max_overhang, limits_from = _limits(sheet)

    watertight = bool(mesh.is_watertight)
    is_volume = bool(mesh.is_volume)
    edges = open_edges(mesh)
    bodies = body_count(mesh)
    volume = abs(float(mesh.volume))
    grams = volume / 1000 * density
    agree =abs(grams - grams_est) <= GRAMS_AGREE_FRAC * grams_est if grams_est else None

    size = [float(v) for v in mesh.extents]
    room = [bed[0] - 2 * BED_MARGIN_MM, bed[1] - 2 * BED_MARGIN_MM, bed[2]]
    fits = all(s <= r + 1e-6 for s, r in zip(size, room))
    contact = bed_contact_mm2(mesh)
    contact_ok = contact >= MIN_BED_CONTACT_MM2
    # the same function and limit as run_checks' printable check, on the placed mesh
    overhang = overhang_fraction(np.asarray(mesh.vertices), np.asarray(mesh.faces))
    supports = overhang > max_overhang

    reasons = []
    if not watertight:
        reasons.append(f"The mesh isn't closed: {edges} edges belong to only one face.")
    elif not is_volume:
        reasons.append("The mesh is closed but isn't a clean solid: its faces don't all wind the same way.")
    if bodies != 1:
        reasons.append(f"It is {bodies} separate pieces, not one.")
    if not fits:
        reasons.append(
            f"It is {_mm(size)} mm, but the {_mm(bed)} mm bed leaves {_mm(room)} mm "
            f"after a {BED_MARGIN_MM:g} mm margin on each side."
        )
    if not contact_ok:
        reasons.append(
            f"Only {contact:.0f} mm2 lies flat on the bed; the first layer needs at least {MIN_BED_CONTACT_MM2:.0f} mm2."
        )
    if supports:
        reasons.append(
            f"{overhang:.1%} of the surface overhangs more than 45 degrees, over the {max_overhang:.0%} limit, "
            f"so it needs supports."
        )

    return PrintReport(
        stl=name,
        design_id=design_id,
        part_type=sheet.part_type if sheet is not None else None,
        material=material,
        density_g_cm3=density,
        watertight=watertight,
        is_volume=is_volume,
        open_edges=edges,
        bodies=bodies,
        faces=len(mesh.faces),
        degenerate_faces=int((mesh.area_faces <= 1e-12).sum()),
        volume_mm3=round(volume, 1),
        grams=round(grams, 1),
        grams_est=round(grams_est, 1) if grams_est is not None else None,
        grams_agree=agree,
        bbox_mm=[round(v, 2) for v in size],
        moved_mm=moved,
        bed_mm=bed,
        bed_margin_mm=BED_MARGIN_MM,
        fits_bed=fits,
        bed_contact_mm2=round(contact, 1),
        min_bed_contact_mm2=MIN_BED_CONTACT_MM2,
        bed_contact_ok=contact_ok,
        overhang_frac=round(overhang, 4),
        max_overhang_frac=max_overhang,
        overhang_frac_check=overhang_frac_check,
        needs_supports=supports,
        limits_from=limits_from,
        sheet_from=sheet_from if sheet is not None else None,
        print_ready=watertight and is_volume and bodies == 1 and fits and contact_ok and not supports,
        reasons=reasons,
        no_device=twin is None and sheet is not None and sheet.device_id == NO_DEVICE,
        twin_id=twin.id if twin is not None else None,
        twin_name=twin.name if twin is not None else None,
        placeholder_twin=twin_accuracy(twin) == "placeholder" if twin is not None else None,
        twin_accuracy=twin_accuracy(twin) if twin is not None else None,
    )


def print_report(
    stl_path: str | Path,
    sheet: ConstraintSheet | None = None,
    material: str = "PLA",
    *,
    report: CheckReport | None = None,
    twin: DeviceTwin | None = None,
    design_id: str | None = None,
    sheet_from: str | None = None,
) -> PrintReport:
    """Load an STL, place it on the bed the way a slicer would (never rotated) and check it for printing."""
    mesh, moved = place(load(stl_path))
    return check_placed(
        mesh, moved, sheet, material, name=Path(stl_path).name, design_id=design_id, sheet_from=sheet_from,
        grams_est=report.grams_est if report is not None else None,
        overhang_frac_check=report.overhang_frac if report is not None else None, twin=twin,
    )


def twin_newer(stl_path: str | Path, twin: DeviceTwin | None) -> bool | None:
    """True when the twin's library file was written after the STL, so the STL may have been made for an older twin."""
    if twin is None:
        return None
    from twins.models import LIBRARY

    twin_file = LIBRARY / f"{twin.id}.json"
    if not twin_file.is_file():
        return None
    return twin_file.stat().st_mtime > Path(stl_path).stat().st_mtime


def write_placed(mesh: trimesh.Trimesh, folder: str | Path, stem: str = "part") -> tuple[Path, Path | None, str | None]:
    """The placed mesh as <stem>.stl, and as <stem>.3mf when this machine's trimesh can write one."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stl = folder / f"{stem}.stl"
    mesh.export(str(stl), file_type="stl")
    three_mf = folder / f"{stem}.3mf"
    try:
        data = mesh.export(file_type="3mf")
    except Exception as e:
        # e.g. trimesh's 3MF writer needs networkx, which isn't installed everywhere
        return stl, None, f"3MF not written: trimesh couldn't export it here ({type(e).__name__}: {e})"
    three_mf.write_bytes(data)
    return stl, three_mf, None
