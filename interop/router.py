"""Format/version detector, Adaptive Format Router, and Loss-Aware Preflight Analyzer.

Explicitly encodes engineering reality (zero overclaims):
- Same-kernel native transmit formats (e.g., Parasolid XT across SOLIDWORKS/NX/Onshape) are strong
  for B-Rep fidelity, but schema version and translator implementation still matter.
- STEP AP242 is the preferred cross-kernel mechanical exchange format, but does NOT guarantee
  parametric feature history or application-specific constraints/mates.
- IGES remains useful for legacy surface-only exchange even though STEP is preferred for solids.
- DWG/DXF target version depends on the destination application version (AC1032 spans AutoCAD 2018-2027).
- openNURBS is a 3DM read/write toolkit, not a full solid-modeling kernel.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

WorkflowIntent = Literal["viewing", "editing", "manufacturing", "archival"]
CompatStatus = Literal["preserved", "partial", "lost", "unverified", "not_applicable"]

DWG_VERSIONS = {
    b"AC1015": ("R2000", "AutoCAD 2000-2002"),
    b"AC1018": ("R2004", "AutoCAD 2004-2006"),
    b"AC1021": ("R2007", "AutoCAD 2007-2009"),
    b"AC1024": ("R2010", "AutoCAD 2010-2012"),
    b"AC1027": ("R2013", "AutoCAD 2013-2017"),
    b"AC1032": ("R2018", "AutoCAD 2018-2027"),
}

DXF_VERSIONS = {
    "AC1009": "R12",
    "AC1015": "R2000",
    "AC1018": "R2004",
    "AC1021": "R2007",
    "AC1024": "R2010",
    "AC1027": "R2013",
    "AC1032": "R2018+",
}

NATIVE_FORMATS: dict[str, dict[str, str]] = {
    ".sldprt": {"app": "solidworks", "family": "parasolid", "note": "Proprietary SOLIDWORKS part; requires licensed SDK or vendor API for native read."},
    ".sldasm": {"app": "solidworks", "family": "parasolid", "note": "Proprietary SOLIDWORKS assembly; requires licensed SDK or vendor API for native read."},
    ".prt": {"app": "nx_or_creo", "family": "parasolid_or_granite", "note": "Ambiguous extension used by both Siemens NX (Parasolid) and PTC Creo (Granite)."},
    ".catpart": {"app": "catia", "family": "cgm", "note": "Proprietary CATIA V5/3DEXPERIENCE part; requires licensed SDK."},
    ".catproduct": {"app": "catia", "family": "cgm", "note": "Proprietary CATIA assembly; requires licensed SDK."},
    ".ipt": {"app": "inventor", "family": "asm", "note": "Proprietary Autodesk Inventor part (ASM); requires licensed SDK or AnyCAD."},
    ".iam": {"app": "inventor", "family": "asm", "note": "Proprietary Autodesk Inventor assembly (ASM); requires licensed SDK or AnyCAD."},
    ".3dm": {"app": "rhino", "family": "opennurbs_3dm", "note": "Rhino 3DM file format (openNURBS is a 3DM read/write toolkit, not a full solid kernel)."},
}

APP_KERNEL_FAMILY: dict[str, str] = {
    "solidworks": "parasolid",
    "nx": "parasolid",
    "solid_edge": "parasolid",
    "onshape": "parasolid",
    "creo": "granite",
    "catia": "cgm",
    "inventor": "asm",
    "fusion": "asm",
    "autocad": "dwg_asm",
    "freecad": "occt",
    "caliper": "occt",
    "rhino": "opennurbs_3dm",
}

_STEP_SCHEMA_RE = re.compile(rb"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.IGNORECASE)
_STEP_DESC_RE = re.compile(rb"FILE_DESCRIPTION\s*\(\s*\(\s*'([^']*)'", re.IGNORECASE)
_DXF_VER_RE = re.compile(r"\$ACADVER\s*\r?\n\s*1\s*\r?\n\s*(AC\d{4})")


@dataclass
class FormatInfo:
    filename: str
    extension: str
    format_id: str
    schema_version: str
    category: Literal["brep_neutral", "kernel_transmit", "mesh", "drawing_2d", "parametric_json", "native_proprietary", "unknown"]
    adapter: str
    requires_commercial_sdk: bool
    detected_app_hint: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_format(path: str | Path) -> FormatInfo:
    """Inspect a CAD file's header/extension read-only and identify format, schema version, and adapter."""
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    ext = p.suffix.lower()
    head = p.read_bytes()[:65536]
    notes: list[str] = []

    if ext in (".step", ".stp"):
        schema = "unknown"
        m = _STEP_SCHEMA_RE.search(head)
        if m:
            raw = m.group(1).decode("ascii", errors="ignore").upper()
            if "AP242" in raw or "MANAGED_MODEL_BASED_3D_ENGINEERING" in raw:
                schema = "AP242"
            elif "AUTOMOTIVE_DESIGN" in raw or "AP214" in raw:
                schema = "AP214"
            elif "CONFIG_CONTROL_DESIGN" in raw or "AP203" in raw:
                schema = "AP203"
            else:
                schema = raw
        if not head.lstrip().startswith(b"ISO-10303-21"):
            notes.append("Extension is STEP but header does not start with ISO-10303-21.")
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id="step",
            schema_version=schema,
            category="brep_neutral",
            adapter="occt_step_xde",
            requires_commercial_sdk=False,
            notes=notes,
        )

    if ext in (".iges", ".igs"):
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id="iges",
            schema_version="IGES 5.3",
            category="brep_neutral",
            adapter="occt_iges",
            requires_commercial_sdk=False,
            notes=["Prefer STEP AP242 for new solid exchanges; IGES remains useful for legacy surface data."],
        )

    if ext in (".x_t", ".x_b"):
        ver = "text" if ext == ".x_t" else "binary"
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id="parasolid_xt",
            schema_version=ver,
            category="kernel_transmit",
            adapter="parasolid_xt_adapter",
            requires_commercial_sdk=True,
            notes=["Strong for same-kernel exchange, subject to Parasolid schema version compatibility."],
        )

    if ext == ".dwg":
        magic = head[:6]
        if magic in DWG_VERSIONS:
            short, span = DWG_VERSIONS[magic]
            schema = f"{short} ({span})"
        else:
            schema = f"unknown ({magic.decode('ascii', errors='replace')})"
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id="dwg",
            schema_version=schema,
            category="drawing_2d",
            adapter="autocad_accoreconsole_or_oda",
            requires_commercial_sdk=True,
            detected_app_hint="autocad",
            notes=["Target-version compatibility matters: older AutoCAD releases cannot open newer DWG schemas."],
        )

    if ext == ".dxf":
        text = head.decode("utf-8", errors="ignore")
        m = _DXF_VER_RE.search(text)
        schema = DXF_VERSIONS.get(m.group(1), m.group(1)) if m else "unknown"
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id="dxf",
            schema_version=schema,
            category="drawing_2d",
            adapter="dxf_stdlib_or_ezdxf",
            requires_commercial_sdk=False,
            notes=notes,
        )

    if ext in (".stl", ".obj", ".3mf"):
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id=ext.lstrip("."),
            schema_version="mesh",
            category="mesh",
            adapter="mesh_rust_cpp_adapter",
            requires_commercial_sdk=False,
            notes=["Mesh formats lose exact analytical B-Rep surfaces, assembly mates, and parametric feature history."],
        )

    if ext == ".json":
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id="design_template",
            schema_version="caliper-v1",
            category="parametric_json",
            adapter="caliper_grammar_adapter",
            requires_commercial_sdk=False,
            detected_app_hint="caliper",
            notes=notes,
        )

    if ext in NATIVE_FORMATS:
        meta = NATIVE_FORMATS[ext]
        return FormatInfo(
            filename=p.name,
            extension=ext,
            format_id=ext.lstrip("."),
            schema_version="native",
            category="native_proprietary",
            adapter="licensed_native_sdk_or_vendor_api",
            requires_commercial_sdk=True,
            detected_app_hint=meta["app"],
            notes=[meta["note"]],
        )

    return FormatInfo(
        filename=p.name,
        extension=ext,
        format_id="unknown",
        schema_version="unknown",
        category="unknown",
        adapter="unsupported",
        requires_commercial_sdk=False,
        notes=["Unrecognized CAD extension; inspect file header manually."],
    )


