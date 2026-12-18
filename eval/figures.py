"""Figures for the pitch from runs.jsonl: loop by iteration (L1), parallel designers (E3), sweep off/on (E2)."""
# usage: python eval/figures.py            (reads eval/results/runs.jsonl, writes fig_*.png next to it)

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import metrics  # noqa: E402

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
MUTED = "#52514e"
GRID = "#e4e3df"
BLUE = "#2a78d6"
ORANGE = "#eb6834"
# sized for a projector
FONT = 22
LABELS = {"loop_off": "Loop off", "loop_on": "Loop on", "sweep_off": "Template only", "sweep_on": "Template + sweep"}
STEPS = ("First template", "After 1 fix", "After 2 fixes", "After 3 fixes", "After 4 fixes", "After 5 fixes")


def _style() -> None:
    plt.rcParams.update({
        "font.size": FONT, "axes.titlesize": FONT + 6, "axes.labelsize": FONT, "xtick.labelsize": FONT,
        "ytick.labelsize": FONT, "legend.fontsize": FONT, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
        "ytick.color": MUTED, "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False,
        "axes.spines.left": False, "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "axes.axisbelow": True,
        "xtick.major.size": 0, "ytick.major.size": 0, "xtick.major.pad": 12, "ytick.major.pad": 8,
    })


def _table(rows: list[dict]) -> dict[tuple[str, str, str], dict]:
    return {(s["experiment"], s["condition"], s["metric"]): s for s in metrics.summarize(rows)}


def _conditions(rows: list[dict], experiment: str) -> list[str]:
    # only the conditions that have rows, in the order they were run
    seen: list[str] = []
    for r in rows:
        if r["experiment"] == experiment and r["condition"] not in seen:
            seen.append(r["condition"])
    return seen


def _errors(points: list[dict]) -> list[list[float]] | None:
    # no interval when there was only one task to resample
    if any(p["ci_lo"] is None for p in points):
        return None
    return [[p["value"] - p["ci_lo"] for p in points], [p["ci_hi"] - p["value"] for p in points]]


def _basis(points: list[dict], mark: str = "bars") -> str:
    p = points[0]
    ci = f"{mark}: 95% bootstrap interval over tasks" if p["ci_lo"] is not None else "one task, so no interval"
    return f"{p['n_tasks']} tasks, {p['n_runs']} runs per condition; {ci}"


def _top(p: dict) -> float:
    # where a value label can sit without touching the interval
    return p["ci_hi"] if p["ci_hi"] is not None else p["value"]


def _percent_axis(ax) -> None:
    ax.set_ylim(0, 1.08)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.yaxis.set_major_formatter(PercentFormatter(1.0))


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def fig_loop_by_iteration(rows: list[dict], out: Path) -> Path | None:
    table, conditions = _table(rows), _conditions(rows, "L1")
    if "loop_on" not in conditions:
        return None
    on = []
    while ("L1", "loop_on", f"pass_rate_iter_{len(on)}") in table:
        on.append(table[("L1", "loop_on", f"pass_rate_iter_{len(on)}")])
    xs = list(range(len(on)))

    fig, ax = plt.subplots(figsize=(13, 7.5))
    values = [p["value"] for p in on]
    if on[0]["ci_lo"] is not None:
        ax.fill_between(xs, [p["ci_lo"] for p in on], [p["ci_hi"] for p in on], color=BLUE, alpha=0.14, linewidth=0)
    ax.plot(xs, values, color=BLUE, linewidth=3.5, marker="o", markersize=13, markeredgecolor=SURFACE,
            markeredgewidth=2.5, label=LABELS["loop_on"], zorder=3)
    ax.annotate(f"{values[-1]:.0%}", (xs[-1], values[-1]), xytext=(14, 0), textcoords="offset points", va="center",
                color=INK, fontweight="bold")

    off = table.get(("L1", "loop_off", "pass_rate_iter_0"))
    if off is not None:
        # loop off stops at its first template, so its result is one level across the chart
        ax.axhline(off["value"], color=ORANGE, linewidth=3, linestyle=(0, (5, 4)), label=LABELS["loop_off"], zorder=2)
        # the label goes on the side of the line away from the loop-on curve's end
        below = off["value"] <= values[-1]
        ax.annotate(f"{off['value']:.0%}", (xs[-1], off["value"]), xytext=(14, -20 if below else 20),
                    textcoords="offset points", va="center", color=INK)

    ax.set_xticks(xs, STEPS[: len(xs)])
    ax.set_xlim(-0.25, xs[-1] + 0.45)
    _percent_axis(ax)
    ax.set_ylabel("Runs with a passing design")
    ax.set_title("The fix loop: passing designs by iteration", loc="left", pad=44, fontweight="bold")
    ax.text(0, 1.04, _basis([on[0]], "band"), transform=ax.transAxes, color=MUTED, fontsize=FONT - 4)
    ax.legend(loc="upper left", frameon=False)
    fig.tight_layout()
    return _save(fig, out / "fig_loop_by_iteration.png")


