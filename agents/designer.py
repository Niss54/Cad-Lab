"""Designer: constraint sheet + twin + strategy hint -> DesignTemplate."""

from collections.abc import Callable

from agents import load_prompt
from grammar.fixup import tidy_template
from grammar.schema import DesignTemplate
from llm.client import LLMError, chat_json
from twins.models import ConstraintSheet, DeviceTwin

OnCall = Callable[[str, dict], None]


# what the designer and the recommender read in place of a twin when the part fits no device
NO_TWIN = "none: this part fits no device (see \"A part with no device\")"


def twin_text(twin: DeviceTwin | None) -> str:
    return twin.model_dump_json() if twin is not None else NO_TWIN


def request_text(request: str | None) -> str:
    # the person's own words, for runs the general spec read: every size they gave reaches the designer as written
    return f"The request, in the person's own words:\n{request.strip()}\n\n" if request and request.strip() else ""


# the last line of every designer's instructions
ANSWER = "Answer with one DesignTemplate for the constraint sheet, device twin, request and strategy hint below."


def system_prompt(sheet: ConstraintSheet, twin: DeviceTwin | None) -> str:
    """The grammar and the general rules for every part; the device rules only with a device; the stand worked
    examples only for a stand that holds a device. Every run starts with the same general part (the cache reuses it)."""
    parts = [load_prompt("designer")]
    if twin is not None:
        parts.append(load_prompt("designer_device"))
        if sheet.part_type == "stand":
            parts.append(load_prompt("designer_stand"))
    return "\n\n".join([*parts, ANSWER])


def shared_prefix(sheet: ConstraintSheet, twin: DeviceTwin | None, request: str | None = None) -> str:
    # the same for every designer in a run, so llama-server's prompt cache can reuse it; the hint goes after
    return (
        f"Constraint sheet:\n{sheet.model_dump_json()}\n\nDevice twin:\n{twin_text(twin)}\n\n"
        f"{request_text(request)}"
    )


async def propose(
    sheet: ConstraintSheet,
    twin: DeviceTwin | None,
    hint: str,
    temperature: float,
    *,
    chat: Callable = chat_json,
    on_call: OnCall | None = None,
    request: str | None = None,
) -> DesignTemplate:
    messages = [
        {"role": "system", "content": system_prompt(sheet, twin)},
        {"role": "user", "content": shared_prefix(sheet, twin, request) + f"Strategy hint: {hint}"},
    ]
    try:
        # tidy_template fixes duplicate ids, a wrong output and out-of-range defaults before validation
        template, info = await chat(messages, DesignTemplate, temperature=temperature, max_tokens=4000, fixup=tidy_template)
    except LLMError as e:
        if on_call:
            on_call("designer", {**e.info, "ok": False})
        raise
    if on_call:
        on_call("designer", info)
    return template
