"""Design-fix loop (CALIPER_08): request -> sheet -> N lineages of propose, sweep, recommend, patch, keep if better."""

import asyncio
import contextlib
import functools
import logging
import math
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from agents import designer, ideas, recommender, spec_agent
from api.events import (
    CandidatePassedEvent,
    CompileFailedEvent,
    DesignerDeadEvent,
    DesignerStartedEvent,
    RepairStartedEvent,
    RunDoneEvent,
    SpecReadyEvent,
    SweepProgressEvent,
    TemplateReadyEvent,
)
from checks.geometry import export_stl
from checks.pool import make_pool
from checks.render import render_views
from grammar.compile import compile_template
from grammar.patch import PatchError, apply_patch
from grammar.schema import DesignTemplate
from llm.client import LLMError, chat_json
from search.diagnose import (
    POSE_CHECKS,
    SEAT_CHECKS,
    bridge_plan,
    bridge_recommendation,
    collision_report,
    pose_plan,
    pose_recommendation,
    seat_plan,
    seat_recommendation,
)
from search.fitness import first_failure
from search.sweep import SweepResult, range_recommendations, sweep
from twins.models import ConstraintSheet, DeviceTwin

log = logging.getLogger("caliper.loop")
ROOT = Path(__file__).resolve().parents[1]
_SOLIDS = re.compile(r"got (\d+) solids")
# the critic's picture; a bit smaller than render_views' default to save image tokens
CRITIC_PNG_SIZE = 768
# every patch action but set_param: a value inside a param's range is one the sweep already tried
NO_SET_PARAM = ("set_range", "add_param", "replace_op", "insert_ops", "remove_op", "set_pose")
# after an iteration with no gain (escalate): one iteration that may only change the ops
STRUCTURAL_ACTIONS = ("replace_op", "insert_ops", "remove_op")
# the deterministic fixes, tried before Qwen in this order
CHEAP_KINDS = ("pose", "seat", "bridge", "sweep")


@dataclass
class Call:
    agent: str
    ok: bool
    tokens_in: int
    tokens_out: int
    seconds: float
    retries: int
    # what grammar.fixup.tidy_template changed, and whether the reply was valid before that
    fixed: list[str]
    valid_raw: bool


@dataclass
class Usage:
    """Every Qwen call of a run, as llm.client.chat_json reported it."""

    calls: list[Call] = field(default_factory=list)

    def add(self, agent: str, info: dict) -> None:
        self.calls.append(
            Call(
                agent=agent,
                ok=info.get("ok", True),
                tokens_in=int(info.get("tokens_in") or 0),
                tokens_out=int(info.get("tokens_out") or 0),
                seconds=float(info.get("seconds") or 0.0),
                retries=int(info.get("retries") or 0),
                fixed=list(info.get("fixed") or []),
                valid_raw=bool(info.get("valid_raw")),
            )
        )

    def summary(self) -> dict:
        by_agent: dict[str, int] = {}
        for c in self.calls:
            by_agent[c.agent] = by_agent.get(c.agent, 0) + 1
        designs = [c for c in self.calls if c.agent == "designer"]
        return {
            "calls": len(self.calls),
            "by_agent": by_agent,
            "failed": sum(not c.ok for c in self.calls),
            "retries": sum(c.retries for c in self.calls),
            "tokens_in": sum(c.tokens_in for c in self.calls),
            "tokens_out": sum(c.tokens_out for c in self.calls),
            "seconds": round(sum(c.seconds for c in self.calls), 1),
            "designer_valid_raw": sum(c.valid_raw for c in designs),
            "designer_tidied": sum(bool(c.fixed) for c in designs),
            "designer_calls": len(designs),
        }


@dataclass
class PatchTry:
    action: str
    kind: str
    evidence: str
    issue: str
    # "kept", "no_gain" or "bad_patch"
    outcome: str
    fitness: tuple | None = None
    detail: str = ""
    # the design's state before and after this try, for the iteration_done event ("" when it wasn't swept)
    before: str = ""
    after: str = ""