def fig_e3_parallel(rows: list[dict], out: Path) -> Path | None:
    table, conditions = _table(rows), _conditions(rows, "E3")
    if not conditions:
        return None
    n_of = {c: next(r["n"] for r in rows if r["experiment"] == "E3" and r["condition"] == c) for c in conditions}
    conditions.sort(key=lambda c: n_of[c])
    solved = [table[("E3", c, "solved_rate")] for c in conditions]
    times = [(c, table[("E3", c, "time_to_first_pass_s")]) for c in conditions]
    # a condition that solved nothing has no time to show
    times = [(c, t) for c, t in times if t["value"] is not None]

    fig, (left, right) = plt.subplots(1, 2, figsize=(16, 7))
    xs = list(range(len(conditions)))
    left.errorbar(xs, [p["value"] for p in solved], yerr=_errors(solved), color=BLUE, linewidth=3.5, marker="o",
                  markersize=13, markeredgecolor=SURFACE, markeredgewidth=2.5, capsize=7, elinewidth=2.5, zorder=3)
    for x, p in zip(xs, solved):
        left.annotate(f"{p['value']:.0%}", (x, _top(p)), xytext=(0, 12), textcoords="offset points", ha="center",
                      color=INK)
    left.set_xticks(xs, [str(n_of[c]) for c in conditions])
    left.set_xlim(-0.4, len(xs) - 0.4)
    _percent_axis(left)
    left.set_ylim(0, 1.2)
    left.set_xlabel("Designers in parallel")
    left.set_title("Tasks solved", loc="left", fontweight="bold")

    if times:
        tx = [conditions.index(c) for c, _ in times]
        points = [t for _, t in times]
        right.errorbar(tx, [p["value"] for p in points], yerr=_errors(points), color=BLUE, linewidth=3.5, marker="o",
                       markersize=13, markeredgecolor=SURFACE, markeredgewidth=2.5, capsize=7, elinewidth=2.5, zorder=3)
        for x, p in zip(tx, points):
            right.annotate(f"{p['value']:.0f} s", (x, _top(p)), xytext=(0, 12), textcoords="offset points",
                           ha="center", color=INK)
        right.set_ylim(0, max(_top(p) for p in points) * 1.25)
    right.set_xticks(xs, [str(n_of[c]) for c in conditions])
    right.set_xlim(-0.4, len(xs) - 0.4)
    right.set_xlabel("Designers in parallel")
    right.set_title("Seconds to first pass", loc="left", fontweight="bold")

    fig.text(0.02, 0.025, _basis(solved) + "; times are over solved runs only", color=MUTED, fontsize=FONT - 4)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    return _save(fig, out / "fig_e3_parallel.png")


def fig_e2_sweep(rows: list[dict], out: Path) -> Path | None:
    table, conditions = _table(rows), _conditions(rows, "E2")
    if not conditions:
        return None
    conditions.sort(key=lambda c: c != "sweep_off")
    points = [table[("E2", c, "solved_rate")] for c in conditions]

    fig, ax = plt.subplots(figsize=(12, 7.5))
    xs = list(range(len(conditions)))
    ax.bar(xs, [p["value"] for p in points], width=0.42, color=BLUE, yerr=_errors(points), capsize=8,
           error_kw={"elinewidth": 2.5, "ecolor": INK}, zorder=3)
    for x, p in zip(xs, points):
        ax.annotate(f"{p['value']:.0%}", (x, p["value"]), xytext=(34, 6), textcoords="offset points", color=INK,
                    fontweight="bold")
    ax.set_xticks(xs, [LABELS.get(c, c) for c in conditions])
    ax.set_xlim(-0.6, len(xs) - 0.4)
    _percent_axis(ax)
    ax.set_ylabel("Tasks solved")
    ax.set_title("Template only vs template + sweep", loc="left", pad=44, fontweight="bold")
    ax.text(0, 1.04, _basis(points), transform=ax.transAxes, color=MUTED, fontsize=FONT - 4)
    fig.tight_layout()
    return _save(fig, out / "fig_e2_sweep.png")


