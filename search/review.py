"""Review mode (CALIPER_08): check an existing design, ask the recommender for fixes, prove each fix, and chain
the best proven one into the next round."""

import asyncio
import logging
import math
import re
import secrets
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from agents import recommender
from checks.pool import make_pool
from checks.render import render_views
from grammar.patch import PatchError, PatchOp, Recommendation, apply_patch
from grammar.schema import DesignTemplate
from llm.client import LLMError, chat_json
from search.diagnose import (
    SEAT_CHECKS,
    POSE_CHECKS,
    bridge_plan,
    bridge_recommendation,
    pose_plan,
    pose_recommendation,
    collision_report,
    seat_plan,
    seat_recommendation,
)
from search.fitness import HARD_CHECKS, first_failure
from search.imported import IMPORT_ACTIONS, is_imported, port_cut_recommendations
# the loop's own pieces, so "proven" here means exactly what "kept" means there
from search.loop import (
    _SOLIDS,
    CRITIC_PNG_SIZE,
    NO_SET_PARAM,
    STRUCTURAL_ACTIONS,
    _better,
    _centered,
    _pieces,
    _PoolBox,
    explain_pieces,
)
from search.sweep import SweepResult, range_recommendations, sweep
from twins.models import ConstraintSheet, DeviceTwin

log = logging.getLogger("caliper.review")
ROOT = Path(__file__).resolve().parents[1]
# one seed for every sweep, so a patch is judged on the same samples as the design it changes
SEED = 0
# what each check's miss is measured in (search/fitness.py's violation numbers)
UNITS = {
    "bed_fit": "mm over the bed",
    "size": "mm off the size asked for",
    "sizes": "mm off the sizes asked for",
    "collision": "mm3",
    "clearance": "mm short",
    "supported": "% short",
    "orientation": "deg off",
    "retained": "% short",
    "ports_open": "mm3",
    "stable": "mm short",
    "printable": "% over the limit",
}
COVERED = "not swept: already covered by the sweep"
# review rounds can't set_param: a value inside a param's range is one the sweep already tried
REVIEW_ACTIONS = NO_SET_PARAM
# after a round with no gain: one round that may only change the ops
Verdict = Literal["proven_fix", "improves", "no_gain", "bad_patch"]
_RANK = {"proven_fix": 0, "improves": 1, "no_gain": 2, "bad_patch": 3}
_CLAMPED = re.compile(r"clamped to (-?[\d.]+(?:e[-+]?\d+)?)")
_MOVED = re.compile(r"default .* moved into the new range, now (-?[\d.]+)")


class Measure(BaseModel):
    """The best sample of one sweep, in plain numbers."""

    checks_passed: int
    checks_total: int
    # a check name, or "passed"
    first_failure: str
    # the miss in `unit`; None when it passed or the check has no number
    violation: float | None
    unit: str
    reason: str
    # separate solids, when it doesn't build because pieces don't touch
    pieces: int | None
    grams: float | None
    samples_passed: int
    samples: int
    params: dict[str, float]


class ReviewedFix(BaseModel):
    kind: str
    issue: str
    evidence: str
    expected: str
    confidence: float
    change: PatchOp
    verdict: Verdict
    # e.g. "collision 5,240 -> 1,490 mm3; checks passed 2/10 -> 2/10"
    before_after: str
    after: Measure | None
    error: str | None = None
    # what apply_patch changed on its own, e.g. a clamped value
    notes: list[str] = []
    # the patched design with its best sample's values as defaults (proven_fix and improves only)
    template: DesignTemplate | None = None
    # True when it wasn't swept: a set_param inside the param's range, which the sweep already covered
    skipped: bool = False
    # who proposed it: Qwen, the sweep's own samples (a set_range past the bound that tracks the miss),
    # the seat (the device moved along Z onto the part, measured), the bridge (a box joining two pieces)
    # or the pose (the device turned to the asked tilt, then seated)
    source: Literal["qwen", "sweep", "seat", "bridge", "pose", "cut"] = "qwen"