@dataclass
class Iteration:
    iteration: int
    design_id: str
    fitness: tuple
    n_passed: int
    first_failure: str
    reason: str
    params: dict[str, float]
    grams: float | None
    # None for iteration 0 (the designer's own template), else whether a patch was kept
    kept: bool | None = None
    tries: list[PatchTry] = field(default_factory=list)
    # True when Qwen could only change the ops (the escalation after an iteration with no gain)
    structural: bool = False


@dataclass
class Lineage:
    designer_id: int
    hint: str
    temperature: float
    status: str = "running"
    reason: str = ""
    winner: str | None = None
    passed_at_s: float | None = None
    template: DesignTemplate | None = None
    iterations: list[Iteration] = field(default_factory=list)


@dataclass
class RunResult:
    run_id: str
    sheet: ConstraintSheet | None
    lineages: list[Lineage]
    winners: list[str]
    seconds: float
    usage: Usage

    def to_dict(self) -> dict:
        def clean(x):
            # json has no infinity: a check with no number for its miss shows as null
            if isinstance(x, float) and not math.isfinite(x):
                return None
            if isinstance(x, (list, tuple)):
                return [clean(v) for v in x]
            if isinstance(x, dict):
                return {k: clean(v) for k, v in x.items()}
            if hasattr(x, "model_dump"):
                return x.model_dump(mode="json")
            if hasattr(x, "__dataclass_fields__"):
                return {k: clean(getattr(x, k)) for k in x.__dataclass_fields__}
            return x

        return clean(
            {
                "run_id": self.run_id,
                "sheet": self.sheet,
                "winners": self.winners,
                "seconds": self.seconds,
                "usage": {**self.usage.summary(), "calls": self.usage.calls},
                "lineages": self.lineages,
            }
        )


class _Emitter:
    # api.events models where a shape exists, plain dicts for CALIPER_08's two new events
    def __init__(self, run_id: str, emit: Callable | None, loop: asyncio.AbstractEventLoop) -> None:
        self.run_id, self.emit, self.loop = run_id, emit, loop
        self.t0 = time.monotonic()

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 3)

    def __call__(self, kind, **fields) -> None:
        if self.emit is None:
            return
        try:
            if isinstance(kind, str):
                event = {"type": kind, "run_id": self.run_id, "t": self.now(), **fields}
            else:
                event = kind(run_id=self.run_id, t=self.now(), **fields)
            self.emit(event)
        except Exception:
            # a broken listener must not stop the run
            log.exception("emit failed")

    def from_thread(self, kind, **fields) -> None:
        try:
            self.loop.call_soon_threadsafe(functools.partial(self, kind, **fields))
        except RuntimeError:
            # the run already finished (a sweep from a cancelled lineage reporting late)
            pass


class _PoolBox:
    """One pool shared by every lineage; a sweep that had to rebuild it hands the new one back here."""

    def __init__(self, pool: ProcessPoolExecutor) -> None:
        self.pool = pool
        self._lock = threading.Lock()

    def adopt(self, used: ProcessPoolExecutor, returned: ProcessPoolExecutor | None) -> None:
        if returned is None or returned is used:
            return
        with self._lock:
            if self.pool is used:
                self.pool = returned
            else:
                # another lineage already replaced it
                returned.shutdown(wait=False, cancel_futures=True)


class _Phases:
    """overlap=False: Qwen calls (GPU side) and pool work (CPU side) never run at the same time. A lineage that
    needs the other side waits until everyone on the current side has finished; then all the waiters go together.
    So every designer's template is written before the first sweep starts, and each repair step splits the same way."""

    def __init__(self) -> None:
        self._cond = asyncio.Condition()
        self._side: str | None = None
        self._active = 0
        self._waiting = {"gpu": 0, "cpu": 0}

    @contextlib.asynccontextmanager
    async def on(self, side: str):
        other = "cpu" if side == "gpu" else "gpu"
        async with self._cond:
            self._waiting[side] += 1
            try:
                # free, or our side is working and nobody is queued for the other one (so neither side starves)
                await self._cond.wait_for(lambda: self._side is None or (self._side == side and not self._waiting[other]))
            finally:
                self._waiting[side] -= 1
            self._side = side
            self._active += 1
        try:
            yield
        finally:
            async with self._cond:
                self._active -= 1
                if self._active == 0:
                    self._side = None
                self._cond.notify_all()


