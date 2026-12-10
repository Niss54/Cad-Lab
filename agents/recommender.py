"""Recommender: a design + its check report (+ a render) -> RecommendationSet of patches."""

import copy
from collections.abc import Callable
from functools import cache
from pathlib import Path

from pydantic import model_validator

from agents import load_prompt
from agents.designer import request_text, twin_text
from checks.report import CheckReport
from grammar.patch import RecommendationSet, recommendation_set_json_schema
from grammar.schema import DesignTemplate
from llm.client import LLMError, chat_json
from twins.models import ConstraintSheet, DeviceTwin

OnCall = Callable[[str, dict], None]


def names(template: DesignTemplate) -> str:
    """The exact op ids and params a patch may use, spelled out so the model doesn't invent any."""
    ops = ", ".join(f"{i}: {op.id} ({op.op})" for i, op in enumerate(template.ops))
    params = "; ".join(f"{p.name} [{p.min:g}, {p.max:g}] default {p.default:g} {p.unit}" for p in template.params)
    return f"Op ids, in order: {ops}. Output: {template.output}.\nParams: {params}."


def schema_for_actions(allowed: tuple[str, ...]) -> dict:
    """The RecommendationSet schema with only these patch actions, so the grammar can't write any other."""
    schema = copy.deepcopy(recommendation_set_json_schema())
    change = schema["properties"]["recommendations"]["items"]["properties"]["change"]
    change["anyOf"] = [branch for branch in change["anyOf"] if branch["properties"]["action"]["const"] in allowed]
    return schema


@cache
def limited_set(allowed: tuple[str, ...]) -> type[RecommendationSet]:
    """A RecommendationSet that refuses any other action, so a reply that slips one in fails validation
    and chat_json retries it once."""

    class LimitedRecommendationSet(RecommendationSet):
        @model_validator(mode="after")
        def _only_allowed(self) -> "LimitedRecommendationSet":
            bad = sorted({r.change.action for r in self.recommendations} - set(allowed))
            if bad:
                raise ValueError(f"only these patch actions are allowed here: {', '.join(allowed)}; got {', '.join(bad)}")
            return self

    return LimitedRecommendationSet


async def recommend(
    template: DesignTemplate,
    report: CheckReport,
    sheet: ConstraintSheet,
    twin: DeviceTwin | None,
    png_path: str | Path | None = None,
    *,
    failure_summary: str | None = None,
    compile_error: str | None = None,
    collision_report: str | None = None,
    feedback: str | None = None,
    allowed_actions: tuple[str, ...] | None = None,
    chat: Callable = chat_json,
    on_call: OnCall | None = None,
    request: str | None = None,
) -> RecommendationSet:
    # sheet and twin first (the same all run long, so they stay in the prompt cache), the design last
    user = (
        f"Constraint sheet:\n{sheet.model_dump_json()}\n\n"
        f"Device twin:\n{twin_text(twin)}\n\n"
        f"{request_text(request)}"
        f"Current design (its defaults are the best sample):\n{template.model_dump_json()}\n\n"
        f"{names(template)}\n\n"
        f"Check report for it:\n{report.model_dump_json(exclude={'design_id', 'sample_id'})}\n\n"
    )
    if compile_error:
        user += f"It doesn't build yet. Fix this first: {compile_error}\n"
        if "solids" in compile_error:
            user += "Pieces don't overlap: move or resize one so it overlaps the piece it joins by at least 2 mm.\n"
        user += "\n"
    if collision_report:
        user += (f"Where it collides, measured by the checker (device frame: origin at the device's bottom-face "
                 f"center, +Z up): {collision_report}\n\n")
    if failure_summary:
        user += f"Sweep summary: {failure_summary}\n\n"
    if png_path:
        user += "The picture shows this design.\n"
    if feedback:
        # e.g. why earlier suggestions couldn't help and what to send instead
        user += f"{feedback}\n\n"
    if allowed_actions:
        user += f"Only these patch actions are allowed in this request: {', '.join(allowed_actions)}.\n\n"
    user += "Recommend patches."
    messages = [{"role": "system", "content": load_prompt("recommender")}, {"role": "user", "content": user}]
    images = [Path(png_path).read_bytes()] if png_path else None
    # the loop asks with the full schema; review mode narrows the actions
    shape = {"model_cls": limited_set(allowed_actions), "schema": schema_for_actions(allowed_actions)} if allowed_actions \
        else {"model_cls": RecommendationSet}
    try:
        recs, info = await chat(messages, temperature=0.4, max_tokens=2500, images=images, **shape)
    except LLMError as e:
        if on_call:
            on_call("recommender", {**e.info, "ok": False})
        raise
    if on_call:
        on_call("recommender", info)
    return recs