class ReviewRound(BaseModel):
    round: int
    baseline: Measure
    summary: str = ""
    # proven_fix first, then improves, then the rest; best first within each
    fixes: list[ReviewedFix] = []
    # the fix carried on: into the next round, or as the chain's last step; None when nothing improved
    applied: ReviewedFix | None = None
    qwen_calls: int = 0
    error: str | None = None
    # the escalation round after one with no gain: ops changes only
    structural: bool = False
    allowed_actions: list[str] = []
    # replies refused (e.g. an action outside allowed_actions) and asked again
    rejected_replies: int = 0
    # for a design that collides: which pieces overlap the device, where, and by how much (sent to Qwen)
    collision_report: str | None = None
    # what seating the device along Z measured (for supported, collision and retained failures)
    seat_note: str | None = None
    # what bridging separate pieces measured (for an output that isn't one solid)
    bridge_note: str | None = None
    # what turning the device to the asked tilt measured (for orientation failures)
    pose_note: str | None = None


class ReviewResult(BaseModel):
    # the design as given, and round 1's recommender summary and fixes
    baseline: Measure
    summary: str = ""
    fixes: list[ReviewedFix] = []
    # the end of the chain: the last proven step's design, or None when no fix improved
    best_template: DesignTemplate | None = None
    seconds: float
    qwen_calls: int
    # round 1's recommender failure, if it gave no usable answer
    error: str | None = None
    rounds: list[ReviewRound] = []
    # where the chain ended; None when no step was applied
    final: Measure | None = None
    # e.g. "collision 16,202 -> 7,876 -> 0 mm3; checks passed 2/10 -> 2/10 -> 10/10"
    chain: str = ""
    # "passes", "no fix improved", "time limit", "rounds used up" or "recommender failed"
    stopped: str = ""
    # fixes never swept because the sweep had already covered them (in-range set_params); 0 is the goal
    wasted_fixes: int = 0


def measure(result: SweepResult) -> Measure:
    report = result.best_report
    ff = first_failure(report)
    miss = ff.violation if ff.check != "passed" and math.isfinite(ff.violation) else None
    if ff.check == "printable" and miss is not None:
        miss *= 100
    return Measure(
        checks_passed=ff.index,
        checks_total=len(HARD_CHECKS),
        first_failure=ff.check,
        violation=miss,
        unit=UNITS.get(ff.check, ""),
        reason=ff.reason[:300],
        pieces=_pieces(report),
        grams=report.grams_est,
        samples_passed=result.n_passed,
        samples=result.n_evaluated,
        params=dict(result.best_params),
    )


def _num(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:.3g}"


def state(m: Measure) -> str:
    if m.first_failure == "passed":
        return f"passes ({m.grams:.1f} g)" if m.grams is not None else "passes"
    if m.first_failure == "valid_solid":
        return f"doesn't build ({m.pieces} pieces)" if m.pieces else "doesn't build"
    if m.violation is None:
        return m.first_failure
    return f"{m.first_failure} {_num(m.violation)} {m.unit}"


def chain_line(steps: list[Measure]) -> str:
    """One line for a run of measures: the same check's miss as numbers, else each state; then checks passed."""
    first = steps[0]
    same = all(s.first_failure == first.first_failure and s.violation is not None for s in steps)
    if same:
        change = f"{first.first_failure} " + " -> ".join(_num(s.violation) for s in steps) + f" {first.unit}"
    else:
        change = " -> ".join(state(s) for s in steps)
    passed = " -> ".join(f"{s.checks_passed}/{s.checks_total}" for s in steps)
    return f"{change}; checks passed {passed}"


def rounds_line(rounds: list["ReviewRound"]) -> str:
    """What each round did: "round 1: improves (sweep), round 2: no gain, round 3 (structural): no gain"."""
    def one(r: ReviewRound) -> str:
        what = f"{r.applied.verdict} ({r.applied.source})" if r.applied else ("recommender failed" if r.error else "no gain")
        return f"round {r.round}{' (structural)' if r.structural else ''}: {what}"

    return ", ".join(one(r) for r in rounds)


