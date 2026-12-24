"""CLI for Loss-Aware CAD Interoperability Platform: `python -m interop <command>`."""

from __future__ import annotations

import argparse
import json
import sys

from interop.ir import build_ir_from_file
from interop.router import detect_format, preflight_compatibility, recommend_route
from interop.validator import check_round_trip, validate_fidelity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m interop", description="Cad-Lab Multi-CAD Interoperability CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="Detect format/version and build Canonical CAD-IR")
    p_ins.add_argument("file")

    p_rt = sub.add_parser("route", help="Recommend exchange format by kernel family, target version, and intent")
    p_rt.add_argument("source_app")
    p_rt.add_argument("target_app")
    p_rt.add_argument("--intent", choices=["viewing", "editing", "manufacturing", "archival"], default="editing")
    p_rt.add_argument("--target-dwg-version", default=None)

    p_pf = sub.add_parser("preflight", help="Predict expected information loss BEFORE conversion")
    p_pf.add_argument("source_format")
    p_pf.add_argument("target_format")
    p_pf.add_argument("--pmi", action="store_true")
    p_pf.add_argument("--history", action="store_true")
    p_pf.add_argument("--assembly", action="store_true")

    p_cmp = sub.add_parser("compare", help="Compare two CAD files and generate Information Loss Ledger")
    p_cmp.add_argument("source_file")
    p_cmp.add_argument("converted_file")
    p_cmp.add_argument("--tol", type=float, default=0.05)

    p_cyc = sub.add_parser("roundtrip", help="Check A -> B -> A round-trip + direct A -> B fidelity")
    p_cyc.add_argument("orig_a")
    p_cyc.add_argument("mid_b")
    p_cyc.add_argument("re_a")
    p_cyc.add_argument("--tol", type=float, default=0.05)

    args = parser.parse_args(argv)

    if args.cmd == "inspect":
        info = detect_format(args.file)
        ir = build_ir_from_file(args.file, format_info=info)
        print(json.dumps({"format": info.to_dict(), "ir": ir.to_dict()}, indent=2))
        return 0

    if args.cmd == "route":
        rec = recommend_route(args.source_app, args.target_app, intent=args.intent, target_dwg_version=args.target_dwg_version)
        print(json.dumps(rec.to_dict(), indent=2))
        return 0

    if args.cmd == "preflight":
        out = preflight_compatibility(
            args.source_format,
            args.target_format,
            has_pmi=args.pmi,
            has_feature_history=args.history,
            has_assembly=args.assembly,
        )
        print(json.dumps(out, indent=2))
        return 0

    if args.cmd == "compare":
        ir_a = build_ir_from_file(args.source_file)
        ir_b = build_ir_from_file(args.converted_file)
        rep = validate_fidelity(ir_a, ir_b, bbox_tol_mm=args.tol)
        print(json.dumps(rep.to_dict(), indent=2))
        return 0

    if args.cmd == "roundtrip":
        ir_a = build_ir_from_file(args.orig_a)
        ir_b = build_ir_from_file(args.mid_b)
        ir_c = build_ir_from_file(args.re_a)
        rep = check_round_trip(ir_a, ir_b, ir_c, bbox_tol_mm=args.tol)
        print(json.dumps(rep.to_dict(), indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
