"""CLAIMS.md: the sentences the pitch may use, each with its number, n, 95% CI and source, all read from runs.jsonl."""
# usage: python eval/claims.py [--runs eval/results_overnight/runs.jsonl] [--out eval/results_overnight/CLAIMS.md]
# no number is typed here: counts come from the rows, rates and intervals from eval/metrics.py

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import metrics  # noqa: E402

DEFAULT_RUNS = ROOT / "eval" / "results_overnight" / "runs.jsonl"
# the old vs new fix loop, run separately with one designer
DEFAULT_LOOPS = ROOT / "eval" / "results_v2" / "runs.jsonl"
LOOP_VERSIONS = ("L1N1", "L1n1v2")
# the v4 loop off vs on at full size; its conditions are n<designers>_loop_off and n<designers>_loop_on
FULL_LOOP = "L5"
# kinds of kept patch that are exact fixes; every other kind is one of Qwen's
EXACT_KINDS = ("pose", "seat", "bridge", "sweep")


def _repairs(rows: list[dict], exp: str, cond: str = "loop_on") -> tuple[list[float], list[float]]:
    """Per task, with the loop on: lineages repaired to a pass, and lineages whose first template failed."""
    repaired: dict[str, float] = {}
    failing: dict[str, float] = {}
    for r in rows:
        if r["experiment"] != exp or r["condition"] != cond:
            continue
        for lin in r["lineages"]:
            its = lin["iterations"]
            if its and not its[0]["passed"]:
                failing[r["task"]] = failing.get(r["task"], 0.0) + 1
                fixed = lin["final"] == "passed" and its[-1]["iteration"] >= 1
                repaired[r["task"]] = repaired.get(r["task"], 0.0) + fixed
    tasks = sorted(failing)
    return [repaired[t] for t in tasks], [failing[t] for t in tasks]


def _kept_by(rows: list[dict], exp: str, cond: str = "loop_on") -> dict[str, int]:
    """With the loop on: how many kept patches each source made (pose, seat, bridge, sweep, or Qwen's kinds)."""
    by: dict[str, int] = {}
    for r in rows:
        if r["experiment"] != exp or r["condition"] != cond:
            continue
        for lin in r["lineages"]:
            for it in lin["iterations"]:
                if it.get("kept") and it.get("kept_by"):
                    by[it["kept_by"]] = by.get(it["kept_by"], 0) + 1
    return dict(sorted(by.items()))


def _same_first(a: list[dict], b: list[dict]) -> tuple[int, int]:
    """(pairs with the same iteration-0 fitness, pairs) over the task/seed/designer triples both sets ran."""
    def firsts(rows: list[dict]) -> dict:
        return {(r["task"], r["seed"], lin["designer_id"]): lin["iterations"][0]["fitness"]
                for r in rows for lin in r["lineages"] if lin["iterations"]}
    x, y = firsts(a), firsts(b)
    shared = sorted(set(x) & set(y))
    return sum(x[k] == y[k] for k in shared), len(shared)


def _pct(v) -> str:
    return "n/a" if v is None else f"{v:.0%}"


def _ci(s: dict, fmt=lambda v: f"{v:.1%}") -> str:
    return "no interval (1 task)" if s["ci_lo"] is None else f"[{fmt(s['ci_lo'])}, {fmt(s['ci_hi'])}]"


def _n(s: dict, what: str = "runs") -> str:
    return f"n = {s['n_runs']} {what} over {s['n_tasks']} tasks"


def _count(rows: list[dict], exp: str, cond: str, column: str) -> tuple[int, int]:
    group = [r for r in rows if r["experiment"] == exp and r["condition"] == cond]
    return sum(bool(r.get(column)) for r in group), len(group)