@contextlib.asynccontextmanager
async def _on(run: "_Run", side: str):
    """Hold the GPU or the CPU side for one piece of work; with overlap on (the default) nothing ever waits."""
    if run.phases is None:
        yield
        return
    async with run.phases.on(side):
        yield


@dataclass
class _Run:
    run_id: str
    sheet: ConstraintSheet
    # None for a part that fits no device
    twin: DeviceTwin | None
    k: int
    max_iters: int
    use_render: bool
    deadline: float
    artifacts: Path
    box: _PoolBox
    emit: _Emitter
    chat: Callable
    usage: Usage
    timeout_s: float
    # called with (run id, name, template) for every template the run checks; see template_writer
    on_template: Callable | None = None
    # what each repair iteration may use; see run_design
    no_set_param: bool = True
    sweep_fixes: bool = True
    seat_fix: bool = True
    collision_report: bool = True
    bridge_fix: bool = True
    escalate: bool = True
    pose_fix: bool = True
    # the person's own words, when the designers and the recommender read them too (see run_design)
    request: str | None = None
    # set when overlap is off: GPU and CPU work take turns (experiment E4); None is today's behaviour
    phases: _Phases | None = None

    def design_id(self, designer_id: int, iteration: int) -> str:
        return f"{self.run_id}-d{designer_id:02d}i{iteration}"

    def out_of_time(self) -> bool:
        return time.monotonic() > self.deadline

    def told(self) -> dict:
        # nothing extra goes to the agents unless the run asked for it, so other runs call them exactly as before
        return {"request": self.request} if self.request else {}


def template_writer(folder: str | Path) -> Callable[[str, str, DesignTemplate], None]:
    """An on_template callback that saves each template as <folder>/<run id>/<name>.json, exactly as checked."""
    root = Path(folder)

    def write(run_id: str, name: str, template: DesignTemplate) -> None:
        out = root / run_id / f"{name}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(template.model_dump_json(indent=1), encoding="utf-8")

    return write


def _keep_template(run: "_Run", name: str, template: DesignTemplate) -> None:
    if run.on_template is None:
        return
    try:
        run.on_template(run.run_id, name, template)
    except Exception as e:
        # losing a saved copy must not stop the run
        log.warning("saving template %s failed: %s", name, e)


def _plain(template: DesignTemplate) -> DesignTemplate:
    # apply_patch hands back a DesignTemplate subclass; events want the plain model
    return DesignTemplate.model_validate(template.model_dump())


def _centered(template: DesignTemplate, params: dict[str, float]) -> DesignTemplate:
    # the same design with the best sample's values as defaults, so the recommender sees what was checked
    for name, value in params.items():
        template = apply_patch(template, {"action": "set_param", "name": name, "value": value})
    return _plain(template)


async def _sweep(run: _Run, designer_id: int, template: DesignTemplate) -> SweepResult:
    total = run.k + 1

    def progress(evaluated: int, passed: int) -> None:
        run.emit.from_thread(SweepProgressEvent, designer_id=designer_id, evaluated=evaluated, passed=passed, total=total)

    used = run.box.pool
    # the sweep blocks on the pool, so it runs in a thread; every lineage uses its own seed, the same each
    # iteration, so a patch is judged on the same samples as the design it changes
    async with _on(run, "cpu"):
        result = await asyncio.to_thread(
            sweep, template, run.twin, run.sheet, used, k=run.k, seed=designer_id, timeout_s=run.timeout_s,
            on_progress=progress,
        )
    run.box.adopt(used, result.pool)
    return result


async def _in_pool(run: _Run, fn: Callable, *args, timeout_s: float = 60):
    async with _on(run, "cpu"):
        future = run.box.pool.submit(fn, *args)
        return await asyncio.wait_for(asyncio.wrap_future(future), timeout_s)


