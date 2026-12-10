"""Ideas: one Qwen call per run writes N clearly different ways to build THIS request's part, one per designer."""

from collections.abc import Callable
from functools import cache
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from agents import load_prompt
from llm.client import LLMError, chat_json
from twins.models import ConstraintSheet, DeviceTwin

OnCall = Callable[[str, dict], None]
# more designers than this share the ideas, each with its own temperature
MAX_IDEAS = 16


def _name(idea: str) -> str:
    return idea.split(":", 1)[0].strip().lower()


@cache
def idea_set(n: int) -> type[BaseModel]:
    """A reply of exactly n ideas with n different names, so a reply that repeats one fails and is asked again."""

    class IdeaSet(BaseModel):
        model_config = ConfigDict(extra="forbid")

        ideas: Annotated[
            list[Annotated[str, StringConstraints(min_length=8, max_length=200)]], Field(min_length=n, max_length=n)
        ]

        @model_validator(mode="after")
        def _different(self) -> "IdeaSet":
            names = [_name(i) for i in self.ideas]
            if len(set(names)) < len(names):
                raise ValueError("two ideas have the same name; every idea must be a different shape")
            return self

    return IdeaSet


def _sizes(sheet: ConstraintSheet) -> str:
    sizes = [f"{s.what} {s.mm:g} mm ({s.kind})" for s in sheet.sizes or []]
    return "; ".join(sizes) if sizes else "none given"


def understood(sheet: ConstraintSheet, twin: DeviceTwin | None) -> str:
    """What the spec read from the request, in a few lines: the part, what it does, its device and its sizes."""
    if twin is None:
        device = "none: the part fits no device"
    else:
        x, y, z = twin.bbox_mm()
        device = f"{twin.name}, {x:g} x {y:g} x {z:g} mm (width x thickness x height)"
    return (
        f"Part: {sheet.part or sheet.part_type}\nWhat it does: {sheet.notes}\nKind of part: {sheet.part_type}\n"
        f"Device: {device}\nSizes the person gave: {_sizes(sheet)}"
    )


async def propose_ideas(
    request: str,
    sheet: ConstraintSheet,
    twin: DeviceTwin | None,
    n: int,
    *,
    chat: Callable = chat_json,
    on_call: OnCall | None = None,
) -> list[str]:
    """n ideas for n designers (at most MAX_IDEAS different ones, repeated in turn above that). Raises LLMError."""
    k = max(1, min(n, MAX_IDEAS))
    messages = [
        {"role": "system", "content": load_prompt("ideas")},
        {"role": "user", "content": f"Request: {request.strip()}\n\n{understood(sheet, twin)}\n\nWrite exactly {k} ideas."},
    ]
    try:
        reply, info = await chat(messages, idea_set(k), temperature=0.7, max_tokens=150 + 90 * k)
    except LLMError as e:
        if on_call:
            on_call("ideas", {**e.info, "ok": False})
        raise
    if on_call:
        on_call("ideas", info)
    ideas = [" ".join(i.split()) for i in reply.ideas]
    return [ideas[j % k] for j in range(n)]


def fallback_ideas(sheet: ConstraintSheet, n: int) -> list[str]:
    """When Qwen can't write ideas: plain ways to build whatever the part is, none of them about any one kind of part."""
    what = sheet.part or " ".join(sheet.notes.split()[:12]) or "the part"
    ways = (
        f"plain solid: {what} as one simple solid body with every feature the request names",
        f"joined pieces: {what} built from several simple solids joined into one",
        f"outline extrusion: {what} drawn as one outline and extruded, then cut",
        f"hollowed body: {what} with a hollowed body and thin walls",
    )
    return [ways[j % len(ways)] for j in range(n)]
