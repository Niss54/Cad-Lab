"""CLI for Cad-Lab Prompt-to-CAD Studio: `python -m cad_studio 2bhk`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cad_studio.floorplan import generate_2bhk_floorplan
from cad_studio.tools import (
    diff_dxf_files,
    export_technical_sheet_svg,
    extrude_2d_to_3d_obj,
    validate_geometry,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m cad_studio", description="Cad-Lab Prompt-to-CAD Studio CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_2b = sub.add_parser("2bhk", help="Generate complete 2BHK DXF + 3D OBJ + A3 SVG sheet + schedule JSON")
    p_2b.add_argument("--out-dir", default="artifacts/demo_2bhk")
    p_2b.add_argument("--width", type=float, default=12000.0)
    p_2b.add_argument("--depth", type=float, default=9000.0)
    p_2b.add_argument("--title", default="2BHK Architectural Floor Plan")

    p_df = sub.add_parser("diff", help="Compare two DXF revisions")
    p_df.add_argument("rev_a")
    p_df.add_argument("rev_b")

    args = parser.parse_args(argv)

    if args.cmd == "2bhk":
        out = Path(args.out_dir).resolve()
        out.mkdir(parents=True, exist_ok=True)
        doc, sched = generate_2bhk_floorplan(width_mm=args.width, depth_mm=args.depth, title=args.title)
        val = validate_geometry(doc)
        dxf_p = doc.save_dxf(out / "floorplan_2bhk.dxf")
        obj_res = extrude_2d_to_3d_obj(doc, out_path=out / "floorplan_2bhk.obj")
        svg_res = export_technical_sheet_svg(doc, out_path=out / "floorplan_2bhk_sheet.svg", sheet="A3")
        (out / "floorplan_2bhk_schedule.json").write_text(json.dumps(sched, indent=2), encoding="utf-8")
        print(json.dumps({
            "dxf": str(dxf_p),
            "obj": obj_res,
            "sheet_svg": svg_res,
            "validation": val,
            "schedule": sched,
        }, indent=2))
        return 0

    if args.cmd == "diff":
        print(json.dumps(diff_dxf_files(args.rev_a, args.rev_b), indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