def before_after(before: Measure, after: Measure) -> str:
    return chain_line([before, after])


def describe_change(change: PatchOp, notes: list[str] | tuple[str, ...] = ()) -> str:
    """A patch in one short line, with what apply_patch did to it: "set_param base_d = 12 (clamped to min 50)"."""
    d = change.model_dump(mode="json")
    action = d["action"]
    if action == "set_param":
        text = f"set_param {d['name']} = {d['value']:g}"
        for note in notes:
            m = _CLAMPED.search(note)
            if m:
                to = float(m.group(1))
                text += f" (clamped to {'min' if to > d['value'] else 'max'} {to:g})"
        return text
    if action == "set_range":
        text = f"set_range {d['name']} [{d['min']:g}, {d['max']:g}]"
        for note in notes:
            m = _MOVED.search(note)
            if m:
                text += f" (default moved to {float(m.group(1)):g})"
        return text
    if action in ("replace_op", "remove_op"):
        return f"{action} {d['id']}"
    if action == "insert_ops":
        return f"insert_ops after {d['after_id']}: {', '.join(op['id'] for op in d['ops'])}"
    if action == "add_param":
        return f"add_param {d['param']['name']}"
    if action == "set_pose":
        pose = d["device_pose"]
        at, turn = (", ".join(v if isinstance(v, str) else f"{v:g}" for v in pose[k]) for k in ("at", "rotate_deg"))
        return f"set_pose at [{at}] rotate_deg [{turn}]"
    return action


async def _in_pool(box: _PoolBox, fn: Callable, *args, timeout_s: float = 60):
    return await asyncio.wait_for(asyncio.wrap_future(box.pool.submit(fn, *args)), timeout_s)


async def _sweep(box: _PoolBox, template: DesignTemplate, twin: DeviceTwin, sheet: ConstraintSheet, k: int) -> SweepResult:
    used = box.pool
    # the sweep blocks on the pool, so it runs in a thread; patches run side by side on the same pool
    result = await asyncio.to_thread(sweep, template, twin, sheet, used, k=k, seed=SEED)
    box.adopt(used, result.pool)
    return result


def _covered(rec: Recommendation, template: DesignTemplate):
    """The param a set_param lands inside the range of; the sweep has already tried values there."""
    if rec.change.action != "set_param":
        return None
    p = next((p for p in template.params if p.name == rec.change.name), None)
    return p if p is not None and p.min <= rec.change.value <= p.max else None


def _told(rec: Recommendation) -> dict:
    return {"kind": rec.kind, "issue": rec.issue, "evidence": rec.evidence, "expected": rec.expected,
            "confidence": rec.confidence, "change": rec.change}


async def _prove(
    rec: Recommendation,
    current: DesignTemplate,
    base: SweepResult,
    before: Measure,
    twin: DeviceTwin,
    sheet: ConstraintSheet,
    box: _PoolBox,
    k: int,
    source: Literal["qwen", "sweep", "seat", "bridge", "pose", "cut"] = "qwen",
) -> tuple[ReviewedFix, tuple | None, SweepResult | None]:
    try:
        patched = apply_patch(current, rec.change)
    except PatchError as e:
        fix = ReviewedFix(**_told(rec), verdict="bad_patch", before_after="doesn't apply", after=None, error=str(e),
                          source=source)
        return fix, None, None

    result = await _sweep(box, patched, twin, sheet, k)
    after = measure(result)
    if result.best_report.passed and not base.best_report.passed:
        verdict = "proven_fix"
    elif _better(result, base):
        # for a design that already passes, that means less material
        verdict = "improves"
    elif not result.best_report.valid_solid:
        verdict = "bad_patch"
    else:
        verdict = "no_gain"
    fix = ReviewedFix(
        **_told(rec),
        verdict=verdict,
        before_after=before_after(before, after),
        after=after,
        error=after.reason if verdict == "bad_patch" else None,
        notes=patched.notes,
        template=_centered(patched, result.best_params) if verdict in ("proven_fix", "improves") else None,
        source=source,
    )
    return fix, result.best_fitness, result