def _pieces(report) -> int | None:
    # "... must be exactly one solid, got 3 solids" -> 3
    m = _SOLIDS.search(" ".join(report.reasons))
    return int(m.group(1)) if m else None


def _better(new: SweepResult, old: SweepResult) -> bool:
    if new.best_fitness != old.best_fitness:
        return new.best_fitness > old.best_fitness
    # both still don't build: fewer separate pieces is progress the fitness can't see
    a, b = _pieces(new.best_report), _pieces(old.best_report)
    return a is not None and b is not None and a < b


def _box(shape) -> str:
    bb = shape.BoundingBox()
    return f"x {bb.xmin:.1f}..{bb.xmax:.1f}, y {bb.ymin:.1f}..{bb.ymax:.1f}, z {bb.zmin:.1f}..{bb.zmax:.1f}"


def explain_pieces(template: DesignTemplate, twin: DeviceTwin | None, clearance: float) -> str:
    """Which op first leaves the design in separate pieces, and how far apart they are (runs in the pool)."""
    ids = [op.id for op in template.ops]

    def built(op_id: str):
        # the template cut off right after this op, so its result is the output
        sub = template.model_copy(update={"ops": template.ops[: ids.index(op_id) + 1], "output": op_id})
        result = compile_template(sub, {}, twin, clearance)
        return result.solid, result.error or ""

    for i, op in enumerate(template.ops):
        solid, error = built(op.id)
        if solid is not None or not _SOLIDS.search(error):
            continue
        n = _SOLIDS.search(error).group(1)
        if op.op == "union":
            a, _ = built(op.a)
            b, _ = built(op.b)
            if a is not None and b is not None:
                return (f"op {i} union '{op.id}' joins '{op.a}' ({_box(a)}) and '{op.b}' ({_box(b)}), which are "
                        f"{a.distance(b):.1f} mm apart; move or resize one so they overlap by at least 2 mm.")
        if op.op == "cut":
            return (f"op {i} cut '{op.id}' splits '{op.a}' into {n} pieces; make the cutter '{op.b}' smaller or "
                    f"move it so a bridge of at least 2 mm stays.")
        return f"op {i} {op.op} '{op.id}' is the first op whose result is {n} separate pieces."
    return ""


async def _render(run: _Run, design_id: str, template: DesignTemplate, size: int = CRITIC_PNG_SIZE) -> str | None:
    path = run.artifacts / f"{design_id}.png"
    try:
        await _in_pool(run, render_views, template, {}, run.twin, run.sheet, str(path), size)
    except Exception as e:
        # no picture is fine: the recommender still gets the numbers
        log.warning("render of %s failed: %s", design_id, e)
        return None
    return str(path)


def _record(
    lin: Lineage, iteration: int, design_id: str, result: SweepResult, kept=None, tries=None, structural: bool = False
) -> Iteration:
    ff = first_failure(result.best_report)
    it = Iteration(
        iteration=iteration,
        design_id=design_id,
        fitness=result.best_fitness,
        n_passed=result.n_passed,
        first_failure=ff.check,
        reason=ff.reason,
        params=dict(result.best_params),
        grams=result.best_report.grams_est,
        kept=kept,
        tries=tries or [],
        structural=structural,
    )
    lin.iterations.append(it)
    return it


def _dead(run: _Run, lin: Lineage, reason: str) -> Lineage:
    lin.status, lin.reason = "dead", reason
    run.emit(DesignerDeadEvent, designer_id=lin.designer_id, reason=reason[:500])
    return lin


async def _win(run: _Run, lin: Lineage, design_id: str, template: DesignTemplate, result: SweepResult) -> Lineage:
    stl = run.artifacts / f"{design_id}.stl"
    await _in_pool(run, export_stl, template, {}, run.twin, run.sheet, str(stl))
    # passing designs always get their picture next to the STL
    await _render(run, design_id, template, size=1024)
    report = result.best_report.model_copy(update={"design_id": design_id, "sample_id": f"{design_id}-best"})
    lin.status, lin.winner, lin.passed_at_s = "passed", design_id, run.emit.now()
    run.emit(CandidatePassedEvent, designer_id=lin.designer_id, design_id=design_id, report=report,
             stl_url=f"/designs/{design_id}/stl")
    return lin


