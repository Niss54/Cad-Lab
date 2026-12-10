"""Spec agents: any request (and the picked device, if one was picked) -> a plan: a sheet with the part, its device
and every size the request gives, or a question. make_sheet is the older twin-only spec, for the experiments."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agents import load_prompt
from llm.client import LLMError, chat_json
from twins.models import NO_DEVICE, ConstraintSheet, DeviceTwin, Face, StatedSize
from twins.tmp import library_twins, make_temp_twin

OnCall = Callable[[str, dict], None]


async def make_sheet(
    request: str, twin: DeviceTwin, *, chat: Callable = chat_json, on_call: OnCall | None = None
) -> ConstraintSheet:
    messages = [
        {"role": "system", "content": load_prompt("spec")},
        {"role": "user", "content": f"Device twin:\n{twin.model_dump_json()}\n\nRequest: {request}"},
    ]
    try:
        sheet, info = await chat(messages, ConstraintSheet, temperature=0.1, max_tokens=800)
    except LLMError as e:
        if on_call:
            on_call("spec", {**e.info, "ok": False})
        raise
    if on_call:
        on_call("spec", info)
    # the sheet is about this twin, whatever id the model wrote
    return sheet.model_copy(update={"device_id": twin.id})


# the general spec: any request -> a sheet and the device it is about, or a question for the numbers it lacks

UNIT_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_ANGLE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:°|deg\b|degrees?\b)", re.I)
NOT_CLEAR = "What should I design? Say what the part is and what it has to do."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measure(_Strict):
    # a number as the person wrote it, with its unit; code turns it into mm
    value: float
    unit: Literal["mm", "cm", "m", "in"]


class SpecSize(Measure):
    # one size the request gives for the part or for a thing the part fits: what it measures and which feature
    what: Annotated[str, StringConstraints(max_length=60)]
    kind: Literal["overall", "hole", "opening", "wall", "depth", "spacing"]


class GeneralSpec(_Strict):
    # what the part is, in a few words, and what it does
    part: Annotated[str, StringConstraints(max_length=80)]
    purpose: Annotated[str, StringConstraints(max_length=240)]
    clear: bool
    device_kind: Literal["library", "new", "none"]
    device_id: Annotated[str, StringConstraints(max_length=32)] | None
    device_name: Annotated[str, StringConstraints(max_length=40)] | None
    device_width: Measure | None
    device_height: Measure | None
    device_thickness: Measure | None
    # every size the request gives, except a new device's three sizes above
    sizes: Annotated[list[SpecSize], Field(max_length=10)]
    missing_info: Annotated[list[Annotated[str, StringConstraints(max_length=120)]], Field(max_length=6)]
    part_type: Literal["stand", "mount", "bracket", "enclosure", "clip", "object"]
    tilt_deg: float | None
    face_up: Face
    open_ports: Annotated[list[Annotated[str, StringConstraints(max_length=24)]], Field(max_length=8)]
    must_be_stable: bool
    objective: Literal["min_material", "max_wall"]
    bed: Annotated[list[Measure], Field(min_length=3, max_length=3)] | None
    notes: Annotated[str, StringConstraints(max_length=200)]


@dataclass
class Plan:
    """What a request turned into: a sheet (and its device, if any) to run, or a question to answer first."""

    spec: GeneralSpec
    sheet: ConstraintSheet | None = None
    twin: DeviceTwin | None = None
    question: str | None = None
    missing_info: list[str] = field(default_factory=list)
    # the twin was built from the request's numbers and isn't saved anywhere yet
    new_twin: bool = False
    # the device is a library twin (picked, or named in the request)
    library: bool = False
    # a device was picked but the request is for a part that fits no device, so the picked one isn't used
    ignored_device: str | None = None

    def run_args(self) -> dict:
        """What run_design gets on top of the request and the twin: the sheet read from the request, and the
        request's own words for the designers."""
        return {} if self.sheet is None else {"sheet": self.sheet, "tell_request": True}


def numbers_in(text: str) -> list[float]:
    """Every number written in the text ("71x147x8 mm" gives 71, 147, 8; a decimal comma counts)."""
    return [float(tok.replace(",", ".")) for tok in _NUMBER.findall(text)]