def _loop_sentence(rows: list[dict], source: str, versions: tuple[str, str] = LOOP_VERSIONS, later: str = "") -> str | None:
    """later: what to add when neither loop repaired anything and a loop measured afterwards did."""
    if any(not any(r["experiment"] == exp and r["condition"] == "loop_on" for r in rows) for exp in versions):
        return None
    old, new = (_repairs(rows, exp) for exp in versions)
    (r_old, f_old), (r_new, f_new) = (tuple(int(sum(x)) for x in pair) for pair in (old, new))
    _, old_lo, old_hi = metrics.bootstrap_ratio(*old)
    _, new_lo, new_hi = metrics.bootstrap_ratio(*new)
    solved = {exp: _count(rows, exp, "loop_on", "solved") for exp in versions}
    group = [r for r in rows if r["experiment"] == versions[1] and r["condition"] == "loop_on"]
    counts = sorted({r["n"] for r in group})
    designers = "/".join(map(str, counts)) + (" designer" if counts == [1] else " designers")
    budget = "/".join(f"{b:g}" for b in sorted({r["budget_s"] for r in group}))
    if r_new > r_old:
        verdict = "This suggests the new steps repair designs the old loop couldn't."
    elif r_new == r_old == 0:
        verdict = "Neither of these two loop versions turned a failing first template into a pass." + later
    else:
        verdict = "This suggests the new steps don't yet repair more than the old loop did."
    ci = lambda lo, hi: "no interval (one task)" if lo is None else f"[{lo:.0%}, {hi:.0%}]"  # noqa: E731
    (s_old, n_old), (s_new, n_new) = solved[versions[0]], solved[versions[1]]
    on = {exp: [r for r in rows if r["experiment"] == exp and r["condition"] == "loop_on"] for exp in versions}
    commits = {exp: sorted({str(r.get("commit")) for r in on[exp]}) for exp in versions}
    caveats = []
    if all(r.get("first_pass_iteration") == 0 for exp in versions for r in on[exp] if r.get("solved")):
        caveats.append("every solve in both came from a designer's first template")
    if commits[versions[0]] != commits[versions[1]]:
        differ = f"the two ran at different commits ({'/'.join(commits[versions[0]])} vs {'/'.join(commits[versions[1]])})"
        same, shared = _same_first(on[versions[0]], on[versions[1]])
        if shared and same == shared:
            caveats.append(f"{differ}, but all {shared} first templates give the same first result in both, so the gap "
                           "in runs solved is the repairs")
        elif r_new or r_old:
            # some of the gap is repairs, the rest is Qwen writing a different first template for the same seed
            caveats.append(f"{differ}, and {shared - same} of {shared} first templates give a different first result "
                           "for the same task and seed (Qwen sampling), so compare the repairs, not the gap in runs solved")
        else:
            caveats.append(f"{differ}, so a gap in runs solved comes from the first templates, not the loop")
    kept = _kept_by(rows, versions[1])
    if r_new and kept:
        caveats.append("patches the new loop kept, by who made them: " + ", ".join(f"{k} {v}" for k, v in kept.items()))
    caveat = f" Note: {'; '.join(caveats)}." if caveats else ""
    return (
        f"- **Old vs new fix loop ({versions[0]} vs {versions[1]}):** with {designers} and a {budget} s budget, "
        f"the new loop turned {r_new} of {f_new} failing first templates into a passing design; the old loop turned "
        f"{r_old} of {f_old}. Runs solved: {s_new}/{n_new} new, {s_old}/{n_old} old. {verdict}{caveat} "
        f"(n = {n_new} runs over {len({r['task'] for r in group})} tasks per loop, repair rate 95% CI {ci(new_lo, new_hi)} new "
        f"vs {ci(old_lo, old_hi)} old; source {source}, {' and '.join(versions)} loop_on, column lineages)"
    )


def _or_list(items) -> str:
    """"3", "3 or 4", "3, 4 or 6"."""
    items = [str(i) for i in items]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} or {items[-1]}"


def _who(kept: dict[str, int]) -> str:
    """"pose 3, seat 2, fix 1 (exact fixes 5, Qwen 1)" from kept patches counted by kind."""
    exact = sum(v for k, v in kept.items() if k in EXACT_KINDS)
    return f"{', '.join(f'{k} {v}' for k, v in kept.items())} (exact fixes {exact}, Qwen {sum(kept.values()) - exact})"


def full_loop_sizes(rows: list[dict]) -> list[int]:
    """The designer counts L5 ran with the loop on, smallest first."""
    found = {m.group(1) for r in rows if r["experiment"] == FULL_LOOP and (m := re.fullmatch(r"n(\d+)_loop_on", r["condition"]))}
    return sorted(int(n) for n in found)


def full_loop_stats(rows: list[dict], n: int) -> dict | None:
    """L5 with n designers, loop off vs on, counted on the task/seed pairs both arms finished."""
    off_c, on_c = f"n{n}_loop_off", f"n{n}_loop_on"

    def arm(cond: str) -> dict:
        return {(r["task"], r["seed"]): r for r in rows if r["experiment"] == FULL_LOOP and r["condition"] == cond}

    off, on = arm(off_c), arm(on_c)
    both = sorted(set(off) & set(on))
    if not both:
        return None
    off_rows, on_rows = [off[k] for k in both], [on[k] for k in both]
    pair = off_rows + on_rows
    t = {(s["condition"], s["metric"]): s for s in metrics.summarize(pair)}
    repaired, failing = _repairs(pair, FULL_LOOP, on_c)
    rate, lo, hi = metrics.bootstrap_ratio(repaired, failing)

    def first_passes(group: list[dict]) -> tuple[int, int]:
        # designers whose own first template passed, of all designers (one that never got a template counts as not)
        passed = sum(bool(lin["iterations"]) and bool(lin["iterations"][0]["passed"]) for r in group for lin in r["lineages"])
        return passed, sum(r["n"] for r in group)

    return {
        "n": n, "off": off_c, "on": on_c, "runs": len(both), "tasks": len({task for task, _ in both}),
        # runs whose partner in the other arm never finished (a session stopped early)
        "left_out": len(off) + len(on) - 2 * len(both),
        "solved_off": sum(bool(r.get("solved")) for r in off_rows), "solved_on": sum(bool(r.get("solved")) for r in on_rows),
        "s_off": t[(off_c, "solved_rate")], "s_on": t[(on_c, "solved_rate")],
        "repaired": int(sum(repaired)), "failing": int(sum(failing)), "repair_rate": rate, "repair_lo": lo, "repair_hi": hi,
        # loop-on runs whose first passing design came after a repair, not from a first template
        "late_solves": sum(bool(r.get("solved")) and (r.get("first_pass_iteration") or 0) >= 1 for r in on_rows),
        "kept": _kept_by(pair, FULL_LOOP, on_c),
        "patches": {k: sum((r.get("patch_outcomes") or {}).get(k, 0) for r in on_rows) for k in ("kept", "no_gain", "bad_patch")},
        "first_pass_off": first_passes(off_rows), "first_pass_on": first_passes(on_rows),
        "commits": sorted({str(r.get("commit")) for r in pair}),
        "budgets": sorted({r["budget_s"] for r in pair}),
    }