@dataclass
class RouteRecommendation:
    source_app: str
    target_app: str
    intent: WorkflowIntent
    recommended_format: str
    fallback_format: str
    same_kernel_family: bool
    rationale: list[str]
    target_version_note: str
    caveats: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def recommend_route(
    source_app: str,
    target_app: str,
    intent: WorkflowIntent = "editing",
    target_dwg_version: str | None = None,
) -> RouteRecommendation:
    """Choose the best exchange format based on kernel family, target version, and user intent."""
    src = source_app.strip().lower()
    dst = target_app.strip().lower()
    k_src = APP_KERNEL_FAMILY.get(src, "unknown")
    k_dst = APP_KERNEL_FAMILY.get(dst, "unknown")
    same_kernel = k_src != "unknown" and k_src == k_dst

    rationale: list[str] = []
    caveats: list[str] = [
        "Always retain the original native CAD file as the authoritative editable source.",
        "No neutral format guarantees lossless bidirectional parametric feature-history transfer.",
    ]
    version_note = "Match schema version to the oldest translator in the target workflow."

    if intent == "viewing":
        fmt = "glTF / 3MF (or JT where supported)"
        fallback = "STL"
        rationale.append("Viewing does not require exact B-Rep editing; lightweight tessellated formats minimize load time.")
    elif dst == "autocad" or src == "autocad":
        ver = target_dwg_version or "match target AutoCAD release (e.g. R2018/AC1032 for 2018-2027, R2013/AC1027 for older seats)"
        version_note = f"DWG/DXF version policy: {ver}."
        if intent == "manufacturing" and src != "autocad":
            fmt = "STEP AP242"
            fallback = f"DXF ({ver})"
            rationale.append("3D manufacturing/inspection data preserves better in STEP AP242 than 2D projection exports.")
        else:
            fmt = "DWG"
            fallback = "DXF"
            rationale.append("2D drafting workflows stay native in DWG/DXF matched to the destination AutoCAD version.")
            caveats.append("Run AUDIT/-PURGE/SCALELISTEDIT on a working copy before downstream handoff.")
    elif same_kernel and k_src == "parasolid":
        fmt = "Parasolid XT (.x_t / .x_b)"
        fallback = "STEP AP242"
        rationale.append(f"{source_app} and {target_app} share the Parasolid kernel family — native XT transmit minimizes surface re-fitting.")
        caveats.append("Verify Parasolid schema version compatibility; newer XT versions may fail to open in older target seats.")
    elif intent == "manufacturing":
        fmt = "STEP AP242 (with semantic PMI & validation properties)"
        fallback = "STEP AP214"
        rationale.append("Cross-kernel manufacturing/inspection benefits from STEP AP242 exact B-Rep + supported PMI + validation properties.")
        caveats.append("Translator capability varies per app (e.g. some importers read geometry + face colors only, dropping semantic PMI).")
    elif intent == "archival":
        fmt = "STEP AP242 (3D) + native backup + PDF/A (drawings)"
        fallback = "STEP AP214"
        rationale.append("ISO-standardized STEP AP242 paired with the authoritative native source balances long-term readability and fidelity.")
    else:
        fmt = "STEP AP242"
        fallback = "IGES (legacy surface-only fallback)"
        rationale.append(f"Cross-kernel editing ({k_src} -> {k_dst}) should use STEP AP242; edit imported dumb solids with Direct Modeling if history is absent.")

    return RouteRecommendation(
        source_app=src,
        target_app=dst,
        intent=intent,
        recommended_format=fmt,
        fallback_format=fallback,
        same_kernel_family=same_kernel,
        rationale=rationale,
        target_version_note=version_note,
        caveats=caveats,
    )