@dataclass
class _Repair:
    """One repair iteration: the best design so far, what was tried, and whether a patch was kept."""

    best: SweepResult
    current: DesignTemplate
    tries: list[PatchTry] = field(default_factory=list)
    # deterministic changes already swept on this design (earlier iterations too, while nothing was kept): one
    # isn't swept again, and Qwen's copy of one isn't either
    cheap: list = field(default_factory=list)
    count: int = 0
    kept: bool = False


async def _try_in_order(run: _Run, lin: Lineage, it: int, rep: _Repair, candidates: list) -> None:
    """Sweep each (recommendation, kind) in turn; keep the first that makes the design better and stop there."""
    i = lin.designer_id
    for rec, kind in candidates:
        if rep.kept or run.out_of_time():
            return
        if rec.change in rep.cheap:
            # the same design gives the same sweep, so it would gain nothing again
            continue
        if kind in CHEAP_KINDS:
            rep.cheap.append(rec.change)
        attempt = PatchTry(rec.change.action, kind, rec.evidence, rec.issue, "bad_patch", before=_state(rep.best))
        rep.tries.append(attempt)
        n, rep.count = rep.count, rep.count + 1
        try:
            patched = apply_patch(rep.current, rec.change)
        except PatchError as e:
            attempt.detail = str(e)
            continue
        _keep_template(run, f"d{i:02d}_i{it}_try{n}_{rec.change.action}", patched)
        result = await _sweep(run, i, patched)
        attempt.fitness = result.best_fitness
        attempt.after = _state(result)
        attempt.detail = "; ".join(patched.notes)
        if _better(result, rep.best):
            try:
                centered = _centered(patched, result.best_params)
            except PatchError as e:
                # the gain can't be written back into the template: the try stays a bad_patch, the loop goes on
                attempt.detail = f"{attempt.detail}; {e}" if attempt.detail else str(e)
                continue
            attempt.outcome, rep.kept = "kept", True
            rep.best, rep.current = result, centered
            lin.template = rep.current
            return
        attempt.outcome = "no_gain"


def _state(result: SweepResult) -> str:
    """A sweep's best sample in a few words: "passes", or its first failing check and why."""
    if result.n_passed:
        return "passes"
    ff = first_failure(result.best_report)
    return f"{ff.check}: {ff.reason}"[:160]


def _tries_for_event(tries: list[PatchTry]) -> list[dict]:
    """The iteration's tries as iteration_done carries them (api/events.TryInfo)."""
    return [
        {"source": t.kind if t.kind in CHEAP_KINDS else "qwen", "action": t.action,
         "summary": (t.issue or t.detail)[:200], "outcome": t.outcome, "before": t.before, "after": t.after}
        for t in tries
    ]


