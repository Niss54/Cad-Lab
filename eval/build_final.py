"""Rebuilds eval/results_final/, the one results package the Results tab, the pitch and Devpost read from."""
# usage: python eval/build_final.py
# run it from a clean checkout, so RESULTS.md and CLAIMS.md name a clean commit; nothing in the package is typed by hand

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import claims, figures, metrics, overlap  # noqa: E402
from eval.summarize import _experiment  # noqa: E402

EVAL = ROOT / "eval"
OUT = EVAL / "results_final"
OVERNIGHT = EVAL / "results_overnight"
V2 = EVAL / "results_v2"
FIGURES = {
    OVERNIGHT: ("fig_headline.png", "fig_e1_grammar.png", "fig_loop_by_iteration.png", "fig_e3_parallel.png",
                "fig_e2_sweep.png"),
    V2: ("fig_loop_v1_v2.png",),
}
NEWER_LOOPS = ("L1n1v3", "L1n1v4")
# kinds of kept patch that are exact fixes; every other kind is one of Qwen's
EXACT_KINDS = claims.EXACT_KINDS
ABOUT = {
    "E1": "Grammar + schema-enforced decoding vs free-form CadQuery code: same model, same task text, one design each.",
    "E2": "Template only (its default params) vs template + parameter sweep.",
    "E3": "How many designers run in parallel, under the same time budget.",
    "L1": "The fix loop on vs off: the same designers, either repairing their designs or stopping at the first template.",
    "L1N1": "The fix loop as it was, one designer, loop off vs on.",
    "L1n1v2": "The fix loop with the new repair steps (seat, the sweep's range fixes, no set_param, collision report).",
    "L1n1v3": "The next fix loop version with one designer; which conditions and repair steps ran is in the table.",
    "L1n1v4": "L1n1v3 with the pose fix (the device turned to the asked tilt and seated, on an orientation failure).",
    "L5": "The v4 fix loop off vs on, with 1 designer and with 4: the four conditions side by side for every task and "
          "seed, in one session at one commit.",
    "E4": "GPU and CPU work at the same time (how every run works: a designer's sweep starts the moment its template "
          "arrives) vs in turns (every designer's template first, then all the sweeps). First templates only "
          "(max_iters 1), so nothing differs but the overlap. 8 designers: the plan said 16; 8 is the live default and "
          "keeps Qwen's calls fast. The whole experiment held the Qwen lock, so no other job sent requests to the "
          "model while it ran. Before every run the designers' shared prompt was read into 8 of Qwen's slots (one token back each), "
          "and the two conditions swapped places from one task/seed pair to the next, so neither always ran first.",
    "E5": "A fixed random subset of the public CADPrompt benchmark, with no device. For each prompt Qwen wrote the part "
          "twice, one attempt each: as a DesignTemplate in our grammar (compiled, then swept at k=32, keeping the valid "
          "sample closest to the sizes the prompt states) and as free-form CadQuery code (run in the sandbox). Each "
          "design is scored against the shape the benchmark's own expert script builds. The grammar mode used E5's "
          "own no-device prompt (eval/e5.py: the grammar description E1 gives its grammar mode, with no device and one "
          "example), not the any-prompt free-part mode, which had not merged when E5 ran.",
}
# every way E5 differs from the CADCodeVerify paper's setup (arXiv 2410.05340v2), so no number reads as a match
PAPER_DIFFERENCES = (
    "Model: Qwen3.6-35B-A3B run locally on the GX10 (llama-server, temperature 0.7, seed 0), not the paper's GPT-4, "
    "Gemini or CodeLlama.",
    "Prompts: 40 of the 200, chosen with random.Random(0), and each part's prompt with specific measurements; the paper "
    "does not say which of the dataset's prompt files its tables use.",
    "Scale: both modes are told 1 unit = 100 mm.",
    "Attempts: one per design, plus one retry only for a reply that doesn't parse; no compiler-error repair, none of the "
    "paper's verification and refinement rounds (it used 2), no images.",
    "Grammar mode is ours: a DesignTemplate compiled by our code and swept at k=32, keeping the valid sample nearest the "
    "stated sizes. The paper has only generated code, which is closer to our free-form mode.",
    "Reference shape: each expert script run unchanged in our sandbox (one line added: result = <what it exports>); "
    "scripts that didn't build are dropped.",
    "Distance: no ICP alignment (the paper aligns each output to the reference with ICP); each shape centered on its "
    "bounding-box center and scaled to a bounding-box diagonal of 1 (the paper normalizes to a unit cube); 2,048 surface "
    "points per shape (the paper 1,000); the same unsquared mean nearest-point distance in both directions.",
    "Failures: our median Chamfer distance is over the designs that are a valid solid only; the paper gives a failed "
    "generation a distance of the square root of 3 before taking the median.",
    "Success: a valid solid is exactly one closed solid with volume; the paper's compile rate counts code that runs and "
    "renders an object.",
)
# (the experiment whose rows make the line untrue, what, why): a line is left out once that experiment has rows
CUT = (
    ("E4", "E4: controlled overlapped-vs-sequential run", "cut for time; the live GPU/CPU overlap measure above stands "
     "in for it, without a sequential control to compare against."),
    ("E5", "E5: our pipeline on the CADPrompt subset", "not run; it needed the public dataset, a mesh export of every "
     "design and a Chamfer-distance scorer, and the GX10's time went to the fit-task experiments."),
    ("E5", "E1 on the CADPrompt subset", "not run, for the same reason as E5; E1 here is on our fit tasks only."),
    (None, "E6: tree search vs flat sampling", "a stretch goal; tree search was never built."),
)


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def _device(task: str) -> str | None:
    path = EVAL / "fit_tasks" / f"{task}.json"
    return json.loads(path.read_text(encoding="utf-8"))["device_id"] if path.exists() else None