def _later_loop(full_loops: list[tuple[list[dict], str]] | None) -> str:
    """What an old loop that repaired nothing points on to: the v4 loop, when its rows show repairs."""
    for full_rows, _ in full_loops or []:
        stats = [full_loop_stats(full_rows, n) for n in full_loop_sizes(full_rows)]
        if any(s and s["repaired"] for s in stats):
            return f" The v4 loop, measured later, does repair designs ({FULL_LOOP})."
    return ""


def _full_loop_sentence(s: dict, source: str) -> str:
    who = "1 designer" if s["n"] == 1 else f"{s['n']} designers"
    budget = "/".join(f"{b:g}" for b in s["budgets"])
    a, b, runs, r, f = s["solved_off"], s["solved_on"], s["runs"], s["repaired"], s["failing"]
    if f == 0:
        lead, verdict = "no first template failed with the loop on, so there was nothing to repair", ""
    else:
        ci = "no interval (one task)" if s["repair_lo"] is None else f"95% CI [{s['repair_lo']:.0%}, {s['repair_hi']:.0%}]"
        lead = f"with the loop on, {r} of {f} failing first templates were repaired to a pass ({s['repair_rate']:.0%}, {ci})"
        if r and b > a:
            verdict = f" This suggests the v4 loop repairs designs: it added {b - a} solved run{'s' if b - a != 1 else ''}."
        elif r:
            verdict = " This suggests the v4 loop repairs designs, but it added no solved runs."
        else:
            verdict = " The v4 loop turned no failing first template into a pass."
    notes = []
    if b:
        notes.append(f"{s['late_solves']} of the {b} loop-on solves first passed after a repair")
    if s["kept"]:
        notes.append("patches kept, by who made them: " + _who(s["kept"]))
    (p_off, l_off), (p_on, l_on) = s["first_pass_off"], s["first_pass_on"]
    notes.append(f"first templates passing: {p_on}/{l_on} with the loop on, {p_off}/{l_off} with it off")
    notes.append(f"both arms ran at commit {s['commits'][0]}" if len(s["commits"]) == 1
                 else f"the rows span commits {'/'.join(s['commits'])}")
    if s["left_out"]:
        notes.append(f"{s['left_out']} run{'s' if s['left_out'] != 1 else ''} whose partner never finished left out")
    return (
        f"- **Fix loop v4, {who} (L5):** at a {budget} s budget, {lead}; runs solved: {b}/{runs} "
        f"({_pct(s['s_on']['value'])}) with the loop, {a}/{runs} ({_pct(s['s_off']['value'])}) without.{verdict} "
        f"Note: {'; '.join(notes)}. "
        f"(n = {runs} runs over {s['tasks']} tasks per condition, 95% CI {_ci(s['s_off'])} without vs {_ci(s['s_on'])} with; "
        f"source {source}, L5 {s['off']}/{s['on']}, columns solved and lineages)"
    )


def _r1_qwen_sentence(name: str, rows: list[dict], source: str, left: int | None) -> str:
    """Review mode with Qwen on top, on the designs the exact fixes left failing (maybe only some of them)."""
    fixed = [1.0 if r.get("result") == "passes" else 0.0 for r in rows]
    _, lo, hi = metrics.bootstrap_ratio(fixed, [1.0] * len(rows))
    ci = f", 95% CI [{lo:.0%}, {hi:.0%}]" if lo is not None else ""
    kinds = sorted({r["fixes"] for r in rows if r.get("fixes")})
    exact = f"{'/'.join(kinds)} + Qwen" if kinds and all(r.get("fixes") for r in rows) else "exact fixes + Qwen"
    calls = sum(r.get("qwen_calls") or 0 for r in rows)
    if left is None:
        of, partial = f"on {len(rows)} designs the exact fixes left failing", ""
    elif len(rows) < left:
        of = f"on {len(rows)} of the {left} designs the exact fixes left failing"
        partial = f" Partial: the batch stopped after {len(rows)} of {left} designs."
    else:
        of, partial = f"on the {left} designs the exact fixes left failing", ""
    commits = ", ".join(sorted({str(r.get("commit")) for r in rows}))
    # who finished each pass: the last fix kept before it passed
    passes = [r for r in rows if r.get("result") == "passes"]
    by_qwen = sum(1 for r in passes if [rd.get("kept") for rd in r.get("rounds") or [] if rd.get("kept")][-1:] == ["qwen"])
    if passes and by_qwen == len(passes):
        finished = ", each finished by a fix Qwen made"
    elif passes:
        finished = f", {by_qwen} of them finished by a fix Qwen made"
    else:
        finished = ""
    return (
        f"- **Review mode + Qwen ({name}):** {of}, review mode with Qwen as well ({exact}) turned {int(sum(fixed))} into "
        f"passing ones ({sum(fixed) / len(rows):.0%}{ci}){finished}, with {calls} Qwen calls.{partial} "
        f"(n = {len(rows)} designs, interval from resampling designs; commit {commits}; source {source}, column result)"
    )