async def _grow(run: _Run, lin: Lineage) -> Lineage:
    i = lin.designer_id
    if run.out_of_time():
        return _dead(run, lin, "time budget used up before it started")
    try:
        async with _on(run, "gpu"):
            template = await designer.propose(
                run.sheet, run.twin, lin.hint, lin.temperature, chat=run.chat, on_call=run.usage.add,
                **run.told(),
            )
    except LLMError as e:
        return _dead(run, lin, f"no valid template: {e}")
    run.emit(TemplateReadyEvent, designer_id=i, template=template)
    _keep_template(run, f"d{i:02d}_i0_designer", template)

    best = await _sweep(run, i, template)
    try:
        current = _centered(template, best.best_params)
    except PatchError as e:
        # a template apply_patch refuses can't take any repair either; tidy_template should have caught it
        _record(lin, 0, run.design_id(i, 0), best)
        return _dead(run, lin, f"no valid template: {e}")
    lin.template = current
    first = _record(lin, 0, run.design_id(i, 0), best)
    if first.first_failure == "valid_solid":
        run.emit(CompileFailedEvent, designer_id=i, error=first.reason[:500])
    if best.n_passed:
        return await _win(run, lin, run.design_id(i, 0), current, best)

    no_gain = 0
    # escalate: after an iteration with no gain, the next may only change the ops, with this as its feedback
    structural, escalation = False, None
    # the deterministic changes already swept on the current design; forgotten once a patch is kept
    swept: list = []
    for it in range(1, run.max_iters):
        if run.out_of_time():
            return _dead(run, lin, f"time budget used up after {it} iterations")
        reviewed = run.design_id(i, it - 1)
        ff = first_failure(best.best_report)
        run.emit(RepairStartedEvent, designer_id=i, summary=(best.failure_summary or ff.reason)[:1000], attempt=it)
        # a design that doesn't build has nothing to draw; the recommender gets the exact compile error instead
        builds = best.best_report.valid_solid
        png = await _render(run, reviewed, current) if run.use_render and builds else None
        compile_error = None if builds else ff.reason
        if compile_error and _SOLIDS.search(compile_error):
            # say which pieces don't touch and by how much, so the fix can be a number
            try:
                where = await _in_pool(run, explain_pieces, current, run.twin, run.sheet.clearance_mm)
            except Exception as e:
                log.warning("explaining the pieces of %s failed: %s", reviewed, e)
                where = ""
            compile_error = f"{compile_error}. {where}" if where else compile_error

        rep = _Repair(best, current, cheap=list(swept))
        notes: list[str] = []
        # cheap and exact first: turn the device to the asked tilt, seat it on the part, bridge separate pieces,
        # then the sweep's own range moves; Qwen only if none of them made it better
        # the pose and the seat are about the device, so a part with no device skips them
        if run.pose_fix and builds and run.twin is not None and ff.check in POSE_CHECKS:
            pose = None
            try:
                pose = await _in_pool(run, pose_plan, current, {}, run.twin, run.sheet)
            except Exception as e:
                log.warning("posing the device of %s failed: %s", reviewed, e)
            if pose:
                notes.append(f"Pose: {pose.note}.")
            rec = pose_recommendation(pose) if pose else None
            if rec is not None:
                await _try_in_order(run, lin, it, rep, [(rec, "pose")])
        if run.seat_fix and not rep.kept and builds and run.twin is not None and ff.check in SEAT_CHECKS:
            seat = None
            try:
                seat = await _in_pool(run, seat_plan, current, {}, run.twin, run.sheet)
            except Exception as e:
                log.warning("seating the device of %s failed: %s", reviewed, e)
            if seat:
                notes.append(f"Seat: {seat.note}.")
            rec = seat_recommendation(seat, ff.check) if seat else None
            if rec is not None:
                await _try_in_order(run, lin, it, rep, [(rec, "seat")])
        if run.bridge_fix and not rep.kept and compile_error and _SOLIDS.search(compile_error):
            bridge = None
            try:
                bridge = await _in_pool(run, bridge_plan, current, {}, run.twin, run.sheet)
            except Exception as e:
                log.warning("bridging the pieces of %s failed: %s", reviewed, e)
            if bridge:
                notes.append(f"Bridge: {bridge.note}.")
            rec = bridge_recommendation(bridge) if bridge else None
            if rec is not None:
                await _try_in_order(run, lin, it, rep, [(rec, "bridge")])
        if run.sweep_fixes and not rep.kept:
            await _try_in_order(run, lin, it, rep, [(rec, "sweep") for rec in range_recommendations(best, current)])
        # with the cheap fixes run first, the clock may be out before Qwen is asked
        summary = None
        if not rep.kept and not (rep.tries and run.out_of_time()):
            collision = None
            if run.collision_report and builds and run.twin is not None and ff.check == "collision":
                try:
                    collision = await _in_pool(run, collision_report, current, run.twin, run.sheet.clearance_mm) or None
                except Exception as e:
                    log.warning("explaining the collision of %s failed: %s", reviewed, e)
            if collision:
                notes.append(f"Where it collides: {collision}.")
            allowed = STRUCTURAL_ACTIONS if structural else NO_SET_PARAM if run.no_set_param else None
            try:
                async with _on(run, "gpu"):
                    recs = await recommender.recommend(
                        current, best.best_report, run.sheet, run.twin, png, failure_summary=best.failure_summary,
                        compile_error=compile_error, collision_report=collision, chat=run.chat, on_call=run.usage.add,
                        feedback=escalation if structural else None, allowed_actions=allowed, **run.told(),
                    )
            except LLMError as e:
                # CALIPER_08: keep the last version and skip this iteration
                recs = None
                rep.tries.append(PatchTry("none", "", "", "", "bad_patch", detail=f"recommender failed: {e}"))
            if recs is not None:
                summary = recs.summary
                run.emit("recommendations_ready", designer_id=i, iteration=it, recs=recs.model_dump(mode="json"))
                await _try_in_order(run, lin, it, rep, [(rec, rec.kind) for rec in recs.recommendations])
        best, current, kept, tries = rep.best, rep.current, rep.kept, rep.tries
        swept = [] if kept else rep.cheap

        design_id = run.design_id(i, it)
        _record(lin, it, design_id, best, kept=kept, tries=tries, structural=structural)
        if kept:
            run.emit(TemplateReadyEvent, designer_id=i, template=current)
        run.emit(
            "iteration_done", designer_id=i, iteration=it, report=best.best_report.model_dump(mode="json"),
            png_urls=[f"/designs/{reviewed}/png"] if png else [], kept=kept, tries=_tries_for_event(tries),
        )
        if best.n_passed:
            return await _win(run, lin, design_id, current, best)
        failing = first_failure(best.best_report).check
        if run.escalate:
            if kept:
                structural, escalation = False, None
            elif structural:
                return _dead(run, lin, f"a structural iteration gained nothing either; still failing {failing}")
            else:
                # one more iteration, ops changes only, told what this one found
                structural = True
                said = f"Its review said: {summary} " if summary else ""
                escalation = (
                    f"The last iteration found no fix that helped. {said}{' '.join(notes)} Fix the shape itself: "
                    "replace, insert or remove ops so the part fits the device as it is posed."
                )
            continue
        no_gain = 0 if kept else no_gain + 1
        if no_gain >= 2:
            return _dead(run, lin, f"2 iterations without gain; still failing {failing}")
    return _dead(run, lin, f"{run.max_iters} iterations without passing; still failing {first_failure(best.best_report).check}")