E1_LABELS = {"grammar": "Grammar + schema", "freeform": "Free-form CadQuery"}
E1_SHORT = {"grammar": "Grammar", "freeform": "Free-form"}
E1_COLORS = {"grammar": BLUE, "freeform": ORANGE}


def fig_e1_grammar(rows: list[dict], out: Path) -> Path | None:
    table, conditions = _table(rows), _conditions(rows, "E1")
    if not conditions:
        return None
    conditions.sort(key=lambda c: c != "grammar")
    rates = (("valid_solid_rate", "Valid solid"), ("solved_rate", "Passes all checks"))
    first = table[("E1", conditions[0], "solved_rate")]
    seeds = first["n_runs"] // first["n_tasks"]

    fig = plt.figure(figsize=(18, 9.5))
    grid = fig.add_gridspec(2, 2, width_ratios=(1.2, 1), hspace=0.75, wspace=0.3)
    left = fig.add_subplot(grid[:, 0])
    width = 0.36
    for i, c in enumerate(conditions):
        points = [table[("E1", c, m)] for m, _ in rates]
        xs = [k + (i - (len(conditions) - 1) / 2) * (width + 0.04) for k in range(len(rates))]
        left.bar(xs, [p["value"] for p in points], width=width, color=E1_COLORS.get(c, MUTED), yerr=_errors(points),
                 capsize=8, error_kw={"elinewidth": 2.5, "ecolor": INK}, label=E1_LABELS.get(c, c), zorder=3)
        for x, p in zip(xs, points):
            left.annotate(f"{p['value']:.0%}", (x, _top(p)), xytext=(0, 10), textcoords="offset points", ha="center",
                          color=INK, fontweight="bold")
    left.set_xticks(range(len(rates)), [label for _, label in rates])
    _percent_axis(left)
    left.set_ylim(0, 1.15)
    left.set_ylabel("Share of designs")

    # tokens and seconds have different units, so each gets its own chart
    cost = (("tokens_per_design", "Tokens per design", "{:,}"), ("seconds_per_design", "Seconds per design", "{:,} s"))
    for row, (metric, title, fmt) in enumerate(cost):
        ax = fig.add_subplot(grid[row, 1])
        points = [table[("E1", c, metric)] for c in conditions]
        ys = list(range(len(conditions)))
        errors = _errors(points)
        ax.barh(ys, [p["value"] for p in points], height=0.55, color=[E1_COLORS.get(c, MUTED) for c in conditions],
                xerr=errors, capsize=6, error_kw={"elinewidth": 2.5, "ecolor": INK}, zorder=3)
        for y, p in zip(ys, points):
            # halves round up: 4192.5 reads 4,193, not Python's round-to-even 4,192
            ax.annotate(fmt.format(int(p["value"] + 0.5)), (_top(p), y), xytext=(12, 0), textcoords="offset points",
                        va="center", color=INK, fontweight="bold")
        ax.set_yticks(ys, [E1_SHORT.get(c, c) for c in conditions])
        ax.invert_yaxis()
        ax.set_xlim(0, max(_top(p) for p in points) * 1.45)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", visible=True)
        ax.set_title(title, loc="left", fontweight="bold")

    fig.text(0.02, 0.965, "Grammar vs free-form CadQuery (E1)", fontsize=FONT + 6, fontweight="bold", va="top")
    fig.text(0.02, 0.905, f"{first['n_tasks']} fit tasks x {seeds} seeds, Qwen3.6-35B-A3B on the GX10", color=MUTED,
             va="top")
    handles, labels = left.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", bbox_to_anchor=(0.98, 0.975), ncol=2, frameon=False)
    fig.text(0.02, 0.02, _basis([first]) + "; grammar passes count its 64-sample sweep, free-form has one design",
             color=MUTED, fontsize=FONT - 6)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.78, bottom=0.14)
    return _save(fig, out / "fig_e1_grammar.png")