def _r1_sentence(name: str, rows: list[dict], source: str, left: int | None = None) -> str:
    """Review mode on real failed designs: one row per design, result 'passes' when its fixes made it pass."""
    if rows and all(r.get("mode") == "qwen" for r in rows):
        return _r1_qwen_sentence(name, rows, source, left)
    fixed = [1.0 if r.get("result") == "passes" else 0.0 for r in rows]
    _, lo, hi = metrics.bootstrap_ratio(fixed, [1.0] * len(rows))
    real = [r for r in rows if r.get("placeholder_twin") is False]
    real_fixed = sum(r.get("result") == "passes" for r in real)
    by_device = sorted({r["device_id"] for r in real})
    # "no AI" only when the rows show it: every review made zero Qwen calls
    no_ai = all(r.get("qwen_calls") == 0 for r in rows)
    # fail closed: name the fixes and say "no AI" only when every row records them
    kinds = sorted({r["fixes"] for r in rows if r.get("fixes")})
    named = ["/".join(kinds)] if kinds and all(r.get("fixes") for r in rows) else []
    what = f"exact fixes ({', '.join(named + ['no AI'])})" if no_ai else f"fixes ({named[0]})" if named else "fixes"
    commits = ", ".join(sorted({str(r.get("commit")) for r in rows}))
    on_real = f"; {real_fixed} of {len(real)} on the real {'/'.join(d.upper() for d in by_device)} twin" if real else ""
    return (
        f"- **Review mode ({name}):** review mode's {what} turned {int(sum(fixed))} of {len(rows)} failing AI designs into "
        f"passing ones ({sum(fixed) / len(rows):.0%}, 95% CI [{lo:.0%}, {hi:.0%}]){on_real}. "
        f"(n = {len(rows)} designs, interval from resampling designs; commit {commits}; source {source}, column result)"
    )


TIMED = "E4"
BENCHMARK = "E5"
# under this share of the longer one, two wall times count as "about the same"
SAME_WITHIN = 0.05


def _paired(rows: list[dict], exp: str, a: str, b: str, column: str):
    """Mean of (b - a) for `column` over the task/seed pairs where both conditions have a value, with a 95%
    interval from resampling tasks; returns (mean, lo, hi, pairs)."""
    by = {(r["task"], r["seed"], r["condition"]): r.get(column) for r in rows if r["experiment"] == exp}
    num: dict[str, float] = {}
    den: dict[str, float] = {}
    for (task, seed, condition), value in by.items():
        other = by.get((task, seed, b))
        if condition == a and value is not None and other is not None:
            num[task] = num.get(task, 0.0) + (other - value)
            den[task] = den.get(task, 0.0) + 1
    tasks = sorted(num)
    value, lo, hi = metrics.bootstrap_ratio([num[t] for t in tasks], [den[t] for t in tasks])
    return value, lo, hi, int(sum(den.values()))


def timed_sentences(rows: list[dict], source: str) -> list[str]:
    """E4: GPU and CPU work overlapped vs in turns. Two sentences: the first result, and the whole run."""
    rows = [r for r in rows if r["experiment"] == TIMED]
    t = {(s["condition"], s["metric"]): s for s in metrics.summarize(rows)}
    need = [(c, m) for c in ("overlap_on", "overlap_off") for m in ("time_to_first_pass_s", "all_checked_s", "both_busy_share")]
    if any(k not in t or t[k]["value"] is None for k in need):
        return []
    sec = lambda v: f"{v:.0f}"  # noqa: E731
    on_first, off_first = t[("overlap_on", "time_to_first_pass_s")], t[("overlap_off", "time_to_first_pass_s")]
    on_all, off_all = t[("overlap_on", "all_checked_s")], t[("overlap_off", "all_checked_s")]
    (s_on, n_on), (s_off, n_off) = _count(rows, TIMED, "overlap_on", "solved"), _count(rows, TIMED, "overlap_off", "solved")
    designers = "/".join(map(str, sorted({r["n"] for r in rows})))
    tasks = len({r["task"] for r in rows})
    basis = f"n = {n_on} runs over {tasks} tasks per condition, {designers} designers, first templates only"

    diff, lo, hi, pairs = _paired(rows, TIMED, "overlap_on", "overlap_off", "time_to_first_pass_s")
    if diff is None:
        paired = ""
    else:
        word = "sooner" if diff >= 0 else "later"
        interval = "no interval (one task)" if lo is None else f"95% CI [{lo:.0f}, {hi:.0f}] s"
        sure = lo is not None and (lo > 0 or hi < 0)
        hedge = "" if sure or lo is None else "; the interval includes zero, so this suggests it and no more"
        paired = (f" In the {pairs} task/seed pairs where both found one, overlapping was {abs(diff):.0f} s {word} on "
                  f"average ({interval}{hedge}).")
    first = (
        f"- **Overlapped vs in turns ({TIMED}), first result:** with the GPU writing designs while the CPU cores check "
        f"them, the first passing design came after {sec(on_first['value'])} s on average; with the two in turns (every "
        f"design written first, then every check) it came after {sec(off_first['value'])} s.{paired} Runs with a "
        f"passing design: {s_on}/{n_on} overlapped, {s_off}/{n_off} in turns. "
        f"({basis}, 95% CI {_ci(on_first, sec)} vs {_ci(off_first, sec)} s over the runs that had one; source {source}, "
        f"{TIMED} overlap_on/overlap_off, column time_to_first_pass_s)"
    )

    a, b = on_all["value"], off_all["value"]
    gap, gap_lo, gap_hi, gap_pairs = _paired(rows, TIMED, "overlap_on", "overlap_off", "all_checked_s")
    if gap_lo is not None and gap_lo <= 0 <= gap_hi:
        # the pairs disagree on the sign, so no difference is claimed
        whole = (f"about the same either way: over the {gap_pairs} task/seed pairs the difference was {abs(gap):.0f} s "
                 f"(95% CI [{gap_lo:.0f}, {gap_hi:.0f}] s, which includes zero)")
    elif abs(a - b) <= SAME_WITHIN * max(a, b):
        whole = "about the same either way"
    else:
        interval = "" if gap_lo is None else f" (95% CI [{gap_lo:.0f}, {gap_hi:.0f}] s over the {gap_pairs} task/seed pairs)"
        whole = f"{abs(b - a):.0f} s {'sooner' if a < b else 'later'} overlapped{interval}"
    share = lambda c, m: _pct(t[(c, m)]["value"]) if (c, m) in t else "n/a"  # noqa: E731
    cpu_on = t.get(("overlap_on", "cpu_busy_share"), {}).get("value")
    # only say why when the rows show it: the same whole-run time, and the CPU cores busy in a small share of samples
    why = ""
    if whole.startswith("about") and cpu_on is not None and cpu_on < 0.5 and diff is not None and diff > 0:
        why = (" Writing the designs took most of each run and the checks little of it, so overlapping them brings the "
               "first result sooner, not the last one.")
    second = (
        f"- **Overlapped vs in turns ({TIMED}), whole run:** every first design was checked after {sec(a)} s overlapped "
        f"and {sec(b)} s in turns, {whole}. Both sides were busy at the same moment in "
        f"{share('overlap_on', 'both_busy_share')} of telemetry samples overlapped and "
        f"{share('overlap_off', 'both_busy_share')} in turns; the GPU was generating in "
        f"{share('overlap_on', 'gpu_busy_share')} and {share('overlap_off', 'gpu_busy_share')} of them, the CPU cores "
        f"were checking in {share('overlap_on', 'cpu_busy_share')} and {share('overlap_off', 'cpu_busy_share')}.{why} "
        f"({basis}, 95% CI {_ci(on_all, sec)} vs {_ci(off_all, sec)} s; source {source}, {TIMED} "
        f"overlap_on/overlap_off, columns all_checked_s and the busy shares)"
    )
    return [first, second]