def _twin_note(rows: list[dict]) -> str:
    """Which ZenScreen twin the rows were checked against, read from the twin file at each row's commit."""
    zen = [r for r in rows if (r.get("device_id") or _device(r.get("task", ""))) == "zenscreen"]
    if not zen:
        return "No ZenScreen rows."
    notes = []
    for commit in sorted({r.get("commit") for r in zen}, key=str):
        if not commit:
            notes.append("commit not recorded in the rows (see the source folder's README)")
            continue
        text = _git("show", f"{commit.split('-')[0]}:twins/library/zenscreen.json")
        if text is None:
            notes.append(f"twin at {commit} not found")
            continue
        twin = json.loads(text)
        size = " x ".join(f"{v:g}" for v in twin["body"][0]["size"])
        notes.append(f"at {commit}: {twin['name']}, {size} mm")
    return f"ZenScreen rows: {len(zen)} of {len(rows)}; their twin " + "; ".join(notes) + "."


def _section(title: str, about: str, rows: list[dict], source: str, level: str = "##") -> list[str]:
    block = _experiment(title, about, rows, metrics.summarize(rows), metrics.failure_counts(rows))
    block[0] = f"{level} {title}"
    return block[:3] + ["", f"Source: `{source}`. {_twin_note(rows)}"] + block[3:]


def _found(experiment: str) -> list[tuple[list[dict], str]]:
    # rows of an experiment in any result folder but this one, for results pushed after this script was written
    hits = []
    for path in sorted(EVAL.glob("results_*/runs.jsonl")):
        if path.parent == OUT:
            continue
        rows = [r for r in metrics.load_runs(path) if r.get("experiment") == experiment]
        if rows:
            hits.append((rows, _rel(path)))
    return hits


def _full_loop_section(rows: list[dict], source: str) -> list[str]:
    """L5's tables, then what the loop repaired and who made the patches it kept, per designer count."""
    out = _section("L5: the v4 loop off vs on, 1 and 4 designers", ABOUT["L5"], rows, source)
    out += ["Repairs and kept patches with the loop on, counted on the task/seed pairs both arms finished:", "",
            "| designers | runs per arm | solved, loop off | solved, loop on | failing first templates | repaired to a pass | "
            "patches kept / no gain / bad | kept patches, by who made them |",
            "|---|---|---|---|---|---|---|---|"]
    for n in claims.full_loop_sizes(rows):
        s = claims.full_loop_stats(rows, n)
        if s is None:
            continue
        p = s["patches"]
        out.append(f"| {n} | {s['runs']} | {s['solved_off']}/{s['runs']} | {s['solved_on']}/{s['runs']} | {s['failing']} | "
                   f"{s['repaired']} | {p['kept']} / {p['no_gain']} / {p['bad_patch']} | "
                   f"{claims._who(s['kept']) if s['kept'] else 'none'} |")
    return out + [""]