def preflight_compatibility(
    source_format: str,
    target_format: str,
    has_pmi: bool = False,
    has_feature_history: bool = False,
    has_assembly: bool = False,
) -> dict[str, Any]:
    """Predict expected information preservation BEFORE running a conversion."""
    src = source_format.lower().lstrip(".")
    dst = target_format.lower().lstrip(".")

    mesh_formats = {"stl", "obj", "3mf", "gltf", "glb"}
    brep_formats = {"step", "stp", "ap242", "ap214", "ap203", "iges", "igs", "parasolid_xt", "x_t", "x_b"}
    drawing_formats = {"dwg", "dxf"}

    matrix: dict[str, dict[str, str]] = {}

    if dst in mesh_formats:
        matrix = {
            "solid_geometry": {"status": "partial", "reason": "Converted to tessellated triangles; exact NURBS/analytic surfaces lost."},
            "assembly_structure": {"status": "partial" if dst == "3mf" else "lost", "reason": "Only 3MF/glTF retain basic object hierarchy; STL flattens bodies."},
            "component_names": {"status": "partial" if dst in {"3mf", "obj", "gltf"} else "lost", "reason": "STL carries no reliable component tree names."},
            "feature_history": {"status": "lost" if has_feature_history else "not_applicable", "reason": "Mesh formats never store parametric feature trees."},
            "mates_constraints": {"status": "lost" if has_assembly else "not_applicable", "reason": "Assembly mates/constraints are not represented in mesh formats."},
            "pmi_gdt": {"status": "lost" if has_pmi else "not_applicable", "reason": "Mesh formats do not encode semantic PMI/GD&T."},
            "materials_colors": {"status": "partial" if dst in {"3mf", "obj", "gltf"} else "lost", "reason": "STL has no standard material/color metadata."},
            "units_coords": {"status": "partial", "reason": "STL is unitless — verify mm vs inch scale on import."},
        }
    elif dst in brep_formats:
        is_ap242 = "242" in dst
        is_iges = dst in {"iges", "igs"}
        is_xt = dst in {"parasolid_xt", "x_t", "x_b"}
        matrix = {
            "solid_geometry": {"status": "partial" if is_iges else "preserved", "reason": "IGES transmits surfaces/trimmed quilts; solids may open unstitched." if is_iges else "Exact B-Rep preserved subject to kernel tolerance matching."},
            "assembly_structure": {"status": "partial" if is_iges else "preserved", "reason": "STEP/XT preserve product/occurrence trees." if not is_iges else "IGES assembly preservation is weak across translators."},
            "component_names": {"status": "preserved" if not is_iges else "partial", "reason": "Check special characters and translator truncation limits."},
            "feature_history": {"status": "lost" if has_feature_history else "not_applicable", "reason": "STEP/IGES/XT do NOT transfer native parametric feature history or sketches."},
            "mates_constraints": {"status": "lost" if has_assembly else "not_applicable", "reason": "Native assembly mates are lost; only rigid placement transforms carry over."},
            "pmi_gdt": {
                "status": ("unverified" if is_ap242 else "lost") if has_pmi else "not_applicable",
                "reason": "STEP AP242 can encode semantic PMI, but target importer support must be verified." if is_ap242 else "Target format lacks reliable semantic PMI support.",
            },
            "materials_colors": {"status": "partial", "reason": "Basic colors transfer via XDE/AP242; full PBR materials/appearances often drop."},
            "units_coords": {"status": "preserved", "reason": "Explicit unit definitions present; still verify against bbox to catch 25.4x drift."},
        }
        if is_xt:
            matrix["units_coords"]["reason"] = "Parasolid XT uses internal meters; verify target scale and schema version compatibility."
    elif dst in drawing_formats:
        matrix = {
            "solid_geometry": {"status": "lost" if src in brep_formats | mesh_formats else "not_applicable", "reason": "Exporting 3D to 2D DXF/DWG projects edges and loses solid B-Rep topology."},
            "drawing_entities": {"status": "preserved", "reason": "Lines, arcs, polylines, layers, and INSERT blocks map directly; check custom proxy/AEC objects."},
            "feature_history": {"status": "lost" if has_feature_history else "not_applicable", "reason": "2D drafting formats do not preserve 3D parametric history."},
            "pmi_gdt": {"status": "partial" if has_pmi else "not_applicable", "reason": "Visual dimensions transfer; semantic 3D GD&T links do not."},
            "units_coords": {"status": "partial", "reason": "Verify $INSUNITS and WCS origin to prevent float32 precision drift far from (0,0,0)."},
        }
    else:
        matrix = {
            "overall": {"status": "unverified", "reason": f"No verified capability rule registered for {src} -> {dst}."},
        }

    overall = "partial"
    statuses = [v["status"] for v in matrix.values()]
    if "lost" in statuses:
        overall = "partial"
    elif "unverified" in statuses:
        overall = "unverified"
    elif all(s in {"preserved", "not_applicable"} for s in statuses):
        overall = "preserved"

    return {
        "source_format": src,
        "target_format": dst,
        "overall_expected": overall,
        "basis": "rule_matrix_prediction",
        "capabilities": matrix,
        "recommended_action": "Keep the native source file authoritative and run post-translation fidelity validation.",
    }