def benchmark_sentences(rows: list[dict], source: str, truth: list[dict] | None = None) -> list[str]:
    """E5: the CADPrompt subset with no device. One sentence on valid solids, one on closeness to the expert's part."""
    rows = [r for r in rows if r["experiment"] == BENCHMARK]
    t = {(s["condition"], s["metric"]): s for s in metrics.summarize(rows)}
    need = [(c, "valid_solid_rate") for c in ("grammar", "freeform")]
    if any(k not in t for k in need):
        return []
    gv, fv = t[("grammar", "valid_solid_rate")], t[("freeform", "valid_solid_rate")]
    (g_ok, g_n), (f_ok, f_n) = _count(rows, BENCHMARK, "grammar", "valid_solid"), _count(rows, BENCHMARK, "freeform", "valid_solid")
    prompts = len({r["task"] for r in rows})
    dropped = sum(not r.get("built") for r in truth or [])
    left_out = (f" {dropped} of the {len(truth)} expert scripts did not build in our sandbox and "
                f"{'was' if dropped == 1 else 'were'} left out." if truth and dropped else "")
    differs = ("These are not comparable with the numbers in the CADCodeVerify paper: a different model (Qwen3.6-35B-A3B, "
               "run locally), our grammar and sweep, a subset of its prompts (40 of 200 at random, each in its version "
               "that states sizes), one attempt each, and our own normalization (bounding-box center and diagonal, no "
               "rotation alignment); eval/results_e5/RESULTS.md lists every difference. Grammar vs free-form on these "
               "same rows is E1 repeated on CADPrompt.")
    first = (
        f"- **Public benchmark, no device ({BENCHMARK}), valid solids:** on {prompts} prompts from the CADPrompt benchmark "
        f"(a random subset of its 200), {g_ok}/{g_n} grammar designs and {f_ok}/{f_n} free-form ones were one closed "
        f"solid ({_pct(gv['value'])} vs {_pct(fv['value'])}).{left_out} {differs} "
        f"(n = {prompts} prompts, one design each per mode, 95% CI {_ci(gv)} vs {_ci(fv)} over prompts; source {source}, "
        f"{BENCHMARK}, column valid_solid)"
    )
    gc, fc = t.get(("grammar", "chamfer_median")), t.get(("freeform", "chamfer_median"))
    if not gc or not fc or gc["value"] is None or fc["value"] is None:
        return [first]
    by = {(r["task"], r["condition"]): r.get("chamfer") for r in rows}
    both = [(by[(task, "grammar")], by[(task, "freeform")]) for task in sorted({r["task"] for r in rows})
            if by.get((task, "grammar")) is not None and by.get((task, "freeform")) is not None]
    closer = sum(g < f for g, f in both)
    num = lambda v: f"{v:.3f}"  # noqa: E731
    overlap = gc["ci_lo"] is None or fc["ci_lo"] is None or not (gc["ci_hi"] < fc["ci_lo"] or fc["ci_hi"] < gc["ci_lo"])
    verdict = " The intervals overlap, so neither mode is shown to be closer." if overlap else ""
    tg, tf = t.get(("grammar", "tokens_per_design")), t.get(("freeform", "tokens_per_design"))
    tokens = (f" A grammar design took {tg['value']:,.0f} tokens on average, a free-form one {tf['value']:,.0f}."
              if tg and tf and tg["value"] and tf["value"] else "")
    second = (
        f"- **Public benchmark, no device ({BENCHMARK}), closeness:** the median Chamfer distance to the part the "
        f"benchmark's expert script builds was {num(gc['value'])} for grammar designs and {num(fc['value'])} for free-form "
        f"ones (lower is closer; both shapes scaled to a bounding-box diagonal of 1).{verdict} On the {len(both)} prompts "
        f"where both modes gave a solid, the grammar design was the closer one on {closer}.{tokens} "
        f"(n = {gc['n_runs']} grammar and {fc['n_runs']} free-form designs that were a solid, 95% CI {_ci(gc, num)} vs "
        f"{_ci(fc, num)} over prompts; source {source}, {BENCHMARK}, column chamfer)"
    )
    return [first, second]