def sizes_in(text: str) -> list[float]:
    """The numbers that aren't written as angles: "70 mm wide at 70 degrees" still has its 70 mm."""
    return numbers_in(_ANGLE.sub(" ", text))


def _said(value: float, said: list[float]) -> bool:
    return any(abs(value - n) <= 1e-6 * max(1.0, abs(n)) for n in said)


def _only_said(text: str, said: list[float]) -> bool:
    return all(_said(n, said) for n in numbers_in(text))


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def question_for(missing: list[str]) -> str:
    """One plain question for everything that is missing."""
    return f"What {'is' if len(missing) == 1 and ' and ' not in missing[0] else 'are'} {_and(missing)}?"


def head_noun(part: str) -> str:
    """The word that names what the part is: "tray" in "rectangular pencil tray", "hook" in "door hook for a bag"."""
    words = re.split(r"\s+(?:for|with|to|that|of|on)\s+", part.strip().lower(), maxsplit=1)[0].split()
    return re.sub(r"[^a-z0-9-]", "", words[-1]) if words else ""


def about_the_part(item: str, part: str) -> bool:
    """A question about the part's own size ("the tray's width"): the designers choose those, so it is never asked."""
    head = head_noun(part)
    return bool(head) and re.search(rf"\b{re.escape(head)}(?:'s|s)?\b", item.lower()) is not None


def _stated(spec: GeneralSpec, request: str, twin: DeviceTwin | None, new_twin: bool) -> list[StatedSize]:
    """Every size the person really wrote, in mm: the part's own, then a new device's three."""
    # a number the person never wrote, or wrote only as an angle, is no size
    lengths = sizes_in(request)
    out: list[StatedSize] = []
    for m in spec.sizes:
        if m.value <= 0 or not _said(m.value, lengths):
            continue
        size = StatedSize(
            what=" ".join(m.what.split()) or m.kind, mm=m.value * UNIT_MM[m.unit], kind=m.kind,
            said=f"{m.value:g} {m.unit}",
        )
        if not any(o.kind == size.kind and abs(o.mm - size.mm) < 1e-6 for o in out):
            out.append(size)
    if twin is not None and new_twin:
        name = " ".join((spec.device_name or "device").split()) or "device"
        for label, m in (("width", spec.device_width), ("height", spec.device_height), ("thickness", spec.device_thickness)):
            out.append(
                StatedSize(what=f"{name} {label}", mm=m.value * UNIT_MM[m.unit], kind="device", said=f"{m.value:g} {m.unit}")
            )
    return out[:12]


