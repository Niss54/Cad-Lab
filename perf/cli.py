"""CLI for the Adaptive CAD Performance Platform: `python -m perf <command>`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from perf.benchmark import run_dag_benchmark, run_profile_benchmark
from perf.dag import build_template_dag
from perf.optimizer import build_optimization_plan
from perf.profiler import analyze_file


def _print_report(report_dict: dict, plan_list: list[dict]) -> None:
    print(f"=== CAD Performance Report: {report_dict['filename']} ===")
    print(f"Format: {report_dict['format']} | Size: {report_dict['size_bytes']:,} bytes | Read-only: {report_dict['read_only']}")
    print(f"SHA-256: {report_dict['source_sha256']}")
    print(f"Read: {report_dict['read_time_ms']} ms | Parse: {report_dict['parse_time_ms']} ms")
    print("\n6-Layer Bottleneck Assessment:")
    for layer in report_dict["layers"]:
        print(f"  - [{layer['severity'].upper():8s}] {layer['layer']:22s} ({layer['basis']}): {layer['summary']}")
    print(f"\nPrecision Risk: {report_dict['precision_risk']['risk'].upper()} — {report_dict['precision_risk']['note']}")
    if report_dict["notes"]:
        print("\nNotes:")
        for n in report_dict["notes"]:
            print(f"  * {n}")
    if plan_list:
        print("\nReversible Optimization Plan (requires approval):")
        for a in plan_list:
            print(f"  - [{a['risk']}] {a['title']} ({a['layer']})")
            print(f"      {a['rationale']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m perf", description="Adaptive CAD Performance Platform CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_an = sub.add_parser("analyze", help="Read-only 6-layer CAD performance analysis")
    p_an.add_argument("file", help="Path to STL, OBJ, 3MF, STEP, DXF, DWG, or DesignTemplate JSON")
    p_an.add_argument("--json", action="store_true", help="Output raw JSON")

    p_pl = sub.add_parser("plan", help="Generate reversible, approval-gated optimization plan")
    p_pl.add_argument("file")

    p_bn = sub.add_parser("bench", help="Run repeatable timing & memory benchmark harness")
    p_bn.add_argument("file")
    p_bn.add_argument("--repeats", type=int, default=5)

    p_dg = sub.add_parser("dag-demo", help="Demonstrate Salsa-style incremental DAG rebuild & cache hits")
    p_dg.add_argument("file", help="DesignTemplate JSON file")

    args = parser.parse_args(argv)

    if args.cmd == "analyze":
        rep = analyze_file(args.file)
        plan = [a.to_dict() for a in build_optimization_plan(rep)]
        if args.json:
            print(json.dumps({"report": rep.to_dict(), "plan": plan}, indent=2))
        else:
            _print_report(rep.to_dict(), plan)
        return 0

    if args.cmd == "plan":
        rep = analyze_file(args.file)
        plan = [a.to_dict() for a in build_optimization_plan(rep)]
        print(json.dumps(plan, indent=2))
        return 0

    if args.cmd == "bench":
        path = Path(args.file)
        if path.suffix.lower() == ".json":
            res = run_dag_benchmark(path, repeats=args.repeats)
        else:
            res = run_profile_benchmark(path, repeats=args.repeats).to_dict()
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "dag-demo":
        tpl = json.loads(Path(args.file).read_text(encoding="utf-8"))
        dag = build_template_dag(tpl)
        r1 = dag.evaluate_all()
        params = tpl.get("params", [])
        if params:
            p0 = params[0]
            new_v = p0["max"] if p0["default"] != p0["max"] else p0["min"]
            dag.set_input(f"param:{p0['name']}", new_v)
        r2 = dag.evaluate_all()
        # No-op revision: evaluate again with zero changes
        r3 = dag.evaluate_all()
        print(json.dumps({
            "stats": dag.stats(),
            "initial_build": r1.to_dict(),
            "single_param_edit": r2.to_dict(),
            "unchanged_rerun": r3.to_dict(),
        }, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
