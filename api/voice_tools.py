"""Talk to Caliper: the tools the ElevenLabs agent calls while it talks with a caller.

The agent (ElevenLabs = voice only, Qwen on this GX10 = its reasoning) starts a real run and follows it here. Every
number it can say comes from these answers, which come from the run's own events (api/narrate.py), never from a model.
"""

import asyncio
import hmac
import json
import logging
import os
import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api import access, live, narrate, store, voice
from twins.models import LIBRARY, load_twin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/voice/tools")

# the header the agent's tools send (its value lives in .env and in the ElevenLabs workspace secrets)
TOKEN_HEADER = "x-caliper-tool-token"
# a phone run: fewer designers, so the caller hears a result sooner
PHONE_DESIGNERS = 4
START_RULES = [(1, 30.0)]
_print_ready: dict[str, bool | None] = {}


def token() -> str:
    return os.getenv("VOICE_TOOL_TOKEN", "").strip()


def _check(request: Request) -> None:
    secret = token()
    if not secret:
        # no token in .env: the tools don't exist
        raise HTTPException(404, "Not Found")
    given = request.headers.get(TOKEN_HEADER, "").strip()
    if not hmac.compare_digest(given.encode(), secret.encode()):
        raise HTTPException(401, "Wrong or missing tool token.")


def spoken_name(name: str) -> str:
    # the twin's name without its notes and brand, the way the UI says it ("ZenScreen MB169CK")
    return re.sub(r"^ASUS\s+", "", re.sub(r"\s*\(.*\)\s*$", "", name))


def library() -> list[dict]:
    out = []
    for path in sorted(LIBRARY.glob("*.json")):
        try:
            twin = load_twin(path.stem)
        except (OSError, ValueError):
            continue
        out.append({"id": twin.id, "name": spoken_name(twin.name), "size_mm": [round(v) for v in twin.bbox_mm()]})
    return out


def match_device(said: str | None) -> str | None:
    """The library twin a caller's words name ("the zen screen", "GX10"), or None."""
    if not said:
        return None
    flat = re.sub(r"[^a-z0-9]", "", said.lower())
    # a word this short ("a", "tv") would sit inside some name by chance and pick the wrong device
    if len(flat) < 3:
        return None
    for d in library():
        names = {re.sub(r"[^a-z0-9]", "", d["id"].lower()), re.sub(r"[^a-z0-9]", "", d["name"].lower())}
        if any(flat in n or (len(n) >= 4 and n in flat) for n in names):
            return d["id"]
    return None


def device_name(twin_id: str) -> str:
    try:
        return spoken_name(load_twin(twin_id).name)
    except (OSError, ValueError):
        return twin_id


@router.get("/devices")
async def devices(request: Request) -> dict:
    _check(request)
    return {"devices": library(), "other": "Any other device works too: give its width, depth and height in millimeters."}


class StartDesign(BaseModel):
    request: str = Field(min_length=3, max_length=600)
    # what the caller called the device ("ZenScreen"); null when they didn't say
    device: str | None = Field(None, max_length=120)


def why_stopped(reason: str | None) -> str | None:
    """A run's stop reason in fixed words: never an internal error message, which the agent would read aloud."""
    if not reason:
        return None
    if reason == live.STOPPED:
        return "it was stopped"
    if reason == live.REPLACED:
        return "it was replaced by a newer request"
    return "it hit an error on the GX10"


# what an API refusal means for a caller, in fixed words (the refusal's own text stays in the API's log)
START_REFUSED = {
    404: "I don't know that device. Give its width, depth and height in millimeters instead.",
    409: "The GX10 is busy with another job right now. Try again in a minute.",
    503: "Qwen on the GX10 isn't answering right now. Try again in a minute.",
}


def _reply(response) -> dict:
    # create_run answers a dict, or a JSONResponse holding a question
    if isinstance(response, JSONResponse):
        return json.loads(response.body)
    return response


@router.post("/start_design")
async def start_design(body: StartDesign, request: Request) -> dict:
    _check(request)
    # the same start as POST /runs, loaded here so main.py can include this router without an import loop
    from api.main import RunRequest, create_run

    wait = access.limiter.take("voice_tool_start", START_RULES)
    if wait is not None:
        return {"error": f"A design started moments ago. Try again in {int(wait) + 1} seconds."}
    device_id = match_device(body.device)
    text = body.request.strip()
    if body.device and device_id is None and body.device.lower() not in text.lower():
        # a device the library doesn't have: its name (and any sizes) go to the request reader with the rest
        text = f"{text} (device: {body.device.strip()})"
    try:
        answer = _reply(await create_run(RunRequest(request=text, device_id=device_id, n_designers=PHONE_DESIGNERS)))
    except HTTPException as e:
        access.limiter.give_back("voice_tool_start")
        log.info("talk to Caliper: start refused (%s): %s", e.status_code, e.detail)
        return {"error": START_REFUSED.get(e.status_code, "The GX10 couldn't start that design.")}
    if answer.get("question"):
        # nothing started: the caller answers first, and that answer shouldn't wait 30 s
        access.limiter.give_back("voice_tool_start")
        return {"question": answer["question"], "missing_info": answer.get("missing_info") or []}
    log.info("talk to Caliper started %s: %r", answer.get("run_id"), text[:120])
    return {"run_id": answer["run_id"], "designers": PHONE_DESIGNERS, "device": device_name(device_id) if device_id else None}


def _ready(design_id: str) -> bool | None:
    # the print check reads the STL once; a finished run's answer doesn't change
    if design_id not in _print_ready:
        _print_ready[design_id] = {"yes": True, "no": False}.get(voice._print_ready(design_id))
    return _print_ready[design_id]


@router.get("/run_status")
async def run_status(run_id: str, request: Request) -> dict:
    _check(request)
    if not re.fullmatch(r"run_[0-9a-f]{8}", run_id or ""):
        return {"state": "unknown", "last_event_sentence": "I don't know that run."}
    events = voice.run_events(run_id)
    if not events and store.get_run(run_id) is None:
        return {"state": "unknown", "last_event_sentence": "I don't know that run."}
    sentences = narrate.narrate(events, device_name)
    passed = [e for e in events if e.get("type") == "candidate_passed"]
    done = next((e for e in events if e.get("type") == "run_done"), None)
    # why a run ended early (stopped, or replaced by someone else's newer request): said instead of a result
    stopped = why_stopped(live.errors.get(run_id) or ((store.get_run(run_id) or {}).get("run") or {}).get("error"))
    winners = set(done.get("winners") or []) if done else {e["design_id"] for e in passed}
    weighed = [(e["report"].get("grams_est"), e["design_id"]) for e in passed
               if e["design_id"] in winners and e["report"].get("grams_est") is not None]
    best = None
    if weighed:
        grams, design_id = min(weighed)
        best = {"grams": voice.whole(grams), "design_id": design_id,
                "print_ready": await asyncio.to_thread(_ready, design_id) if done else None}
    first = min((e["t"] for e in passed), default=None)
    if done and stopped:
        sentences.append(f"This run ended before it finished: {stopped}.")
    return {
        "state": ("stopped" if stopped else "finished") if done else "running",
        "elapsed_s": round(done["t"] if done else max((e.get("t", 0) for e in events), default=0), 1),
        "designers": sum(1 for e in events if e.get("type") == "designer_started"),
        "passed": len(done.get("winners") or []) if done else len(passed),
        "dead": sum(1 for e in events if e.get("type") == "designer_dead"),
        "first_pass_s": None if first is None else round(first, 1),
        "best": best,
        "last_event_sentence": sentences[-1] if sentences else "The designers are starting.",
    }