def resolve(spec: GeneralSpec, request: str, selected: DeviceTwin | None, library: list[DeviceTwin]) -> Plan:
    """Turn the model's spec into a plan, keeping only numbers the person really wrote."""
    said = numbers_in(request)
    by_id = {t.id: t for t in library}
    # only the person can know what's missing; a size of the part itself is the designers' to choose
    missing = [m.strip().rstrip("?.") for m in spec.missing_info if m.strip() and not about_the_part(m, spec.part)]
    twin, new_twin, library_twin, ignored = None, False, False, None

    if selected is not None and not (spec.clear and spec.device_kind == "none"):
        # the picked device is the device, whatever the model wrote; its twin has every number, so nothing about
        # the device is missing
        twin, library_twin = selected, True
        missing = [m for m in missing if not any(w in m.lower() for w in ("device", "width", "height", "thickness", "size"))]
    elif not spec.clear:
        return Plan(spec, question=NOT_CLEAR, missing_info=["what the part is and what it has to do"])
    elif spec.device_kind == "library" and spec.device_id in by_id:
        twin, library_twin = by_id[spec.device_id], True
    elif spec.device_kind != "none":
        # a device of the person's own: only sizes they wrote count, the rest has to be asked for
        name = " ".join((spec.device_name or "device").split()) or "device"
        sizes, lacking = {}, []
        for label, m in (("width", spec.device_width), ("height", spec.device_height), ("thickness", spec.device_thickness)):
            if m is not None and m.value > 0 and _said(m.value, said):
                sizes[label] = m.value * UNIT_MM[m.unit]
            else:
                lacking.append(label)
        if lacking:
            # the model's own questions about this device are replaced by the exact sizes still lacking
            missing = [m for m in missing if name.lower() not in m.lower()]
            # "the headphones' width", not "the headphones's"
            missing.insert(0, f"the {name}{"'" if name.endswith("s") else "'s"} {_and(lacking)} in mm")
        else:
            twin, new_twin = make_temp_twin(name, sizes["width"], sizes["height"], sizes["thickness"]), True
    elif selected is not None:
        # the request is for a part that fits no device, so the picked device isn't part of it
        ignored = selected.id
    if missing:
        return Plan(spec, question=question_for(missing), missing_info=missing)

    bed = None
    if spec.bed is not None and all(m.value > 0 and _said(m.value, said) for m in spec.bed):
        bed = [m.value * UNIT_MM[m.unit] for m in spec.bed]
    # an angle the person didn't write is no requirement; they may have written it as the lean back from upright
    tilt = spec.tilt_deg if twin is not None and spec.tilt_deg is not None else None
    if tilt is not None and not (_said(tilt, said) or _said(90 - tilt, said)):
        tilt = None
    ports = {p.id for p in twin.ports} if twin is not None else set()
    # the part's name and what it does ride in the sheet; words of the model's that carry a number the person
    # never wrote are replaced by the person's own
    words = " ".join(request.split())
    part = " ".join(spec.part.split()).rstrip(".")
    part = (part if part and _only_said(part, said) else words)[:120]
    described = " ".join(f"{spec.purpose.strip().rstrip('.')}. {spec.notes.strip()}".split())
    notes = (described if _only_said(described, said) else words)[:300]
    stated = _stated(spec, request, twin, new_twin)
    sheet = ConstraintSheet(
        part_type=spec.part_type if twin is not None else "object",
        device_id=twin.id if twin is not None else NO_DEVICE,
        orientation={"tilt_deg": tilt, "face_up": spec.face_up if twin is not None else "+Z"},
        open_ports=[p for p in spec.open_ports if p in ports],
        must_be_stable=spec.must_be_stable,
        objective=spec.objective,
        notes=notes,
        part=part,
        **({"bed_mm": bed} if bed else {}),
        **({"sizes": stated} if stated else {}),
    )
    return Plan(spec, sheet=sheet, twin=twin, new_twin=new_twin, library=library_twin, ignored_device=ignored)


def _context(request: str, selected: DeviceTwin | None, library: list[DeviceTwin]) -> str:
    def line(t: DeviceTwin) -> str:
        x, y, z = t.bbox_mm()
        ports = ", ".join(p.id for p in t.ports) or "none"
        return f"- {t.id}: {t.name}, {x:g} x {y:g} x {z:g} mm (width x thickness x height), ports: {ports}"

    picked = f"The person picked this device: {selected.id}." if selected is not None else "The person picked no device."
    devices = "\n".join(line(t) for t in library) or "- (none)"
    return f"Library devices:\n{devices}\n\n{picked}\n\nRequest: {request}"


async def plan_request(
    request: str,
    selected: DeviceTwin | None = None,
    *,
    chat: Callable = chat_json,
    on_call: OnCall | None = None,
    library: list[DeviceTwin] | None = None,
) -> Plan:
    """One schema-constrained call for any request, then resolve() in code."""
    library = library_twins() if library is None else library
    if selected is not None and all(t.id != selected.id for t in library):
        # a picked twin made from someone's CAD file isn't in the library list; the spec still has to see it
        library = [*library, selected]
    messages = [
        {"role": "system", "content": load_prompt("spec_general")},
        {"role": "user", "content": _context(request, selected, library)},
    ]
    try:
        spec, info = await chat(messages, GeneralSpec, temperature=0.1, max_tokens=1200)
    except LLMError as e:
        if on_call:
            on_call("spec", {**e.info, "ok": False})
        raise
    if on_call:
        on_call("spec", info)
    return resolve(spec, request, selected, library)