LOOP_VERSIONS = (("L1N1", "Old loop", ORANGE), ("L1n1v2", "New loop", BLUE))


def fig_loop_v1_v2(rows: list[dict], out: Path) -> Path | None:
    table = _table(rows)
    series = []
    for exp, label, color in LOOP_VERSIONS:
        points = []
        while (exp, "loop_on", f"pass_rate_iter_{len(points)}") in table:
            points.append(table[(exp, "loop_on", f"pass_rate_iter_{len(points)}")])
        if points:
            series.append((exp, label, color, points))
    if len(series) < 2:
        return None

    fig, ax = plt.subplots(figsize=(13, 7.5))
    for k, (_, label, color, points) in enumerate(series):
        # nudged apart so equal values don't hide each other; the old loop is dashed and drawn last, so a line
        # under the other one still shows
        dx = (k - (len(series) - 1) / 2) * 0.08
        xs = [i + dx for i in range(len(points))]
        ax.errorbar(xs, [p["value"] for p in points], yerr=_errors(points), color=color, linewidth=3.5, marker="o",
                    markersize=13, markeredgecolor=SURFACE, markeredgewidth=2.5, capsize=7, elinewidth=2.5,
                    label=label, linestyle=(0, (5, 4)) if k == 0 else "-", zorder=4 if k == 0 else 3)
        ax.annotate(f"{label.split()[0]} {points[-1]['value']:.0%}", (xs[-1], points[-1]["value"]),
                    xytext=(16, -22 if k == 0 else 22), textcoords="offset points", va="center", color=INK,
                    fontweight="bold")
    steps = max(len(points) for *_, points in series)
    ax.set_xticks(range(steps), STEPS[:steps])
    ax.set_xlim(-0.3, steps - 0.4)
    _percent_axis(ax)
    ax.set_ylabel("Runs with a passing design")
    ax.set_title("Fix loop, old vs new: passing designs by iteration", loc="left", pad=64, fontweight="bold")
    exp = series[0][0]
    designers = sorted({r["n"] for r in rows if r["experiment"] == exp})
    budgets = sorted({r["budget_s"] for r in rows if r["experiment"] == exp})
    noun = "designer" if designers == [1] else "designers"
    setting = f"loop on, {'/'.join(map(str, designers))} {noun}, {'/'.join(f'{b:g}' for b in budgets)} s budget"
    ax.text(0, 1.03, _basis([series[0][3][0]]) + "\n" + setting, transform=ax.transAxes, color=MUTED,
            fontsize=FONT - 6)
    ax.legend(loc="upper right", frameon=False)
    fig.tight_layout()
    return _save(fig, out / "fig_loop_v1_v2.png")


HEADLINE_TITLE = "Caliper on one ASUS GX10: measured, 95% CIs over tasks"
# the headline is for the Devpost page: white, 1600 x 600 px, still readable at half size
HEADLINE_STYLE = {
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white", "font.size": 17,
    "axes.titlesize": 18, "axes.labelsize": 16, "xtick.labelsize": 16, "ytick.labelsize": 15, "text.color": INK,
    "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "axes.grid": True,
    "axes.grid.axis": "y", "grid.color": GRID, "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0,
    "xtick.major.pad": 8,
}


def _n_line(p: dict, what: str = "runs") -> str:
    return f"n = {p['n_runs']} {what} ({p['n_tasks']} tasks x {p['n_runs'] // p['n_tasks']} seeds)"


def _whisker_bars(ax, points: list[dict], labels: list[str], colors: list[str], fmt) -> None:
    xs = list(range(len(points)))
    ax.bar(xs, [p["value"] for p in points], width=0.55, color=colors, yerr=_errors(points), capsize=8,
           error_kw={"elinewidth": 2.2, "ecolor": INK}, zorder=3)
    for x, p in zip(xs, points):
        ax.annotate(fmt(p["value"]), (x, _top(p)), xytext=(0, 8), textcoords="offset points", ha="center",
                    color=INK, fontweight="bold")
    ax.set_xticks(xs, labels)
    ax.set_xlim(-0.6, len(xs) - 0.4)