def _skip(rec: Recommendation, p) -> ReviewedFix:
    return ReviewedFix(
        **_told(rec), verdict="no_gain", after=None,
        before_after=f"{COVERED} ({rec.change.name} {rec.change.value:g} is inside [{p.min:g}, {p.max:g}])", skipped=True,
    )


async def _round(
    number: int,
    template: DesignTemplate,
    base: SweepResult,
    twin: DeviceTwin,
    sheet: ConstraintSheet,
    box: _PoolBox,
    k: int,
    chat: Callable,
    use_render: bool,
    artifacts: Path,
    deadline: float,
    allowed: tuple[str, ...] = REVIEW_ACTIONS,
    escalation: str | None = None,
    sweep_fixes: bool = True,
    seat_fix: bool = True,
    bridge_fix: bool = True,
    pose_fix: bool = True,
) -> tuple[ReviewRound, SweepResult | None]:
    """One review: ask for fixes (plus one retry for in-range set_params), prove them, and the seat and sweep
    fixes next to them; returns the applied fix's sweep.

    `allowed` narrows the patch actions in the recommender's schema; `escalation` is the structural round's feedback.
    """
    before = measure(base)
    calls = 0
    rejected = 0
    structural = allowed == STRUCTURAL_ACTIONS
    imported = is_imported(template)

    def counted(agent: str, info: dict) -> None:
        nonlocal calls, rejected
        retries = int(info.get("retries") or 0)
        calls += 1 + retries
        rejected += retries

    def finish(**kw) -> ReviewRound:
        return ReviewRound(round=number, baseline=before, qwen_calls=calls, structural=structural,
                           allowed_actions=list(allowed), rejected_replies=rejected, collision_report=collision,
                           seat_note=seat_note, bridge_note=bridge_note, pose_note=pose_note, **kw)

    # what the recommender sees, as in the loop: the design with its best sample's values as defaults
    current = _centered(template, base.best_params)
    builds = base.best_report.valid_solid
    compile_error = None if builds else first_failure(base.best_report).reason
    if compile_error and _SOLIDS.search(compile_error):
        try:
            where = await _in_pool(box, explain_pieces, current, twin, sheet.clearance_mm)
        except Exception as e:
            log.warning("explaining the pieces failed: %s", e)
            where = ""
        compile_error = f"{compile_error}. {where}" if where else compile_error
    check = first_failure(base.best_report).check
    collision = None
    if builds and check == "collision":
        try:
            collision = await _in_pool(box, collision_report, current, twin, sheet.clearance_mm) or None
        except Exception as e:
            log.warning("explaining the collision failed: %s", e)
    # the tilt is off: the one turn that gives the asked tilt, then the seat (every round)
    posed: list[Recommendation] = []
    pose_note = None
    if pose_fix and builds and check in POSE_CHECKS:
        try:
            pose = await _in_pool(box, pose_plan, current, {}, twin, sheet)
            pose_note = pose.note
            rec = pose_recommendation(pose)
            posed = [rec] if rec else []
        except Exception as e:
            log.warning("posing the device failed: %s", e)
    # the device floats above or sits in the part: measure the move along Z that seats it (every round)
    seated: list[Recommendation] = []
    seat_note = None
    if seat_fix and builds and check in SEAT_CHECKS:
        try:
            seat = await _in_pool(box, seat_plan, current, {}, twin, sheet)
            seat_note = seat.note
            rec = seat_recommendation(seat, check)
            seated = [rec] if rec else []
        except Exception as e:
            log.warning("seating the device failed: %s", e)
    # the output is in separate pieces: a box across the gap between the closest two (every round)
    bridged: list[Recommendation] = []
    bridge_note = None
    if bridge_fix and compile_error and _SOLIDS.search(compile_error):
        try:
            bridge = await _in_pool(box, bridge_plan, current, {}, twin, sheet)
            bridge_note = bridge.note
            rec = bridge_recommendation(bridge)
            bridged = [rec] if rec else []
        except Exception as e:
            log.warning("bridging the pieces failed: %s", e)
    png = None
    if use_render and builds:
        artifacts.mkdir(parents=True, exist_ok=True)
        path = artifacts / f"review_{time.strftime('%H%M%S')}_{secrets.token_hex(2)}_r{number}.png"
        try:
            await _in_pool(box, render_views, current, {}, twin, sheet, str(path), CRITIC_PNG_SIZE)
            png = path
        except Exception as e:
            # no picture is fine: the recommender still gets the numbers
            log.warning("render failed: %s", e)

    ask = {"failure_summary": base.failure_summary, "compile_error": compile_error, "collision_report": collision,
           "allowed_actions": allowed, "chat": chat, "on_call": counted}
    error = None
    try:
        recs = await recommender.recommend(current, base.best_report, sheet, twin, png, feedback=escalation, **ask)
    except LLMError as e:
        # the seat and sweep fixes need no Qwen, so they are still proven
        recs, error = None, f"recommender failed: {e}"

    skipped: list[ReviewedFix] = []
    to_prove: list[Recommendation] = []

    def triage(recommendations: list[Recommendation]) -> None:
        for rec in recommendations:
            p = _covered(rec, current)
            if p is not None:
                skipped.append(_skip(rec, p))
            else:
                to_prove.append(rec)

    triage(recs.recommendations if recs else [])
    # the schema keeps set_param out of review rounds, so this safety net should never fire there
    if skipped and time.monotonic() < deadline:
        # one more ask, saying why those can't help; anything in range again is skipped without another retry
        why = "; ".join(f.before_after.removeprefix(f"{COVERED} ").strip("()") for f in skipped)
        feedback = (
            f"These set_param suggestions can't help, because the sweep already tried values all across those "
            f"ranges: {why}. Send {len(skipped)} replacement recommendation(s) instead: a set_range past the old "
            f"range, or a change to the ops."
        )
        if escalation:
            feedback = f"{escalation}\n{feedback}"
        try:
            more = await recommender.recommend(current, base.best_report, sheet, twin, png, feedback=feedback, **ask)
            triage(more.recommendations)
        except LLMError as e:
            log.warning("the replacement ask failed: %s", e)

    # the sweep's own fixes (no LLM): widen the params that track the miss; the structural round changes ops only
    asked = [r.change for r in to_prove]
    from_sweep = [] if structural or not sweep_fixes or imported else [
        rec for rec in range_recommendations(base, current) if rec.change not in asked
    ]
    # an uploaded part that blocks a port: cut the port's keep-out out of it, at the device's pose (no LLM)
    cut = port_cut_recommendations(current, base.best_report, twin, sheet) if imported and builds and check == "ports_open" else []
    # pose, seat, bridge, sweep, then Qwen, as in the loop; a tie in the ranking keeps that order
    proven = await asyncio.gather(
        *(_prove(rec, current, base, before, twin, sheet, box, k, source="pose") for rec in posed),
        *(_prove(rec, current, base, before, twin, sheet, box, k, source="seat") for rec in seated),
        *(_prove(rec, current, base, before, twin, sheet, box, k, source="bridge") for rec in bridged),
        *(_prove(rec, current, base, before, twin, sheet, box, k, source="cut") for rec in cut),
        *(_prove(rec, current, base, before, twin, sheet, box, k, source="sweep") for rec in from_sweep),
        *(_prove(rec, current, base, before, twin, sheet, box, k) for rec in to_prove),
    )
    proven += [(fix, None, None) for fix in skipped]

    def order(item: tuple[ReviewedFix, tuple | None, SweepResult | None]):
        fix, fitness, _ = item
        # best verdict first; within one, the better result first; unswept ones last
        return _RANK[fix.verdict], tuple(-v for v in fitness) if fitness else (math.inf,)

    proven.sort(key=order)
    fixes = [fix for fix, _, _ in proven]
    best = next(((fix, result) for fix, _, result in proven if fix.verdict in ("proven_fix", "improves")), None)
    summary = recs.summary if recs else ""
    return finish(summary=summary, fixes=fixes, applied=best[0] if best else None, error=error), best[1] if best else None


