"""Throwaway diagnosis: why E1 designs fail the "supported" check. Reads artifacts/ and runs.jsonl, writes nothing."""
# usage, on the GX10: python eval/diag_unsupported.py
# rebuilds each failing design at its default params (free-form: its saved solid and device_pose)

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RUNS = ROOT / "eval" / "results" / "runs.jsonl"


def _op_shapes(template, twin, clearance: float):
    # each op's own result, by compiling the template cut off right after it
    from grammar.compile import compile_template

    data = template.model_dump(mode="json")
    for i, op in enumerate(data["ops"]):
        res = compile_template({**data, "ops": data["ops"][: i + 1], "output": op["id"]}, {}, twin, clearance)
        if res.solid is not None:
            yield i, op, res.solid


def _top_under(part, body) -> float | None:
    # the highest point of the part inside the device's footprint, no higher than the device's lowest point
    import cadquery as cq

    bb, pb = body.BoundingBox(), part.BoundingBox()
    z0 = pb.zmin - 1
    box = cq.Solid.makeBox(bb.xlen, bb.ylen, bb.zmin + 0.01 - z0, pnt=cq.Vector(bb.xmin, bb.ymin, z0))
    under = part.intersect(box)
    return under.BoundingBox().zmax if under.Volume() > 1e-6 else None


def main() -> int:
    import cadquery as cq

    from checks.geometry import SUPPORT_GAP_MM, SUPPORT_MIN_FRAC, place, support_contact
    from eval.e1 import E1
    from eval.sandbox import _shell, device_pose
    from grammar.compile import compile_template
    from grammar.schema import DesignTemplate

    rows = [json.loads(line) for line in RUNS.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if r.get("experiment") == "E1" and r.get("fail_tag") == "unsupported"]
    e1 = E1(None)
    print(f"{len(rows)} E1 attempts failed 'supported' (contact with the device's support face within "
          f"{SUPPORT_GAP_MM:g} mm over at least {SUPPORT_MIN_FRAC:.0%} of it)\n")
    for r in rows:
        name = f"{r['task']} s{r['seed']} {r['condition']}"
        _, twin, sheet = e1.task(r["task"])
        clear = sheet.clearance_mm
        if r["condition"] == "grammar":
            template = DesignTemplate.model_validate_json(
                (e1.out / f"{r['task']}_s{r['seed']}_grammar.json").read_text(encoding="utf-8")
            )
            built = compile_template(template, {}, twin, clear)
            if built.solid is None:
                print(f"{name}: defaults don't compile ({built.error}); the sweep's best sample failed 'supported'\n")
                continue
            part = built.solid
        else:
            stl = e1.out / f"{r['task']}_s{r['seed']}_freeform" / "result.stl"
            template = _shell(device_pose(stl))
            part = cq.Shape.importBrep(str(stl.with_suffix(".brep"))).Solids()[0]

        placed = place(template, {}, twin, clear)
        low = placed.body.BoundingBox().zmin
        top = _top_under(part, placed.body)
        area, face_area = support_contact(part, placed.support)
        # 0 means the part reaches into the 0.5 mm band on the support face somewhere
        beyond = part.distance(placed.support)
        down = -placed.up[2]
        print(f"{name}")
        print(f"  device_pose {template.device_pose.model_dump()}; support face {twin.support_face} points "
              f"{'down' if down > 0.9 else 'sideways' if abs(down) < 0.2 else f'{down:+.2f} down'}")
        under = f"{top:.2f} mm, gap {low - top:.2f} mm" if top is not None else "nothing under it"
        print(f"  device lowest point z={low:.2f} mm; part top under it: {under}")
        print(f"  part to device: {part.distance(placed.body):.2f} mm; support contact {area:.0f}/{face_area:.0f} mm2 "
              f"= {area / face_area:.1%}; part is {beyond:.2f} mm outside the {SUPPORT_GAP_MM:g} mm band")
        if r["condition"] == "grammar":
            # the earliest op that made the surface nearest the support face
            shapes = [(i, op, s.distance(placed.support)) for i, op, s in _op_shapes(template, twin, clear)]
            best = min(d for _, _, d in shapes)
            i, op, d = next(x for x in shapes if x[2] <= best + 0.01)
            fields = {k: v for k, v in op.items() if k not in ("op", "id")}
            print(f"  nearest surface from op {i} {op['op']} '{op['id']}' ({d:.2f} mm out): {json.dumps(fields)[:160]}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