async def _lineage(run: _Run, lin: Lineage) -> Lineage:
    try:
        run.emit(DesignerStartedEvent, designer_id=lin.designer_id, hint=lin.hint)
        return await _grow(run, lin)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        # the last safety net: a bug in one lineage ends that lineage, never the run or the other designers
        log.exception("lineage %d hit an internal error", lin.designer_id)
        return _dead(run, lin, f"internal error: {type(e).__name__}: {e}")


async def _ideas(
    request: str, sheet: ConstraintSheet, twin: DeviceTwin | None, n: int, chat: Callable, usage: Usage
) -> list[str]:
    """n ideas for this request from Qwen; plain ways to build the part if that call fails."""
    try:
        return await ideas.propose_ideas(request, sheet, twin, n, chat=chat, on_call=usage.add)
    except LLMError as e:
        log.warning("ideas failed, the designers get plain ways to build it: %s", e)
        return ideas.fallback_ideas(sheet, n)


async def run_design(
    request: str,
    twin: DeviceTwin | None,
    n: int = 16,
    max_iters: int = 4,
    k: int = 64,
    time_budget_s: float = 180,
    use_render: bool = True,
    emit: Callable | None = None,
    *,
    sheet: ConstraintSheet | None = None,
    hints: list[str] | None = None,
    tell_request: bool = False,
    pool: ProcessPoolExecutor | None = None,
    chat: Callable = chat_json,
    on_template: Callable[[str, str, DesignTemplate], None] | None = None,
    run_id: str | None = None,
    artifact_dir: str | Path | None = None,
    timeout_s: float = 5,
    no_set_param: bool = True,
    sweep_fixes: bool = True,
    seat_fix: bool = True,
    collision_report: bool = True,
    bridge_fix: bool = True,
    escalate: bool = True,
    pose_fix: bool = True,
    overlap: bool = True,
) -> RunResult:
    """Run N lineages; max_iters counts the designer's own template as iteration 0. chat defaults to llm.client's.

    Each repair iteration tries, in order, keeping the first patch that helps: the pose (the device turned to
    the asked tilt, then seated, for orientation failures; pose_fix), the seat (the device moved along Z
    onto the part, for supported, collision and retained failures; seat_fix), the bridge (a box joining the two
    closest pieces of an output that isn't one solid; bridge_fix), up to 2 set_range moves from the sweep's own
    samples (sweep_fixes), then Qwen's patches, asked without set_param (no_set_param) and told where a collision
    is (collision_report). escalate: after an iteration with no gain the next may only change the ops, told what
    the last one found, and a lineage dies only when that gains nothing too; off, it dies after 2 iterations
    with no gain. All of them off is the loop as it was before them.

    twin None is a part that fits no device: it needs its sheet (device_id "none"), and only the checks that
    need no device run. hints, when given, are the designers' strategy hints, one per designer in turn (the
    experiments pass search/hints.py's fixed list); left out, one Qwen call writes n different ideas for this
    request (agents/ideas.py), and if that call fails each designer gets a plain way to build the part.
    tell_request: the designers and the recommender also read the request's own words, not only the sheet.

    overlap (experiment E4): True is how every run works, a designer's sweep starts the moment its template
    arrives, so the GPU keeps writing while the CPU cores check. False runs the two in turns: every designer's
    template first, then all their sweeps, and the same split at each repair step.
    """
    if twin is None and sheet is None:
        raise ValueError("a part with no device needs its constraint sheet: only a twin's own request can make one")
    run_id = run_id or f"run_{secrets.token_hex(3)}"
    usage = Usage()
    emitter = _Emitter(run_id, emit, asyncio.get_running_loop())
    own_pool = pool is None
    box = _PoolBox(pool or make_pool())
    artifacts = Path(artifact_dir or os.getenv("ARTIFACT_DIR", "artifacts"))
    artifacts = artifacts if artifacts.is_absolute() else ROOT / artifacts
    artifacts.mkdir(parents=True, exist_ok=True)
    lineages: list[Lineage] = []
    try:
        if sheet is None:
            try:
                sheet = await spec_agent.make_sheet(request, twin, chat=chat, on_call=usage.add)
            except LLMError:
                emitter(RunDoneEvent, winners=[])
                raise
        emitter(SpecReadyEvent, sheet=sheet)
        run = _Run(
            run_id=run_id, sheet=sheet, twin=twin, request=request if tell_request else None, k=k,
            max_iters=max_iters, use_render=use_render,
            deadline=time.monotonic() + time_budget_s, artifacts=artifacts, box=box, emit=emitter, chat=chat,
            usage=usage, timeout_s=timeout_s, on_template=on_template, no_set_param=no_set_param,
            sweep_fixes=sweep_fixes, seat_fix=seat_fix, collision_report=collision_report, bridge_fix=bridge_fix,
            escalate=escalate, pose_fix=pose_fix, phases=None if overlap else _Phases(),
        )
        own = [h for h in hints or [] if h.strip()] or await _ideas(request, sheet, twin, n, chat, usage)
        # temperatures spread from 0.6 to 1.0 across designers (CALIPER_02 §9.2)
        lineages = [Lineage(j, own[j % len(own)], round(0.6 + 0.4 * j / max(n - 1, 1), 2)) for j in range(n)]
        tasks = [asyncio.create_task(_lineage(run, lin)) for lin in lineages]
        # lineages watch the budget themselves; this only catches one stuck in a long call
        _, pending = await asyncio.wait(tasks, timeout=time_budget_s + 120)
        for task in pending:
            task.cancel()
        for lin in lineages:
            if lin.status == "running":
                _dead(run, lin, "stopped at the time budget")
        winners = [lin.winner for lin in sorted(lineages, key=lambda x: x.passed_at_s or 0) if lin.winner]
        emitter(RunDoneEvent, winners=winners)
        return RunResult(run_id, sheet, lineages, winners, emitter.now(), usage)
    finally:
        if own_pool:
            box.pool.shutdown(wait=False, cancel_futures=True)