async def review_design(
    template: DesignTemplate,
    twin: DeviceTwin,
    sheet: ConstraintSheet,
    *,
    k: int = 64,
    pool: ProcessPoolExecutor | None = None,
    chat: Callable = chat_json,
    rounds: int = 3,
    time_limit_s: float = 240,
    use_render: bool = True,
    artifact_dir: str | Path | None = None,
    sweep_fixes: bool = True,
    seat_fix: bool = True,
    bridge_fix: bool = True,
    pose_fix: bool = True,
) -> ReviewResult:
    """Review, prove every fix, and chain: apply the best proven fix and review again, up to `rounds`.

    Review rounds can't use set_param (the sweep already covers values inside each range). Next to Qwen's fixes,
    each round also proves the seat (the device moved along Z onto the part, for supported, collision and retained
    failures; seat_fix), the bridge (a box joining the two closest pieces of an output that isn't one solid;
    bridge_fix), the pose (the device turned to the asked tilt and seated, for orientation failures; pose_fix)
    and up to 2 set_range moves from the sweep's own samples (sweep_fixes). A round with no
    gain gets one more round that may only change the ops, told what the stalled round's review said. Stops at a
    proven_fix, when that structural round gains nothing too, at the time limit, or after `rounds`.
    """
    t0 = time.perf_counter()
    deadline = time.monotonic() + time_limit_s
    own_pool = pool is None
    box = _PoolBox(pool or make_pool())
    artifacts = Path(artifact_dir) if artifact_dir else ROOT / "artifacts" / "review"
    done: list[ReviewRound] = []
    try:
        base = await _sweep(box, template, twin, sheet, k)
        current = template
        steps = [measure(base)]
        stopped = "rounds used up"
        # an uploaded part keeps its shape: Qwen may only add or cut features after it, or move the device
        actions = IMPORT_ACTIONS if is_imported(template) else REVIEW_ACTIONS
        allowed, escalation, escalated = actions, None, False
        number = 0
        while True:
            number += 1
            if number > 1 and time.monotonic() >= deadline:
                stopped = "time limit"
                break
            rnd, carried = await _round(number, current, base, twin, sheet, box, k, chat, use_render, artifacts,
                                        deadline, allowed=allowed, escalation=escalation, sweep_fixes=sweep_fixes,
                                        seat_fix=seat_fix, bridge_fix=bridge_fix, pose_fix=pose_fix)
            done.append(rnd)
            if rnd.error and rnd.applied is None:
                stopped = "recommender failed"
                break
            if rnd.applied is None:
                if escalated:
                    stopped = "no fix improved, structural round included" if rnd.structural else "no fix improved"
                    break
                # one more round, ops changes only, told what the stalled round's review saw
                escalated, allowed = True, ("insert_ops",) if actions == IMPORT_ACTIONS else STRUCTURAL_ACTIONS
                escalation = (
                    f"The last round found no fix that helped. Its review said: {rnd.summary} "
                    f"Fix the shape itself: replace, insert or remove ops so the part fits the device as it is posed."
                )
                continue
            # the proven step's own sweep is the next round's baseline, so nothing is swept twice
            current, base = rnd.applied.template, carried
            steps.append(rnd.applied.after)
            if rnd.applied.verdict == "proven_fix":
                stopped = "passes"
                break
            if number >= max(rounds, 1):
                break
            allowed, escalation = actions, None
        first = done[0]
        last = next((r.applied for r in reversed(done) if r.applied is not None), None)
        return ReviewResult(
            baseline=first.baseline,
            summary=first.summary,
            fixes=first.fixes,
            best_template=last.template if last else None,
            seconds=round(time.perf_counter() - t0, 1),
            qwen_calls=sum(r.qwen_calls for r in done),
            error=first.error,
            rounds=done,
            final=steps[-1] if len(steps) > 1 else None,
            chain=f"{chain_line(steps)}; {rounds_line(done)}",
            stopped=stopped,
            wasted_fixes=sum(f.skipped for r in done for f in r.fixes),
        )
    finally:
        if own_pool:
            box.pool.shutdown(wait=False, cancel_futures=True)