def fig_loop_full(stats: list[dict], out: Path) -> Path | None:
    """L5: runs solved with the v4 loop off and on, one panel per designer count (stats from claims.full_loop_stats)."""
    stats = [s for s in stats if s]
    if not stats:
        return None
    with plt.rc_context():
        _style()
        fig, axes = plt.subplots(1, len(stats), figsize=(8 * len(stats), 7.5), squeeze=False)
        for ax, s in zip(axes[0], stats):
            _whisker_bars(ax, [s["s_off"], s["s_on"]], ["Loop off", "Loop on"], [ORANGE, BLUE], lambda v: f"{v:.0%}")
            _percent_axis(ax)
            ax.set_ylim(0, 1.2)
            who = "1 designer" if s["n"] == 1 else f"{s['n']} designers"
            ax.set_title(f"Runs solved, {who}", loc="left", fontweight="bold")
            # what the loop did to the designs that started out failing, in counts
            repaired = (f"Loop on repaired {s['repaired']} of {s['failing']} failing first templates" if s["failing"]
                        else "No first template failed with the loop on")
            ax.set_xlabel(f"{repaired}\n{s['solved_off']}/{s['runs']} runs solved off, {s['solved_on']}/{s['runs']} on",
                          labelpad=14, fontsize=FONT - 3)
        first = stats[0]
        ci = "bars: 95% bootstrap interval over tasks" if first["s_on"]["ci_lo"] is not None else "one task, so no interval"
        fig.text(0.02, 0.025, f"L5, the v4 fix loop: {first['tasks']} tasks, {first['runs']} runs per arm; {ci}",
                 color=MUTED, fontsize=FONT - 4)
        fig.tight_layout(rect=(0, 0.07, 1, 1))
        return _save(fig, out / "fig_loop_v4.png")


def fig_headline(rows: list[dict], out: Path, reviews: list[dict] | None = None) -> Path | None:
    """reviews: one point per review set (label, value, ci_lo, ci_hi, n) for a fourth panel; none, three panels."""
    table = _table(rows)
    e2 = [table.get(("E2", c, "solved_rate")) for c in ("sweep_off", "sweep_on")]
    e1 = [table.get(("E1", c, "tokens_per_design")) for c in ("grammar", "freeform")]
    designers = _conditions(rows, "E3")
    n_of = {c: next(r["n"] for r in rows if r["experiment"] == "E3" and r["condition"] == c) for c in designers}
    designers.sort(key=lambda c: n_of[c])
    e3 = [table.get(("E3", c, "solved_rate")) for c in designers]
    # all three panels or none: a partial headline would read as the whole story
    if not designers or None in e2 + e1 + e3:
        return None

    with plt.rc_context(HEADLINE_STYLE):
        if reviews:
            fig, (a, b, c, d) = plt.subplots(1, 4, figsize=(21, 6))
            fig.subplots_adjust(left=0.04, right=0.99, top=0.8, bottom=0.25, wspace=0.3)
        else:
            fig, (a, b, c) = plt.subplots(1, 3, figsize=(16, 6))
            fig.subplots_adjust(left=0.05, right=0.985, top=0.8, bottom=0.25, wspace=0.28)
        _whisker_bars(a, e2, ["Template\nonly", "Template\n+ sweep"], [ORANGE, BLUE], lambda v: f"{v:.0%}")
        _percent_axis(a)
        a.set_ylim(0, 1.15)
        a.set_title("Tasks solved: parameter sweep", loc="left", fontweight="bold")

        xs = list(range(len(designers)))
        b.errorbar(xs, [p["value"] for p in e3], yerr=_errors(e3), fmt="o", color=BLUE, markersize=12,
                   markeredgecolor="white", markeredgewidth=2, capsize=8, elinewidth=2.2, ecolor=INK, zorder=3)
        # beside the point, so a label can't be read as the top of its interval
        for x, p in zip(xs, e3):
            b.annotate(f"{p['value']:.0%}", (x, p["value"]), xytext=(12, 0), textcoords="offset points", va="center",
                       color=INK, fontweight="bold")
        b.set_xticks(xs, [str(n_of[d]) for d in designers])
        b.set_xlim(-0.5, len(xs) - 0.3)
        _percent_axis(b)
        b.set_ylim(0, 1.15)
        b.set_xlabel("Designers in parallel")
        b.set_title("Tasks solved: parallel designers", loc="left", fontweight="bold")

        _whisker_bars(c, e1, ["Grammar", "Free-form\nCadQuery"], [BLUE, ORANGE], lambda v: f"{int(v + 0.5):,}")
        c.set_ylim(0, max(_top(p) for p in e1) * 1.2)
        c.set_title("Tokens per design", loc="left", fontweight="bold")

        # each panel's n under it, in figure coordinates so every caption sits on one line
        for ax, p, what in ((a, e2[0], "runs each"), (b, e3[0], "runs per point"), (c, e1[0], "designs each")):
            box = ax.get_position()
            fig.text((box.x0 + box.x1) / 2, 0.035, _n_line(p, what), ha="center", color=MUTED, fontsize=15)
        if reviews:
            # failing AI designs that review mode's fixes turned into passing ones, one bar per set of fixes
            _whisker_bars(d, reviews, [p["label"] for p in reviews], [BLUE] * len(reviews), lambda v: f"{v:.0%}")
            _percent_axis(d)
            d.set_ylim(0, 1.15)
            d.set_title("Review mode: designs fixed", loc="left", fontweight="bold")
            box = d.get_position()
            sizes = sorted({p["n"] for p in reviews})
            fig.text((box.x0 + box.x1) / 2, 0.035, f"n = {'/'.join(map(str, sizes))} failing designs, CI over designs",
                     ha="center", color=MUTED, fontsize=15)
        fig.text(0.012, 0.95, HEADLINE_TITLE, fontsize=22, fontweight="bold", va="top")
        out.mkdir(parents=True, exist_ok=True)
        path = out / "fig_headline.png"
        # 16 x 6 in at 100 dpi is exactly 1600 x 600 px (2100 x 600 with the review panel)
        fig.savefig(path, dpi=100)
        plt.close(fig)
    return path