def _reviews() -> list[tuple[str, list[dict], str]]:
    # every runs*.jsonl in an R1 folder is one review set: runs.jsonl is R1, runs_v2.jsonl is R1v2
    sets = []
    for folder in sorted(EVAL.glob("results_r1*")):
        for path in sorted(folder.glob("runs*.jsonl")):
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            if rows:
                name = folder.name.removeprefix("results_") + path.stem.removeprefix("runs").lstrip("_")
                sets.append((name[0].upper() + name[1:], rows, _rel(path)))
    # the exact-fix sets first, then the ones with Qwen on top of them
    return sorted(sets, key=lambda s: _with_qwen(s[1]))


def _with_qwen(rows: list[dict]) -> bool:
    return bool(rows) and all(r.get("mode") == "qwen" for r in rows)


def _left_failing(reviews: list[tuple[str, list[dict], str]]) -> int | None:
    """How many designs the exact pass under the Qwen set left failing: the set with the same fixes, else the last."""
    exact = [rows for _, rows, _ in reviews if not _with_qwen(rows)]
    qwen = [rows for _, rows, _ in reviews if _with_qwen(rows)]
    if not exact or not qwen:
        return None
    fixes = {r.get("fixes") for r in qwen[0]}
    base = next((rows for rows in exact if {r.get("fixes") for r in rows} == fixes), exact[-1])
    return sum(r.get("result") in ("improved", "no_gain") for r in base)


def _review_points(reviews: list[tuple[str, list[dict], str]]) -> list[dict]:
    """One point per exact-fix set for the headline's review panel, and one for Qwen on top when it saw every
    design the exact fixes left failing (so all the points share one denominator)."""
    points = []
    exact = [(name, rows) for name, rows, _ in reviews if not _with_qwen(rows)]
    for name, rows in exact:
        fixed = [1.0 if r.get("result") == "passes" else 0.0 for r in rows]
        value, lo, hi = metrics.bootstrap_ratio(fixed, [1.0] * len(rows))
        points.append({"label": name, "value": value, "ci_lo": lo, "ci_hi": hi, "n": len(rows)})
    qwen = next((rows for _, rows, _ in reviews if _with_qwen(rows)), None)
    left = _left_failing(reviews)
    if qwen and exact and left is not None and len(qwen) >= left:
        name, rows = exact[-1]
        also = {r["input_id"] for r in qwen if r.get("result") == "passes"}
        fixed = [1.0 if r.get("result") == "passes" or r["input_id"] in also else 0.0 for r in rows]
        value, lo, hi = metrics.bootstrap_ratio(fixed, [1.0] * len(rows))
        points.append({"label": f"{name}\n+ Qwen", "value": value, "ci_lo": lo, "ci_hi": hi, "n": len(rows)})
    return points