def _replay_note() -> list[str]:
    # replay mode now plays fixtures/demo_run.jsonl when it exists; say which real run it is, read from the file
    path = ROOT / "fixtures" / "demo_run.jsonl"
    if not path.exists():
        return []
    ids = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            ids.add(json.loads(line).get("run_id"))
        except ValueError:
            continue
    runs = ", ".join(sorted(i for i in ids if i))
    return [f"- Replay mode's numbers as a new result: fixtures/demo_run.jsonl is a recording of the live run {runs}, "
            "so quote that run from its own row in overlap.csv, not as a separate measurement."]


def _overlap_sentence(s: dict, source: str, controlled: bool = False) -> str:
    # controlled: the timed experiment has rows, so the sentence can point at it
    also = f"; {TIMED} is the controlled one" if controlled else ""
    return (
        f"- **GPU/CPU overlap (live runs):** across {s['runs']} live runs on the GX10, whenever the CPU cores were checking "
        f"designs, the GPU was also generating {s['median']:.0%} of the time (median; range {s['min']:.0%} to "
        f"{s['max']:.0%}; pooled {s['pooled_both']}/{s['pooled_cpu']} samples = {s['pooled']:.0%}). These are live demo "
        f"and test runs, not a controlled overlapped-vs-sequential experiment{also}. (n = {s['runs']} runs, {s['samples']} "
        f"telemetry samples; source {source}, column gpu_busy_while_cpu_share)"
    )