E4_LABELS = {"overlap_on": "Overlapped: GPU and CPU together", "overlap_off": "In turns: all designs, then all checks"}
E4_SHORT = {"overlap_on": "Overlapped", "overlap_off": "In turns"}
E4_COLORS = {"overlap_on": BLUE, "overlap_off": ORANGE}
E4_MEASURES = (("time_to_first_pass_s", "First passing\ndesign"), ("all_checked_s", "Every first design\nchecked"))


def e4_pair(telemetry: list[dict]) -> dict[str, dict] | None:
    """One task and seed that has a watched run in both conditions: the first in the order they were run."""
    seen: dict[tuple, dict[str, dict]] = {}
    for line in telemetry:
        if line.get("experiment") == "E4" and line.get("samples"):
            seen.setdefault((line["task"], line["seed"]), {})[line["condition"]] = line
    return next((pair for pair in seen.values() if set(pair) >= set(E4_LABELS)), None)


def fig_e4_overlap(rows: list[dict], out: Path, telemetry: list[dict] | None = None) -> Path | None:
    """E4: seconds to the first passing design and until every first design is checked, overlapped vs in turns;
    next to it one task's real telemetry in both conditions (tokens/s and checks/s, each on its own axis)."""
    table = _table(rows)
    conditions = [c for c in E4_LABELS if ("E4", c, "all_checked_s") in table]
    if len(conditions) < 2:
        return None
    pair = e4_pair(telemetry or [])

    fig = plt.figure(figsize=(21 if pair else 12, 9))
    grid = fig.add_gridspec(4, 2 if pair else 1, width_ratios=[1, 1.15] if pair else [1], hspace=0.6, wspace=0.16,
                            left=0.06, right=0.98, top=0.78, bottom=0.2)
    ax = fig.add_subplot(grid[:, 0])
    width = 0.36
    for j, c in enumerate(conditions):
        points = [table.get(("E4", c, metric)) for metric, _ in E4_MEASURES]
        xs = [i + (j - 0.5) * (width + 0.03) for i in range(len(points))]
        shown = [(x, p) for x, p in zip(xs, points) if p and p["value"] is not None]
        ax.bar([x for x, _ in shown], [p["value"] for _, p in shown], width=width, color=E4_COLORS[c], label=E4_LABELS[c],
               yerr=_errors([p for _, p in shown]), capsize=7, error_kw={"elinewidth": 2.5, "ecolor": INK}, zorder=3)
        for x, p in shown:
            ax.annotate(f"{p['value']:.0f} s", (x, _top(p)), xytext=(0, 8), textcoords="offset points", ha="center",
                        color=INK, fontweight="bold")
    ax.set_xticks(range(len(E4_MEASURES)), [label for _, label in E4_MEASURES])
    ax.set_xlim(-0.6, len(E4_MEASURES) - 0.4)
    ax.set_ylabel("Seconds from the start of the run")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.13), frameon=False, ncols=1, borderaxespad=0, handlelength=1.2)
    done = table[("E4", conditions[0], "all_checked_s")]
    basis = (f"{done['n_tasks']} tasks, {done['n_runs']} runs per condition, 8 designers; bars: 95% bootstrap interval over "
             "tasks; first pass is over the runs that had one") if done["ci_lo"] is not None else (
             f"{done['n_tasks']} task, {done['n_runs']} run per condition, so no interval")
    fig.text(0.06, 0.03, basis, color=MUTED, fontsize=FONT - 6)
    fig.text(0.06, 0.96, "Overlapped vs in turns (E4)", fontsize=FONT + 6, fontweight="bold", va="top")

    if pair:
        end = max(line["samples"][-1][0] for line in pair.values())
        strips = [(c, kind) for c in E4_LABELS for kind in ("tok", "chk")]
        # one scale per measure, so the two conditions' strips can be read against each other
        peak = {kind: max(max((s[col] for s in line["samples"]), default=0) for line in pair.values())
                for kind, col in (("tok", 1), ("chk", 2))}
        for row, (c, kind) in enumerate(strips):
            strip = fig.add_subplot(grid[row, 1])
            samples = pair[c]["samples"]
            ts = [s[0] for s in samples]
            values = [s[1] if kind == "tok" else s[2] for s in samples]
            strip.fill_between(ts, values, color=E4_COLORS[c], alpha=0.18, linewidth=0, zorder=2)
            strip.plot(ts, values, color=E4_COLORS[c], linewidth=2, zorder=3)
            written = [e[0] for e in pair[c]["events"] if e[1] == "template_ready"]
            if written:
                # when the last designer's template arrived: checks before it are the overlap
                strip.axvline(max(written), color=INK, linewidth=1.5, linestyle=(0, (4, 3)), zorder=4)
                if kind == "tok":
                    # above the strip, so it never sits on the line
                    strip.annotate("last design written", (max(written), 1.0), xycoords=("data", "axes fraction"),
                                   xytext=(0, 6), textcoords="offset points", ha="right", va="bottom", color=MUTED,
                                   fontsize=FONT - 7)
            strip.set_xlim(0, end * 1.01)
            strip.set_ylim(0, max(peak[kind], 1) * 1.15)
            strip.set_yticks([0, round(peak[kind])] if peak[kind] > 0 else [0])
            strip.tick_params(axis="y", labelsize=FONT - 7)
            strip.tick_params(axis="x", labelsize=FONT - 6, labelbottom=row == len(strips) - 1)
            what = "GPU: tokens per second" if kind == "tok" else "CPU: checks per second"
            strip.set_title(f"{E4_SHORT[c]} · {what}", loc="left", fontsize=FONT - 5, color=INK, pad=6)
            if row == len(strips) - 1:
                strip.set_xlabel("Seconds from the start of the run", fontsize=FONT - 5)
        one = next(iter(pair.values()))
        fig.text(0.535, 0.96, f"One task, both ways: {one['task']}, seed {one['seed']}", fontsize=FONT - 2,
                 fontweight="bold", va="top")
    return _save(fig, out / "fig_e4_overlap.png")


