"""A part that fits no device, from a request alone: spec, designers, sweep, checks and the fix loop, with no twin."""

import asyncio
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor

from agents import spec_agent
from checks.pool import check_many, make_pool
from checks.report import CheckReport
from grammar.schema import DesignTemplate
from llm.client import LLMError, chat_json
from search.loop import Lineage, run_design
from twins.models import NO_DEVICE, ConstraintSheet


def free_sheet(request: str) -> ConstraintSheet:
    """The plainest sheet for a part with no device, for when the spec call itself fails."""
    return ConstraintSheet(
        part_type="object", device_id=NO_DEVICE, orientation={"tilt_deg": None, "face_up": "+Z"}, open_ports=[],
        must_be_stable=False, objective="min_material", notes=" ".join(request.split())[:300],
    )


def _best(lineages: list[Lineage]) -> Lineage | None:
    """The lightest design that passed, else the one that got furthest through the checks."""
    made = [lin for lin in lineages if lin.template is not None and lin.iterations]
    passed = [lin for lin in made if lin.winner]
    if passed:
        return min(passed, key=lambda lin: lin.iterations[-1].grams or float("inf"))
    # the fitness of the last kept state: a kept patch only ever raises it
    return max(made, key=lambda lin: max(it.fitness for it in lin.iterations), default=None)


async def generate_free_part(
    request: str,
    *,
    n: int = 4,
    max_iters: int = 3,
    time_budget_s: float = 180,
    k: int = 64,
    chat: Callable = chat_json,
    pool: ProcessPoolExecutor | None = None,
    use_render: bool = False,
    emit: Callable | None = None,
    run_id: str | None = None,
    artifact_dir: str | None = None,
) -> tuple[DesignTemplate | None, CheckReport | None]:
    """(template, report) of the best design for a freestanding part; (None, None) if no designer made a template.

    The request is always read as a part with no device, and never answered with a question: what it doesn't
    say, the designers choose. The template's defaults are its best sample, and the report is that sample's.
    """
    try:
        plan = await spec_agent.plan_request(request, chat=chat, library=[])
        spec = plan.spec.model_copy(update={"device_kind": "none", "clear": True, "missing_info": []})
        sheet = spec_agent.resolve(spec, request, None, []).sheet
    except LLMError:
        sheet = free_sheet(request)
    own_pool = pool is None
    pool = pool or make_pool()
    try:
        result = await run_design(
            request, None, n=n, max_iters=max_iters, k=k, time_budget_s=time_budget_s, use_render=use_render,
            emit=emit, sheet=sheet, tell_request=True, pool=pool, chat=chat, run_id=run_id,
            artifact_dir=artifact_dir,
        )
        best = _best(result.lineages)
        if best is None:
            return None, None
        # checked once more on its own, so the report is exactly this template's
        report = (await asyncio.to_thread(check_many, pool, [(best.template, {}, None, sheet)], 30))[0]
        return best.template, report
    finally:
        if own_pool:
            pool.shutdown(wait=False, cancel_futures=True)


def generate_free_part_sync(request: str, **kw) -> tuple[DesignTemplate | None, CheckReport | None]:
    """generate_free_part for a plain script (no event loop running)."""
    return asyncio.run(generate_free_part(request, **kw))