def build(
    rows: list[dict],
    source: str,
    commit: str,
    loop_rows: list[dict] | None = None,
    loop_source: str = "",
    *,
    newer_loops: list[tuple[str, list[dict], str]] | None = None,
    full_loops: list[tuple[list[dict], str]] | None = None,
    reviews: list[tuple[str, list[dict], str]] | None = None,
    overlap: dict | None = None,
    overlap_source: str = "",
    review_left: int | None = None,
    timed: tuple[list[dict], str] | None = None,
    benchmark: tuple[list[dict], str, list[dict]] | None = None,
) -> str:
    """newer_loops: (experiment, rows, source) compared with the old loop; full_loops: (rows, source) of L5, the v4
    loop off vs on; reviews: (name, rows, source) of R1 runs; timed: (rows, source) of E4; benchmark: (rows, source,
    ground-truth rows) of E5."""
    t = {(s["experiment"], s["condition"], s["metric"]): s for s in metrics.summarize(rows)}
    say, problems = [], []

    def has(*keys) -> bool:
        missing = [k for k in keys if k not in t]
        problems.extend(f"no rows for {' / '.join(k)}" for k in missing)
        return not missing

    if has(("E2", "sweep_off", "solved_rate"), ("E2", "sweep_on", "solved_rate")):
        off, on = t[("E2", "sweep_off", "solved_rate")], t[("E2", "sweep_on", "solved_rate")]
        (a, n_a), (b, n_b) = _count(rows, "E2", "sweep_off", "solved"), _count(rows, "E2", "sweep_on", "solved")
        verb = "doubled" if a and b == 2 * a else "changed"
        say.append(
            f"- **Sweep (E2):** letting a parameter sweep pick the numbers {verb} the runs that found a passing design, "
            f"from {a}/{n_a} ({_pct(off['value'])}) to {b}/{n_b} ({_pct(on['value'])}). "
            f"({_n(off)} per condition, 95% CI {_ci(off)} vs {_ci(on)}; source {source}, E2 sweep_off/sweep_on, column solved)"
        )

    e3 = [c for c in ("n1", "n4", "n16") if ("E3", c, "solved_rate") in t]
    if has(("E3", "n1", "solved_rate"), ("E3", "n4", "solved_rate")):
        one, four = t[("E3", "n1", "solved_rate")], t[("E3", "n4", "solved_rate")]
        tail = ""
        if "n16" in e3:
            sixteen = t[("E3", "n16", "solved_rate")]
            gain = "no further gain" if sixteen["value"] <= four["value"] else "a further gain"
            tail = f"; 16 designers gave {gain} ({_pct(sixteen['value'])}, 95% CI {_ci(sixteen)})"
        say.append(
            f"- **Parallel designers (E3):** going from 1 to 4 designers in parallel raised solved runs from "
            f"{_pct(one['value'])} to {_pct(four['value'])}{tail}. "
            f"({_n(one)} per point, 95% CI {_ci(one)} for 1 and {_ci(four)} for 4; source {source}, E3, column solved)"
        )

    keys = [("E1", c, m) for c in ("grammar", "freeform") for m in ("tokens_per_design", "seconds_per_design", "valid_solid_rate")]
    if has(*keys):
        gt, ft = t[("E1", "grammar", "tokens_per_design")], t[("E1", "freeform", "tokens_per_design")]
        gs, fs = t[("E1", "grammar", "seconds_per_design")], t[("E1", "freeform", "seconds_per_design")]
        gv, fv = t[("E1", "grammar", "valid_solid_rate")], t[("E1", "freeform", "valid_solid_rate")]
        num = lambda v: f"{int(v + 0.5):,}"  # noqa: E731
        say.append(
            f"- **Grammar vs free-form code (E1), cost:** with the CAD grammar a design took {num(gt['value'])} tokens and "
            f"{num(gs['value'])} s on average, against {num(ft['value'])} tokens and {num(fs['value'])} s for free-form "
            f"CadQuery code, about {ft['value'] / gt['value']:.1f}x the tokens. Other jobs shared the GX10 while E1 ran, "
            f"so compare the seconds only with each other. "
            f"({_n(gt, 'designs')} per mode, 95% CI {_ci(gt, num)} vs {_ci(ft, num)} tokens and "
            f"{_ci(gs, num)} vs {_ci(fs, num)} s; source {source}, E1, columns tokens_out and seconds)"
        )
        say.append(
            f"- **Grammar vs free-form code (E1), validity:** {_pct(gv['value'])} of grammar designs built a valid solid "
            f"against {_pct(fv['value'])} of free-form ones, which suggests the grammar helps; the intervals overlap, so it "
            f"is not proven. ({_n(gv, 'designs')} per mode, 95% CI {_ci(gv)} vs {_ci(fv)}; source {source}, E1, column "
            f"valid_solid)"
        )

    later = _later_loop(full_loops)

    if has(("L1", "loop_off", "solved_rate"), ("L1", "loop_on", "solved_rate")):
        off, on = t[("L1", "loop_off", "solved_rate")], t[("L1", "loop_on", "solved_rate")]
        (a, n_a), (b, n_b) = _count(rows, "L1", "loop_off", "solved"), _count(rows, "L1", "loop_on", "solved")
        budgets = sorted({r["budget_s"] for r in rows if r["experiment"] == "L1"})
        first = [r.get("first_pass_iteration") for r in rows if r["experiment"] == "L1" and r["condition"] == "loop_on" and r.get("solved")]
        where = " Every loop-on solve came from a designer's first template." if first and all(i == 0 for i in first) else ""
        added = "added no solves" if b <= a else f"added {b - a} solves"
        say.append(
            f"- **Fix loop (L1):** at a {' / '.join(f'{x:g}' for x in budgets)} s budget the first repair loop {added}: "
            f"{b}/{n_b} runs solved with it, {a}/{n_a} without.{where}{later if b <= a else ''} "
            f"({_n(on)} per condition, 95% CI {_ci(off)} without vs {_ci(on)} with; source {source}, L1 loop_off/loop_on, "
            f"columns solved and first_pass_iteration)"
        )

    sources = f"{source} ({len(rows)} rows)"
    if loop_rows:
        sentence = _loop_sentence(loop_rows, loop_source, later=later)
        if sentence:
            say.append(sentence)
            sources += f" and {loop_source} ({len(loop_rows)} rows)"
        else:
            problems.append(f"no loop_on rows for both {' and '.join(LOOP_VERSIONS)} in {loop_source}")
    before = None
    for exp, more, more_source in newer_loops or []:
        # a later loop version, against the same old loop rows
        sentence = _loop_sentence((loop_rows or []) + more, f"{loop_source} and {more_source}", (LOOP_VERSIONS[0], exp), later)
        if sentence:
            say.append(sentence)
            sources += f" and {more_source} ({len(more)} rows)"
        if before:
            # and against the version just before it, which is the closest comparison
            sentence = _loop_sentence(before[1] + more, f"{before[2]} and {more_source}", (before[0], exp), later)
            if sentence:
                say.append(sentence)
        before = (exp, more, more_source)
    for full_rows, full_source in full_loops or []:
        # the v4 loop off vs on, one sentence per designer count
        sentences = [_full_loop_sentence(s, full_source) for n in full_loop_sizes(full_rows)
                     if (s := full_loop_stats(full_rows, n))]
        say += sentences
        if sentences:
            sources += f" and {full_source} ({len(full_rows)} rows)"
        else:
            problems.append(f"no finished loop_off/loop_on pair for {FULL_LOOP} in {full_source}")
    for name, review_rows, review_source in reviews or []:
        say.append(_r1_sentence(name, review_rows, review_source, review_left))
        sources += f" and {review_source} ({len(review_rows)} rows)"
    if overlap:
        say.append(_overlap_sentence(overlap, overlap_source, bool(timed and timed_sentences(*timed))))
        sources += f" and {overlap_source} ({overlap['runs']} runs)"
    dont: list[str] = []
    if timed:
        sentences = timed_sentences(*timed)
        say += sentences
        if sentences:
            sources += f" and {timed[1]} ({len(timed[0])} rows)"
            if "about the same either way" in sentences[1]:
                dont.append(f"- \"Overlapping makes a run finish sooner.\" In {TIMED} the whole run took about the same "
                            "either way; what came sooner was the first passing design.")
        else:
            problems.append(f"no finished overlap_on/overlap_off rows for {TIMED} in {timed[1]}")
    if benchmark:
        sentences = benchmark_sentences(*benchmark)
        say += sentences
        if sentences:
            sources += f" and {benchmark[1]} ({len(benchmark[0])} rows)"
            dont.append(f"- That Caliper beats or matches any published CADPrompt number. {BENCHMARK} is our own setup "
                        "(see its sentence for every difference), and nobody else's method was run in it.")
        else:
            problems.append(f"no rows for both modes of {BENCHMARK} in {benchmark[1]}")

    # how many fit tasks each experiment has, counted from its rows
    tasks: dict[str, set] = {}
    for r in [*rows, *(loop_rows or []), *(r for _, more, _ in newer_loops or [] for r in more),
              *(r for full_rows, _ in full_loops or [] for r in full_rows)]:
        tasks.setdefault(r["experiment"], set()).add(r["task"])
    few = _or_list(sorted({len(v) for v in tasks.values()})) if tasks else "a few"

    lines = [
        "# What we can say",
        "",
        f"Generated by eval/claims.py at commit {commit} from {sources}. Every number here is read from those files; "
        "intervals are 95% bootstrap intervals over tasks (eval/metrics.py). Regenerate rather than edit.",
        "",
        "## Say",
        "",
        *say,
        "",
        f"With {few} fit tasks per experiment these results suggest; they don't prove.",
        "",
        "## Don't say",
        "",
        "- \"Every design is valid.\" Constrained decoding only guarantees the instructions (the JSON) follow the grammar; "
        "whether a design builds and fits is measured, and it often doesn't (see E1 valid_solid above).",
        f"- \"Proves\" about anything measured on {few} tasks. Say \"suggests\" or \"in our tests\".",
        "- Any number from fixtures/sample_events.jsonl, the old made-up replay built to develop the UI against: it was "
        "never measured.",
        *_replay_note(),
        *dont,
        "",
    ]
    if problems:
        lines += ["## Missing", "", *(f"- {p}: the matching sentence was left out" for p in problems), ""]
    return "\n".join(lines)