E5_LABELS = {"grammar": "Grammar\n+ sweep", "freeform": "Free-form\nCadQuery"}


def fig_e5_cadprompt(rows: list[dict], out: Path) -> Path | None:
    """E5: on the CADPrompt subset, how many designs are one closed solid and how close each is to the expert's part."""
    import numpy as np

    table = _table(rows)
    conditions = [c for c in E5_LABELS if ("E5", c, "valid_solid_rate") in table]
    if not conditions:
        return None
    fig, (a, b) = plt.subplots(1, 2, figsize=(17, 8.5), gridspec_kw={"width_ratios": [1, 1.25]})
    fig.subplots_adjust(left=0.07, right=0.98, top=0.78, bottom=0.31, wspace=0.2)
    valid = [table[("E5", c, "valid_solid_rate")] for c in conditions]
    xs = list(range(len(conditions)))
    a.bar(xs, [p["value"] for p in valid], width=0.42, color=[E1_COLORS[c] for c in conditions], yerr=_errors(valid),
          capsize=8, error_kw={"elinewidth": 2.5, "ecolor": INK}, zorder=3)
    for x, p in zip(xs, valid):
        a.annotate(f"{p['value']:.0%}", (x, p["value"]), xytext=(38, 6), textcoords="offset points", color=INK, fontweight="bold")
    a.set_xticks(xs, [E5_LABELS[c] for c in conditions])
    a.set_xlim(-0.6, len(xs) - 0.4)
    _percent_axis(a)
    a.set_title("Designs that are one closed solid", loc="left", fontsize=FONT, fontweight="bold", pad=14)

    rng = np.random.default_rng(0)
    ticks = []
    for x, c in zip(xs, conditions):
        scores = [r["chamfer"] for r in rows if r["experiment"] == "E5" and r["condition"] == c and r.get("chamfer") is not None]
        median = table.get(("E5", c, "chamfer_median"))
        # every prompt's own score, spread sideways so they don't hide each other
        b.scatter(x + rng.uniform(-0.16, 0.16, len(scores)), scores, s=70, color=E1_COLORS[c], alpha=0.45, linewidths=0, zorder=2)
        if median and median["value"] is not None:
            errors = _errors([median])
            b.errorbar([x], [median["value"]], yerr=errors, fmt="_", color=INK, markersize=46, markeredgewidth=3.5,
                       capsize=8, elinewidth=2.5, zorder=4)
        # the number goes under the column, clear of the dots
        ticks.append(E5_LABELS[c] + (f"\nmedian {median['value']:.3f}\nn = {len(scores)}" if median and median["value"] is not None else ""))
    b.set_xticks(xs, ticks)
    b.set_xlim(-0.6, len(xs) - 0.4)
    b.set_ylim(0, None)
    b.set_ylabel("Chamfer distance (lower is closer)")
    b.set_title("Distance to the expert's part", loc="left", fontsize=FONT, fontweight="bold", pad=14)
    n = valid[0]["n_tasks"]
    fig.text(0.07, 0.03, f"{n} CADPrompt prompts, one design each per mode; bars and whiskers: 95% bootstrap interval over prompts.\n"
             "Each dot is one design that is a closed solid; distance is between shapes scaled to a bounding-box diagonal of 1.",
             color=MUTED, fontsize=FONT - 6, va="bottom", linespacing=1.4)
    fig.text(0.07, 0.95, "Public CAD benchmark subset, no device (E5)", fontsize=FONT + 6, fontweight="bold", va="top")
    return _save(fig, out / "fig_e5_cadprompt.png")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Draw the result figures from runs.jsonl.")
    ap.add_argument("--runs", default=str(metrics.RESULTS / "runs.jsonl"))
    ap.add_argument("--out-dir", default=str(metrics.RESULTS))
    args = ap.parse_args(argv)

    runs = Path(args.runs)
    if not runs.exists():
        print(f"{runs} doesn't exist yet; run eval/run_eval.py first")
        return 1
    rows = metrics.load_runs(runs)
    _style()
    for draw in (fig_loop_by_iteration, fig_e3_parallel, fig_e2_sweep, fig_e1_grammar, fig_headline, fig_loop_v1_v2):
        path = draw(rows, Path(args.out_dir))
        # nothing is drawn for an experiment that has no rows
        print(f"wrote {path}" if path else f"skipped {draw.__name__}: no rows for it in {runs.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