def _negatives(overnight: list[dict], loops: list[dict], reviews: list[tuple[str, list[dict], str]],
               full: list[dict] | None = None) -> list[str]:
    """The three honest negatives for SUMMARY.md, every number counted from the rows; full is L5's rows."""
    full = full or []
    (a, n_a), (b, n_b) = claims._count(overnight, "L1", "loop_off", "solved"), claims._count(overnight, "L1", "loop_on", "solved")
    designers = "/".join(map(str, sorted({r["n"] for r in overnight if r["experiment"] == "L1"})))
    loop = (f"with {designers} designers the first fix loop {'added no solved runs' if b <= a else f'added {b - a} solved runs'} "
            f"(L1: {b}/{n_b} runs solved with it, {a}/{n_a} without)")
    one = []
    for exp in ("L1N1", "L1n1v2", *NEWER_LOOPS):
        rows = [r for r in loops if r["experiment"] == exp and r["condition"] == "loop_on"]
        if not rows:
            continue
        repaired, failing = (int(sum(x)) for x in claims._repairs(rows, exp))
        kept = sum(bool(it.get("kept")) for r in rows for lin in r["lineages"] for it in lin["iterations"])
        # who made each kept patch is only in the newer rows
        by = claims._kept_by(rows, exp)
        exact, qwen = (sum(v for k, v in by.items() if (k in EXACT_KINDS) is want) for want in (True, False))
        who = f": {exact} from exact fixes, {qwen} from Qwen" if by else ""
        one.append(f"{exp} {repaired} of {failing} ({kept} patch{'es' if kept != 1 else ''} kept{who})")
    # the v4 loop at full size, loop on: what it repaired per designer count
    at_size = []
    for n in claims.full_loop_sizes(full):
        s = claims.full_loop_stats(full, n)
        if s:
            at_size.append(f"{n} designer{'s' if n != 1 else ''} {s['repaired']} of {s['failing']} "
                           f"({s['solved_on']}/{s['runs']} runs solved with the loop, {s['solved_off']}/{s['runs']} without)")
    full_loop = f" The v4 loop at full size (L5): {'; '.join(at_size)}." if at_size else ""
    every = overnight + loops
    counted = every + full
    tasks = sorted({len({r["task"] for r in counted if r["experiment"] == exp}) for exp in {r["experiment"] for r in counted}})
    # L5 ran after the twin changed, so its ZenScreen rows get their own note, read from the twin at their commit
    later = f" L5: {_twin_note(full)}" if full else ""
    zen = [r for r in every if _device(r.get("task", "")) == "zenscreen"]
    designs = [r for _, rows, _ in reviews[:1] for r in rows]
    placeholder = sum(r.get("placeholder_twin") is True for r in designs)
    return [
        f"- **The fix loop:** {loop}. With one designer, failing first templates repaired to a pass: {'; '.join(one)}."
        f"{full_loop} A kept patch made a design better, not always into a pass.",
        f"- **Few tasks:** each experiment has {claims._or_list(tasks)} fit tasks, so the intervals are wide and "
        "every result only suggests.",
        f"- **Placeholder twin:** the ZenScreen rows ({len(zen)} of {len(every)} experiment runs, {placeholder} of "
        f"{len(designs)} reviewed designs) were checked against the placeholder ZenScreen twin (round numbers, not "
        f"measured); the GX10 rows use the real GX10's size.{later}",
    ]


