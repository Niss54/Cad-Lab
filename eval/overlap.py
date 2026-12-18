"""GPU/CPU overlap in real live runs: how often the GPU was generating while the CPU cores were checking designs."""
# on the GX10 (reads the API's run logs and run table, writes the samples it used and overlap.csv):
#   python eval/overlap.py --logs ~/caliper-api/artifacts/runs --db ~/caliper-api/caliper.db
# anywhere else (recomputes overlap.csv from the saved samples):
#   python eval/overlap.py
# these are live demo/test runs, not a controlled overlapped-vs-sequential experiment (the cut E4)

import argparse
import csv
import json
import sqlite3
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "results_final"
SAMPLES = "overlap_samples.jsonl"
COLUMNS = ("run_id", "started_at", "n_designers", "run_length_s", "samples", "both_busy", "both_busy_share",
           "cpu_busy", "gpu_busy_while_cpu", "gpu_busy_while_cpu_share", "finished")


def _sources(db: Path | None) -> dict[str, dict]:
    # the API's own record of each run: live or replay, and how many designers
    if db is None or not db.exists():
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("select id, source, n_designers, started_at from run").fetchall()
    finally:
        con.close()
    return {r[0]: {"source": r[1], "n_designers": r[2], "started_at": r[3]} for r in rows}


def extract(logs: Path, db: Path | None) -> list[dict]:
    """One record per live run: its telemetry samples (t, tok_per_s, checks_per_s) and what the API knows of it."""
    known = _sources(db)
    runs = []
    for path in sorted(logs.glob("*.jsonl")):
        if "fixtures" in path.parts:
            continue
        run_id = path.stem
        if known.get(run_id, {}).get("source") == "replay":
            continue
        samples, designers, finished = [], 0, False
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            kind = e.get("type")
            if kind == "telemetry":
                samples.append([e["t"], e["tok_per_s"], e["checks_per_s"]])
            elif kind == "designer_started":
                designers += 1
            elif kind == "run_done":
                finished = True
        if samples:
            info = known.get(run_id, {})
            runs.append({"run_id": run_id, "source": info.get("source") or "unknown", "started_at": info.get("started_at"),
                         "n_designers": info.get("n_designers") or designers, "finished": finished, "samples": samples})
    return runs


def per_run(run: dict) -> dict:
    s = run["samples"]
    both = sum(1 for _, tok, chk in s if tok > 0 and chk > 0)
    cpu = sum(1 for _, _, chk in s if chk > 0)
    return {
        "run_id": run["run_id"], "started_at": run["started_at"], "n_designers": run["n_designers"],
        "run_length_s": round(max(t for t, _, _ in s), 1), "samples": len(s), "both_busy": both,
        "both_busy_share": round(both / len(s), 4), "cpu_busy": cpu, "gpu_busy_while_cpu": both,
        "gpu_busy_while_cpu_share": round(both / cpu, 4) if cpu else None, "finished": run["finished"],
    }


def summary(rows: list[dict]) -> dict:
    """Median and range across runs, and the pooled share over every sample."""
    shares = [r["gpu_busy_while_cpu_share"] for r in rows if r["gpu_busy_while_cpu_share"] is not None]
    both, cpu, total = (sum(r[k] for r in rows) for k in ("both_busy", "cpu_busy", "samples"))
    return {
        "runs": len(rows), "samples": total, "median": statistics.median(shares) if shares else None,
        "min": min(shares, default=None), "max": max(shares, default=None),
        "pooled": both / cpu if cpu else None, "pooled_both": both, "pooled_cpu": cpu,
        "both_busy_median": statistics.median(r["both_busy_share"] for r in rows) if rows else None,
    }


def write(runs: list[dict], out: Path) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    with (out / SAMPLES).open("w", encoding="utf-8", newline="\n") as f:
        for run in runs:
            f.write(json.dumps(run) + "\n")
    rows = [per_run(r) for r in runs]
    with (out / "overlap.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return rows


def load(out: Path) -> list[dict]:
    path = out / SAMPLES
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GPU/CPU overlap from live run telemetry.")
    ap.add_argument("--logs", help="the API's run logs (e.g. ~/caliper-api/artifacts/runs); omit to reuse the saved samples")
    ap.add_argument("--db", help="the API's caliper.db, to skip replay runs")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)
    out = Path(args.out)
    runs = extract(Path(args.logs).expanduser(), Path(args.db).expanduser() if args.db else None) if args.logs else load(out)
    if not runs:
        print("no live runs with telemetry found")
        return 1
    rows = write(runs, out)
    for r in rows:
        share = r["gpu_busy_while_cpu_share"]
        print(f"{r['run_id']}: {r['n_designers']} designers, {r['run_length_s']:.0f} s, {r['samples']} samples, "
              f"GPU busy while CPU checks {r['gpu_busy_while_cpu']}/{r['cpu_busy']}"
              f" = {share:.0%}" if share is not None else f"{r['run_id']}: no CPU-busy samples")
    s = summary(rows)
    print(f"{s['runs']} runs: median {s['median']:.0%} (range {s['min']:.0%}-{s['max']:.0%}), pooled "
          f"{s['pooled_both']}/{s['pooled_cpu']} = {s['pooled']:.0%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
