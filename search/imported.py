"""Reviewing a part from someone's CAD file (an imported op): what may change, and the port cut fix (no LLM)."""

from typing import get_args

from checks.report import CheckReport
from grammar.patch import Evidence, Recommendation
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, DeviceTwin

# an uploaded part keeps its shape: fixes may add or cut features after it, or move the device; never replace it
IMPORT_ACTIONS = ("insert_ops", "set_pose")
# how much wider than the keep-out the cut is, past the clearance, so the cut face isn't the keep-out's own face
CUT_MARGIN_MM = 0.5


def is_imported(template: DesignTemplate) -> bool:
    return any(op.op == "imported" for op in template.ops)


def _free_prefix(template: DesignTemplate) -> str:
    ids = {op.id for op in template.ops}
    n = 1
    while any(i.startswith(f"k{n}_") for i in ids):
        n += 1
    return f"k{n}"


def _keepout_box(port, dev: tuple[float, float, float], grow: float) -> tuple[list[float], list[float]]:
    """A port's keep-out in the twin frame (as grammar/compile.py builds it), grown by `grow` on every side."""
    axis = "XYZ".index(port.face[1])
    sign = 1.0 if port.face[0] == "+" else -1.0
    lo = (-dev[0] / 2, -dev[1] / 2, 0.0)
    hi = (dev[0] / 2, dev[1] / 2, dev[2])
    face = hi[axis] if sign > 0 else lo[axis]
    size, center = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    size[axis] = port.keepout_depth_mm + 2 * grow
    center[axis] = face + sign * port.keepout_depth_mm / 2
    for k, other in enumerate(i for i in range(3) if i != axis):
        size[other] = port.size_wh[k] + 2 * grow
        center[other] = port.center_uv[k]
    return size, center


def port_cut_recommendations(
    template: DesignTemplate, report: CheckReport, twin: DeviceTwin, sheet: ConstraintSheet, top: int = 2
) -> list[Recommendation]:
    """For each blocked port: insert a box over its keep-out, turned and moved exactly like the device
    (device_pose), and cut it from the part. One recommendation per port, proven like Qwen's."""
    blocked = [p for p in twin.ports if p.id in (report.ports_blocked or [])][:top]
    evidence = "check:ports_open" if "check:ports_open" in get_args(Evidence) else "spec"
    recs = []
    for port in blocked:
        k = _free_prefix(template)
        size, center = _keepout_box(port, twin.bbox_mm(), sheet.clearance_mm + CUT_MARGIN_MM)
        ops: list[dict] = [{"op": "box", "id": f"{k}_box", "size": size, "at": center, "centered": True}]
        # the same turns as the device: world X, then Y, then Z through the origin, then the move to device_pose.at
        for axis, deg in zip("XYZ", template.device_pose.rotate_deg):
            if isinstance(deg, (int, float)) and deg == 0:
                continue
            ops.append({"op": "rotate", "id": f"{k}_r{axis.lower()}", "target": ops[-1]["id"], "axis": axis, "deg": deg})
        ops.append({"op": "translate", "id": f"{k}_at", "target": ops[-1]["id"], "vector": list(template.device_pose.at)})
        ops.append({"op": "cut", "id": f"{k}_cut", "a": template.output, "b": ops[-1]["id"]})
        recs.append(Recommendation.model_validate({
            "kind": "fix",
            "issue": f"The part fills the {port.id} keep-out on the device's {port.face} face, so the port is blocked."[:200],
            "evidence": evidence,
            "change": {"action": "insert_ops", "after_id": template.output, "ops": ops},
            "expected": f"{port.id} clear: the keep-out plus {sheet.clearance_mm:g} mm is cut out of the part"[:160],
            "confidence": 0.9,
        }))
    return recs
