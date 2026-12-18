"""Where the fix loop stalls: per loop experiment and condition, from the lineages recorded in runs.jsonl."""
# usage: python eval/diag_loop.py [--runs eval/results/runs.jsonl]     (read only; prints markdown)

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _rows(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        # loop rows record their lineages; E1 rows don't
        if isinstance(row, dict) and row.get("lineages") is not None and not row.get("reused_from"):
            rows.append(row)
    return rows


def _miss(it: dict) -> float | None:
    # fitness is (checks passed, -miss, score); a miss with no number is stored as null
    f = it.get("fitness")
    return -f[1] if isinstance(f, list) and len(f) > 1 and f[1] is not None else None


def _reason(text: str) -> str:
    # "2 iterations without gain; still failing orientation" -> "2 iterations without gain"
    return (text or "?").split(";")[0].split(" (")[0].strip() or "?"


def report(rows: list[dict]) -> str:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["experiment"], r["condition"])].append(r)
    out = []
    for (exp, cond), group in groups.items():
        lineages = [lin for r in group for lin in r["lineages"]]
        at0 = sum(lin["final"] == "passed" and lin["iterations"] and lin["iterations"][-1]["iteration"] == 0 for lin in lineages)
        repaired = sum(lin["final"] == "passed" and lin["iterations"] and lin["iterations"][-1]["iteration"] > 0 for lin in lineages)
        patches = Counter()
        for r in group:
            patches.update(r.get("patch_outcomes") or {})
        out.append(f"## {exp} {cond}")
        out.append("")
        out.append(f"{len(group)} runs, {len(lineages)} lineages: {at0} passed with their first template, "
                   f"{repaired} passed after a repair, {len(lineages) - at0 - repaired} never passed.")
        tried = sum(patches.values())
        if tried:
            out.append("Patches tried: " + ", ".join(f"{k} {v}" for k, v in patches.most_common())
                       + f" ({patches.get('kept', 0) / tried:.0%} kept).")
        out.append("")

        # one row per task and the check its lineages ended stuck at, so a row's misses share one unit
        stuck: dict[tuple, list[dict]] = defaultdict(list)
        for r in group:
            for lin in r["lineages"]:
                if lin["final"] != "passed" and lin["iterations"]:
                    stuck[(r["task"], lin["final"])].append(lin)
        if stuck:
            out.append("| task | stuck at | lineages | miss when first at it | last miss | iterations | why it stopped |")
            out.append("|---|---|---|---|---|---|---|")
            for (task, check), lins in sorted(stuck.items()):
                # compare the miss on this same check: from the first iteration that failed it to the last
                pairs = []
                for lin in lins:
                    at = [it for it in lin["iterations"] if it.get("first_failure") == check]
                    if at and _miss(at[0]) is not None and _miss(at[-1]) is not None:
                        pairs.append((_miss(at[0]), _miss(at[-1])))
                iters = [len(lin["iterations"]) for lin in lins]
                why = Counter(_reason(lin.get("reason", "")) for lin in lins)
                cells = [
                    task,
                    check,
                    str(len(lins)),
                    f"{sum(a for a, _ in pairs) / len(pairs):,.1f}" if pairs else "n/a",
                    f"{sum(b for _, b in pairs) / len(pairs):,.1f}" if pairs else "n/a",
                    f"{sum(iters) / len(iters):.1f}",
                    ", ".join(f"{w} ({n})" for w, n in why.most_common()),
                ]
                out.append("| " + " | ".join(cells) + " |")
            out.append("")
            out.append("Misses are in the check's own units (collision mm3, orientation degrees past the band, support %, "
                       "...); n/a means the check has no number to measure.")
            out.append("")
        nothing = [lin for lin in lineages if not lin["iterations"]]
        if nothing:
            out.append(f"{len(nothing)} lineages never got a template: "
                       + ", ".join(f"{w} ({n})" for w, n in Counter(_reason(lin.get("reason", "")) for lin in nothing).most_common()))
            out.append("")
    return "\n".join(out) if out else "No loop rows yet."


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Where the fix loop stalls, from runs.jsonl lineages.")
    ap.add_argument("--runs", default=str(ROOT / "eval" / "results" / "runs.jsonl"))
    args = ap.parse_args(argv)
    print(report(_rows(Path(args.runs))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