_BULLET = re.compile(r"^- \*\*(?P<label>.+?):\*\* (?P<body>.*) \((?P<n>n = [^;]*);.*\)$")
SUMMARY_MAX_LINES = 25


def summary(claims_text: str, commit: str, negatives: list[str]) -> str:
    """SUMMARY.md: CLAIMS.md's Say lines cut to one line each (number, n, interval), then the honest negatives."""
    bullets = []
    in_say = False
    for line in claims_text.splitlines():
        if line.startswith("## "):
            in_say = line == "## Say"
        m = _BULLET.match(line) if in_say else None
        if m:
            # the first sentence carries the number; the overlap line keeps its "not a controlled experiment"
            body = m["body"] if m["label"].startswith("GPU/CPU") else re.split(r"(?<=[.])\s+(?=[A-Z])", m["body"])[0]
            bullets.append((m["label"], f"- **{m['label']}:** {body} ({m['n']})"))

    # the "suggests" line as CLAIMS.md words it, with its own count of fit tasks
    suggests = next((line for line in claims_text.splitlines() if line.startswith("With ") and "fit tasks" in line),
                    "With few fit tasks per experiment these results suggest; they don't prove.")

    def page() -> list[str]:
        return [
            "# Caliper results on one page", "",
            f"Generated by eval/build_final.py at commit {commit} from CLAIMS.md. One line per experiment: the number, "
            f"its n and its 95% interval. {suggests}",
            "", *(b for _, b in bullets), "", "## What didn't work, and limits", "", *negatives, "",
            "Full tables: RESULTS.md. Wording we may use: CLAIMS.md.",
        ]

    # too long for a page: drop the older loop comparisons and review sets, the newest of each stays
    for prefix in ("Old vs new fix loop", "Review mode ("):
        while len(page()) > SUMMARY_MAX_LINES and sum(label.startswith(prefix) for label, _ in bullets) > 1:
            bullets.remove(next(b for b in bullets if b[0].startswith(prefix)))
    # still too long: these say less than the line next to them (each is still in CLAIMS.md), dropped in this order
    for label in ("Old vs new fix loop", "Grammar vs free-form code (E1), validity", "Review mode + Qwen",
                  f"Overlapped vs in turns ({TIMED}), whole run", f"Public benchmark, no device ({BENCHMARK}), valid solids"):
        if len(page()) > SUMMARY_MAX_LINES:
            bullets = [b for b in bullets if not b[0].startswith(label)]
    return "\n".join(page()) + "\n"


def main(argv: list[str] | None = None) -> int:
    from eval.run_eval import git_commit

    ap = argparse.ArgumentParser(description="Write CLAIMS.md: pitch-safe sentences from runs.jsonl.")
    ap.add_argument("--runs", default=str(DEFAULT_RUNS))
    ap.add_argument("--loops", default=str(DEFAULT_LOOPS), help="old vs new fix loop rows (skipped if missing)")
    ap.add_argument("--out", default=None, help="default: CLAIMS.md next to the runs file")
    args = ap.parse_args(argv)

    def where(p: Path) -> str:
        return str(p.relative_to(ROOT)).replace("\\", "/") if p.is_relative_to(ROOT) else str(p)

    runs, loops = Path(args.runs).resolve(), Path(args.loops).resolve()
    rows = metrics.load_runs(runs)
    loop_rows = metrics.load_runs(loops) if loops.exists() else None
    text = build(rows, where(runs), git_commit() or "unknown", loop_rows, where(loops))
    out = Path(args.out) if args.out else runs.parent / "CLAIMS.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