def _review_section(name: str, rows: list[dict], source: str) -> list[str]:
    fixed = [1.0 if r.get("result") == "passes" else 0.0 for r in rows]
    _, lo, hi = metrics.bootstrap_ratio(fixed, [1.0] * len(rows))
    out = [f"## {name}: review mode on real failed designs", "",
           "Each failing AI design from real runs gets review mode's fixes; a design counts as fixed when it then "
           "passes every check.", "",
           f"Source: `{source}`. {_twin_note(rows)}",
           f"{len(rows)} designs; fixes: {', '.join(sorted({str(r.get('fixes') or 'not recorded in the rows') for r in rows}))}; "
           f"commit(s): {', '.join(sorted({str(r.get('commit')) for r in rows}))}; "
           f"Qwen calls: {sum(r['qwen_calls'] for r in rows) if all(isinstance(r.get('qwen_calls'), int) for r in rows) else 'not recorded in every row'}.", "",
           f"Fixed to a full pass: {int(sum(fixed))}/{len(rows)} = {sum(fixed) / len(rows):.1%} "
           f"(95% CI [{lo:.1%}, {hi:.1%}], resampling designs).", "",
           "| first failing check before | designs | fixed to pass | improved | no gain |", "|---|---|---|---|---|"]
    checks = sorted({r.get("first_failure_before") for r in rows}, key=lambda c: -sum(r.get("first_failure_before") == c for r in rows))
    for check in checks:
        group = [r for r in rows if r.get("first_failure_before") == check]
        count = {k: sum(r.get("result") == k for r in group) for k in ("passes", "improved", "no_gain")}
        out.append(f"| {check} | {len(group)} | {count['passes']} | {count['improved']} | {count['no_gain']} |")
    for real in (False,):
        group = [r for r in rows if r.get("placeholder_twin") is real]
        if group:
            out += ["", f"On the real twins ({', '.join(sorted({r['device_id'] for r in group}))}): "
                        f"{sum(r.get('result') == 'passes' for r in group)}/{len(group)} fixed to a pass."]
    return out + [""]


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _timed_section(rows: list[dict], source: str, telemetry: list[dict] | None = None) -> list[str]:
    """E4's tables, then the paired difference and every run's own numbers."""
    out = _section("E4 overlapped vs in turns", ABOUT["E4"], rows, source)
    out += ["A sample counts the GPU as busy when Qwen's tokens per second are above 0 and the CPU cores as busy when "
            "checks per second are above 0, as in the live overlap measure below (eval/overlap.py). all_checked_s is "
            "when the last designer's first sweep finished; first_pass_checked_s is when a sweep first reported a "
            "passing sample; time_to_first_pass_s also includes writing that design's STL and render.", "",
            "A run in turns can still show a sample or two with both busy: the half-second sample in which the last "
            "design finishes and the first sweep starts counts tokens and checks together. checks/s is lower "
            "overlapped because the designs arrive one by one, so fewer samples are waiting to be checked at any "
            "moment; in turns every design's samples are waiting at once.", ""]
    # how busy the cores were with no checks running: a sign of anything else heavy on the machine
    quiet = [s[4] for line in telemetry or [] for s in line.get("samples", []) if s[2] == 0]
    if quiet:
        out += [f"Other load: in the {len(quiet):,} telemetry samples with no checks running, {sum(quiet) / len(quiet):.1f} "
                "CPU cores were at 50% or more on average, so nothing else heavy shared the machine.", ""]
    pair = figures.e4_pair(telemetry or [])
    if pair:
        one = next(iter(pair.values()))
        out += [f"`fig_e4_overlap.png`: the bars are the means in the table above. The strips are the telemetry of one "
                f"task and seed, {one['task']} seed {one['seed']}: the first pair that ran, not an average and not "
                "picked for its result.", ""]
    diff, lo, hi, pairs = claims._paired(rows, claims.TIMED, "overlap_on", "overlap_off", "time_to_first_pass_s")
    if diff is not None:
        interval = "no interval (one task)" if lo is None else f"95% CI [{lo:.1f}, {hi:.1f}] s over tasks"
        out += [f"Paired, over the {pairs} task/seed pairs where both conditions found a passing design: in turns minus "
                f"overlapped, time to first pass = {diff:.1f} s ({interval}).", ""]
    diff, lo, hi, pairs = claims._paired(rows, claims.TIMED, "overlap_on", "overlap_off", "all_checked_s")
    if diff is not None:
        interval = "no interval (one task)" if lo is None else f"95% CI [{lo:.1f}, {hi:.1f}] s over tasks"
        out += [f"Paired, over all {pairs} task/seed pairs: in turns minus overlapped, every first design checked = "
                f"{diff:.1f} s ({interval}).", ""]
    num = lambda v, d=1: "n/a" if v is None else f"{v:.{d}f}"  # noqa: E731
    pct = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    out += ["| task | seed | condition | first pass s | all checked s | run s | GPU busy | CPU busy | both busy | tok/s | checks/s |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["task"], r["seed"], r["condition"] != "overlap_on")):
        out.append(f"| {r['task']} | {r['seed']} | {r['condition']} | {num(r.get('time_to_first_pass_s'))} | "
                   f"{num(r.get('all_checked_s'))} | {num(r.get('seconds'))} | {pct(r.get('gpu_busy_share'))} | "
                   f"{pct(r.get('cpu_busy_share'))} | {pct(r.get('both_busy_share'))} | {num(r.get('tok_per_s_generating'))} | "
                   f"{num(r.get('checks_per_s_checking'))} |")
    return out + [""]


def _benchmark_section(rows: list[dict], source: str, truth: list[dict]) -> list[str]:
    """E5's tables: the two modes on the CADPrompt subset, the failure tags, and what was left out."""
    subset_path = EVAL / "cadprompt" / "subset.json"
    subset = json.loads(subset_path.read_text(encoding="utf-8")) if subset_path.exists() else {}
    out = ["## E5 public benchmark subset (CADPrompt), no device", "", ABOUT["E5"], ""]
    out += [f"Source: `{source}`. Dataset: {subset.get('source', 'see eval/cadprompt/README.md')} at commit "
            f"{str(subset.get('commit'))[:12]}, {subset.get('n')} of its {subset.get('prompts_in_dataset')} prompts "
            f"(random.Random({subset.get('seed')}); ids in `eval/cadprompt/subset.json`), each part's "
            f"`{subset.get('prompt_file')}`. The dataset states no license; none of its files are in this repo "
            "(`eval/cadprompt/README.md`).", ""]
    commits = ", ".join(sorted({str(r.get("commit")) for r in rows}))
    models = ", ".join(sorted({str(r.get("model")) for r in rows}))
    together = ", ".join(sorted({str(r.get("concurrency")) for r in rows}))
    out += [f"{len(rows)} rows over {len({r['task'] for r in rows})} prompts; commit of the rows: {commits}; model: {models}; "
            f"Qwen requests at a time: {together}. One attempt per design, plus the usual single retry for a reply that "
            "doesn't parse.", ""]
    if truth:
        dropped = [r for r in truth if not r.get("built")]
        out += [f"Reference shapes: {len(truth) - len(dropped)} of {len(truth)} expert scripts built in our sandbox"
                + (": dropped " + "; ".join(f"{r['task']} ({str(r.get('error'))[:80]})" for r in dropped) if dropped else "")
                + ".", ""]
    out += ["Valid solid: exactly one closed solid. Chamfer distance: both shapes centered on their bounding-box center "
            "and scaled so the bounding-box diagonal is 1 (no rotation alignment), 2,048 surface points each (seed 0), "
            "the mean nearest-point distance in each direction, averaged. Lower is closer; it is only measured for "
            "designs that are a valid solid.", "",
            "| condition | metric | value | 95% CI | prompts |", "|---|---|---|---|---|"]
    fmt = lambda m, v: "n/a" if v is None else f"{v:.1%}" if "rate" in m else f"{v:.4f}" if "chamfer" in m else f"{v:,.1f}"  # noqa: E731
    for s in metrics.summarize(rows):
        ci = f"[{fmt(s['metric'], s['ci_lo'])}, {fmt(s['metric'], s['ci_hi'])}]" if s["ci_lo"] is not None else "n/a"
        out.append(f"| {s['condition']} | {s['metric']} | {fmt(s['metric'], s['value'])} | {ci} | {s['n_runs']} |")
    out += ["", "Why a design was not a valid solid:", ""]
    for condition in dict.fromkeys(r["condition"] for r in rows):
        tags = [f for f in metrics.failure_counts(rows) if f["condition"] == condition]
        out.append(f"- {condition}: " + (", ".join(f"{f['tag']} {f['count']}" for f in tags) or "none"))
    by = {(r["task"], r["condition"]): r.get("chamfer") for r in rows}
    both = [(by[(task, "grammar")], by[(task, "freeform")]) for task in sorted({r["task"] for r in rows})
            if by.get((task, "grammar")) is not None and by.get((task, "freeform")) is not None]
    if both:
        out += ["", f"Prompts where both modes gave a valid solid: {len(both)}; grammar closer on "
                    f"{sum(g < f for g, f in both)}, free-form closer on {sum(f < g for g, f in both)}."]
    grammar = [r for r in rows if r["condition"] == "grammar"]
    if grammar:
        kept_defaults = sum(r.get("picked_index") == 0 for r in grammar)
        out += ["", f"Grammar designs: the sweep kept the template's defaults for {kept_defaults} of "
                    f"{sum(r.get('picked_index') is not None for r in grammar)} designs that built; "
                    f"{sum(bool(r.get('valid_solid')) and not r.get('defaults_valid') for r in grammar)} built only at a "
                    "swept sample."]
    out += ["", ("Not comparable with the CADCodeVerify paper's numbers (it reports, for GPT-4 with CADCodeVerify, a "
                 "median point-cloud distance of 0.127 and a compile rate of 96.5%). Every way this setup differs:"), ""]
    out += [f"- {d}" for d in PAPER_DIFFERENCES] + [""]
    return out


def _overlap_section(rows: list[dict], s: dict) -> list[str]:
    out = ["## GPU/CPU overlap in live runs", "",
           "From the telemetry of every live run the API logged on the GX10 (replays skipped): the share of samples where "
           "the CPU cores were checking designs (checks_per_s > 0) and the GPU was generating at the same time "
           "(tok_per_s > 0). These are live demo and test runs, not a controlled overlapped-vs-sequential experiment.", "",
           "Source: `eval/results_final/overlap.csv`, rebuilt from `eval/results_final/overlap_samples.jsonl`, which "
           "`python eval/overlap.py --logs ~/caliper-api/artifacts/runs --db ~/caliper-api/caliper.db` extracted on the GX10. "
           "Every run used the ZenScreen request; the twin is whatever the live API had loaded at the time.", "",
           "| run | designers | length s | samples | both busy | CPU busy | GPU busy while CPU checks | finished |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        share = r["gpu_busy_while_cpu_share"]
        out.append(f"| {r['run_id']} | {r['n_designers']} | {r['run_length_s']:g} | {r['samples']} | "
                   f"{r['both_busy_share']:.0%} | {r['cpu_busy']} | {r['gpu_busy_while_cpu']}/{r['cpu_busy']}"
                   f"{f' = {share:.0%}' if share is not None else ''} | {r['finished']} |")
    out += ["", f"Across {s['runs']} runs: median {s['median']:.0%} (range {s['min']:.0%} to {s['max']:.0%}); pooled "
                f"{s['pooled_both']}/{s['pooled_cpu']} CPU-busy samples = {s['pooled']:.0%}.", ""]
    return out


def _readme(files: list[Path], commit: str) -> str:
    what = {
        "RESULTS.md": "every experiment's tables, with n, 95% intervals, commits, twin notes and sources",
        "CLAIMS.md": "the sentences the pitch and Devpost may use, each with its number, n, interval and source",
        "SUMMARY.md": "one page for judges: one line per experiment, then what didn't work and the limits",
        "summary.csv": "eval/metrics.py's summary over every experiment's rows (the Results tab shows it as a table)",
        "failures.csv": "first failing checks by experiment and condition",
        "overlap.csv": "GPU/CPU overlap per live run",
        "overlap_samples.jsonl": "the telemetry samples overlap.csv is computed from (extracted on the GX10)",
        "README.md": "this file",
    }
    lines = ["# eval/results_final", "",
             f"One generated results package (built at commit {commit}). Rebuild it with `python eval/build_final.py` from "
             "a clean checkout; don't edit these files by hand. The overlap samples come from the GX10's live run logs: "
             "re-extract them with `python eval/overlap.py --logs ~/caliper-api/artifacts/runs --db "
             "~/caliper-api/caliper.db` there.", "", "| file | what it is |", "|---|---|"]
    for f in files:
        lines.append(f"| {f.name} | {what.get(f.name, 'figure, copied from its result folder' if f.suffix == '.png' else '')} |")
    return "\n".join(lines) + "\n"


def build() -> int:
    from eval.run_eval import git_commit

    commit = git_commit() or "unknown"
    OUT.mkdir(parents=True, exist_ok=True)
    overnight = metrics.load_runs(OVERNIGHT / "runs.jsonl")
    v2 = metrics.load_runs(V2 / "runs.jsonl")
    newer = {exp: _found(exp) for exp in NEWER_LOOPS}
    full = _found(claims.FULL_LOOP)
    full_rows = [r for rows, _ in full for r in rows]
    timed, bench = _found(claims.TIMED), _found(claims.BENCHMARK)
    timed_rows = [r for rows, _ in timed for r in rows]
    bench_rows = [r for rows, _ in bench for r in rows]
    truth = _jsonl(EVAL / "results_e5" / "ground_truth.jsonl")

    # tables the Results tab shows
    every = (overnight + v2 + [r for hits in newer.values() for rows, _ in hits for r in rows] + full_rows
             + timed_rows + bench_rows)
    metrics.write_csv(OUT / "summary.csv", metrics.SUMMARY_COLUMNS, metrics.summarize(every))
    metrics.write_csv(OUT / "failures.csv", metrics.FAILURE_COLUMNS, metrics.failure_counts(every))
    runs = overlap.load(OUT)
    overlap_rows = overlap.write(runs, OUT) if runs else []
    overlap_summary = overlap.summary(overlap_rows) if overlap_rows else None

    for folder, names in FIGURES.items():
        for name in names:
            if (folder / name).exists():
                shutil.copy2(folder / name, OUT / name)
    for folder in sorted(EVAL.glob("results_r1*")) + sorted(EVAL.glob("results_v3*")):
        for png in folder.glob("fig_*.png"):
            shutil.copy2(png, OUT / png.name)

    # the v4 loop off vs on, drawn here from L5's rows
    figures.fig_loop_full([claims.full_loop_stats(full_rows, n) for n in claims.full_loop_sizes(full_rows)], OUT)

    # E4 and E5, drawn here from their rows (and E4's telemetry samples)
    # (inside a context, so their style doesn't leak into the figures drawn after them)
    with figures.plt.rc_context():
        figures._style()
        if timed_rows:
            figures.fig_e4_overlap(timed_rows, OUT, _jsonl(EVAL / "results_e4" / "telemetry.jsonl"))
        if bench_rows:
            figures.fig_e5_cadprompt(bench_rows, OUT)

    # the headline again, with review mode as a fourth panel when there are review sets
    review_points = _review_points(_reviews())
    if review_points:
        figures.fig_headline(overnight, OUT, reviews=review_points)

    src_overnight, src_v2 = _rel(OVERNIGHT / "runs.jsonl"), _rel(V2 / "runs.jsonl")
    lines = ["# Caliper results", "",
             f"Generated by eval/build_final.py at commit {commit}. Intervals are 95% bootstrap intervals over tasks "
             "(eval/metrics.py) unless a section says otherwise. Regenerate rather than edit.", ""]
    titles = {"E1": "E1 grammar vs free-form", "E2": "E2 sweep", "E3": "E3 designers"}
    for exp in ("E1", "E2", "E3", "L1"):
        rows = [r for r in overnight if r["experiment"] == exp]
        if exp == "L1" and rows:
            budgets = "/".join(f"{b:g}" for b in sorted({r["budget_s"] for r in rows}))
            title = f"L1 loop ({budgets} s, n={'/'.join(map(str, sorted({r['n'] for r in rows})))})"
        else:
            title = titles.get(exp, exp)
        lines += _section(title, ABOUT[exp], rows, src_overnight)
    lines += ["## Old vs new loop (n=1)", ""]
    for exp in ("L1N1", "L1n1v2"):
        lines += _section(exp, ABOUT[exp], [r for r in v2 if r["experiment"] == exp], src_v2, level="###")
    for exp, hits in newer.items():
        if hits:
            for rows, source in hits:
                lines += _section(exp, ABOUT[exp], rows, source)
        else:
            lines += [f"## {exp}", "", ABOUT[exp], "", "Running: its rows haven't been pushed yet.", ""]
    for rows, source in full:
        lines += _full_loop_section(rows, source)
    reviews = _reviews()
    for name, rows, source in reviews:
        lines += _review_section(name, rows, source)
    for rows, source in timed:
        lines += _timed_section(rows, source, _jsonl(EVAL / "results_e4" / "telemetry.jsonl"))
    if overlap_summary:
        lines += _overlap_section(overlap_rows, overlap_summary)
    for rows, source in bench:
        lines += _benchmark_section(rows, source, truth)
    have = {r["experiment"] for r in every}
    lines += ["## Cut / not run", ""] + [f"- **{what}:** {why}" for exp, what, why in CUT if exp not in have] + [""]
    (OUT / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")

    text = claims.build(
        overnight, src_overnight, commit, v2, src_v2,
        newer_loops=[(exp, rows, source) for exp, hits in newer.items() for rows, source in hits],
        full_loops=full, reviews=reviews, overlap=overlap_summary, overlap_source="eval/results_final/overlap.csv",
        review_left=_left_failing(reviews),
        timed=(timed_rows, timed[0][1]) if timed else None,
        benchmark=(bench_rows, bench[0][1], truth) if bench else None,
    )
    (OUT / "CLAIMS.md").write_text(text, encoding="utf-8")
    loops = v2 + [r for hits in newer.values() for rows, _ in hits for r in rows]
    (OUT / "SUMMARY.md").write_text(claims.summary(text, commit, _negatives(overnight, loops, reviews, full_rows)),
                                    encoding="utf-8")
    files = sorted(p for p in OUT.iterdir() if p.is_file() and p.name != "README.md") + [OUT / "README.md"]
    (OUT / "README.md").write_text(_readme(files, commit), encoding="utf-8")
    print(f"built {_rel(OUT)} at {commit}: {', '.join(p.name for p in files)}")
    return 0


if __name__ == "__main__":
    sys.exit(build())
