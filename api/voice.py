"""Caliper Voice through ElevenLabs: spoken requests to text, our own sentences read aloud, and the phone call."""
# optional: with no key in .env voice is off and the UI hides it. Only spoken requests, our own deterministic sentences
# and a short text run summary leave the GX10.

import asyncio
import hashlib
import json
import logging
import os
import re
import struct
import threading
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from api import access, store, ws

log = logging.getLogger(__name__)
router = APIRouter(prefix="/voice")

# current ids from elevenlabs.io/docs/overview/models (checked 2026-10-11): Flash v2.5 is the lowest-latency
# text-to-speech model (the turbo ones are deprecated), Scribe v2 the batch speech-to-text model (v1 is deprecated)
TTS_MODEL = "eleven_flash_v2_5"
STT_MODEL = "scribe_v2"
TTS_FORMAT = "mp3_44100_128"
TIMEOUT_S = 10
MAX_AUDIO_BYTES = 2 * 1024 * 1024
MAX_AUDIO_S = 30
# a little room for the recorder stopping a moment after its 30 s timer
_AUDIO_SLACK_S = 1.5
MAX_SPEAK_CHARS = 400
# manual calls: at most one per this many seconds, so a double click doesn't ring the phone twice
CALL_COOLDOWN_S = 60
AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"}
PRIVACY = (
    "Voice uses ElevenLabs (cloud, optional). Only spoken requests, status sentences and a short run summary are "
    "sent. Device dimensions, designs and meshes stay on the GX10. The phone agent's answers come from Qwen on the "
    "GX10; ElevenLabs provides the voice."
)
# through the tunnel anyone can reach these, so the public page shares a budget (most hits, window in seconds);
# the GX10's own browser and its network have none
PUBLIC_SPEAK_RULES = [(20, 60.0), (300, 3600.0)]
PUBLIC_TRANSCRIBE_RULES = [(6, 60.0), (60, 3600.0)]


def _env(name: str) -> str:
    # read on every request, so a changed .env applies after an API restart without code changes
    return os.getenv(name, "").strip()


def enabled() -> bool:
    return bool(_env("ELEVENLABS_API_KEY") and _env("ELEVENLABS_VOICE_ID"))


def call_enabled() -> bool:
    return enabled() and all(
        _env(n) for n in ("ELEVENLABS_AGENT_ID", "ELEVENLABS_PHONE_NUMBER_ID", "CALIPER_NOTIFY_PHONE")
    )


def is_local(request: Request) -> bool:
    """True for the GX10's own browser or a machine at the venue; False for anything through the tunnel."""
    return access.is_local(request.scope)


def _public_budget(request: Request, name: str, rules: list[tuple[int, float]]) -> None:
    if is_local(request):
        return
    wait = access.limiter.take(f"voice_public_{name}", rules)
    if wait is not None:
        raise HTTPException(429, "Voice on the public page is busy. Try again in a minute.",
                            headers={"Retry-After": str(int(wait) + 1)})


def mask_phone(number: str) -> str:
    """Only the last 4 digits, the way the UI shows the number: ***-***-8088."""
    digits = re.sub(r"\D", "", number)
    return f"***-***-{digits[-4:]}" if len(digits) >= 4 else ""


def _client():
    # loaded here so the API still starts on a machine without the SDK; tests swap this for a fake
    from elevenlabs.client import ElevenLabs

    return ElevenLabs(api_key=_env("ELEVENLABS_API_KEY"), timeout=TIMEOUT_S)


# every SDK call: our own 10 s timeout and no SDK retries (it would retry 429s, and a call must never ring twice)
_OPTIONS = {"timeout_in_seconds": TIMEOUT_S, "max_retries": 0}


def _upstream_message(body) -> str:
    # ElevenLabs puts its reason in detail.message (or detail as a string)
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        return str(detail.get("message") or detail.get("status") or "")
    if isinstance(detail, str):
        return detail
    return ""


def _error(e: Exception, what: str) -> HTTPException:
    """A clear HTTP error for an ElevenLabs failure; never includes the key."""
    if isinstance(e, httpx.TimeoutException):
        return HTTPException(504, f"ElevenLabs didn't answer within {TIMEOUT_S} s ({what}). Try again.")
    if isinstance(e, httpx.HTTPError):
        return HTTPException(502, f"Couldn't reach ElevenLabs ({what}): {type(e).__name__}. Check the GX10's internet.")
    status = getattr(e, "status_code", None)
    if not isinstance(status, int):
        log.exception("voice %s failed", what)
        return HTTPException(500, f"Voice {what} failed: {type(e).__name__}")
    said = _upstream_message(getattr(e, "body", None))
    if status == 401:
        return HTTPException(502, "ElevenLabs refused the API key (401)"
                                  f"{': ' + said if said else ''}. Check ELEVENLABS_API_KEY and its permissions.")
    if status == 429:
        return HTTPException(429, f"ElevenLabs is busy or out of credits (429){': ' + said if said else ''}.")
    if 400 <= status < 500:
        return HTTPException(502, f"ElevenLabs rejected the {what} request ({status}){': ' + said if said else ''}.")
    return HTTPException(502, f"ElevenLabs had a server error ({status}) during {what}. Try again in a moment.")


def _once_more_on_5xx(fn):
    """Runs fn, and once more if ElevenLabs had a server error or a dropped connection; never on 4xx or timeouts."""
    try:
        return fn()
    except Exception as e:
        status = getattr(e, "status_code", None)
        transient = (isinstance(status, int) and status >= 500) or (
            isinstance(e, httpx.TransportError) and not isinstance(e, httpx.TimeoutException)
        )
        if not transient:
            raise
        log.warning("ElevenLabs %s; trying once more", status or type(e).__name__)
        return fn()


class VoiceStatus(BaseModel):
    enabled: bool
    call_enabled: bool
    privacy: str
    # the number calls go to, masked (***-***-8088); "" when calls are off
    phone: str = ""
    # the Talk to Caliper agent for the browser widget (scripts/talk_agent.py); "" when there is none
    talk_agent: str = ""


@router.get("/status")
async def status(request: Request) -> VoiceStatus:
    # through the tunnel the call controls stay hidden: the public site can't ring the phone
    calls = call_enabled() and is_local(request)
    return VoiceStatus(
        enabled=enabled(), call_enabled=calls, privacy=PRIVACY,
        phone=mask_phone(_env("CALIPER_NOTIFY_PHONE")) if calls else "",
        talk_agent=_env("ELEVENLABS_TALK_AGENT_ID") if enabled() else "",
    )


def _need_voice() -> None:
    if not enabled():
        raise HTTPException(503, "Voice is off: set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID in ~/caliper-api/.env")


def _vint(data: bytes, i: int) -> tuple[int, int]:
    # an EBML variable-length number: (value, its length in bytes)
    first = data[i]
    length = 1
    while length <= 8 and not first & (0x80 >> (length - 1)):
        length += 1
    if length > 8 or i + length > len(data):
        raise ValueError("bad EBML number")
    value = first & (0xFF >> length)
    for b in data[i + 1:i + length]:
        value = value << 8 | b
    return value, length


def audio_seconds(data: bytes) -> float | None:
    """How long a recording is, read from its container: exact for WAV and Ogg, at least this long for WebM.
    None when the file doesn't say."""
    try:
        if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
            # walk the chunks for fmt (byte rate) and data (length)
            i, rate, size = 12, None, None
            while i + 8 <= len(data):
                cid, n = data[i:i + 4], struct.unpack_from("<I", data, i + 4)[0]
                if cid == b"fmt ":
                    rate = struct.unpack_from("<I", data, i + 16)[0]
                elif cid == b"data":
                    size = min(n, len(data) - i - 8)
                    break
                i += 8 + n + (n & 1)
            return size / rate if rate and size is not None else None
        if data[:4] == b"OggS":
            # the last page's granule position counts samples; Opus always counts at 48 kHz
            last = data.rfind(b"OggS")
            granule = struct.unpack_from("<q", data, last + 6)[0]
            rate = 48000
            vorbis = data.find(b"\x01vorbis")
            if vorbis != -1 and data.find(b"OpusHead") == -1:
                rate = struct.unpack_from("<I", data, vorbis + 12)[0]
            return granule / rate if granule > 0 and rate else None
        if data[:4] == b"\x1a\x45\xdf\xa3":
            # browser recordings leave Duration out, so read the last cluster's start time (ms at the default scale)
            last = data.rfind(b"\x1f\x43\xb6\x75")
            if last == -1:
                return None
            _, n = _vint(data, last + 4)
            i = last + 4 + n
            if data[i] != 0xE7:
                return None
            size, n = _vint(data, i + 1)
            return int.from_bytes(data[i + 1 + n:i + 1 + n + size], "big") / 1000
    except (struct.error, ValueError, IndexError):
        return None
    return None


@router.post("/transcribe")
async def transcribe(request: Request, audio: UploadFile = File(...), duration_s: float | None = Form(None)) -> dict:
    """A short spoken request (webm, ogg or wav; 30 s and 2 MB at most) to text, with ElevenLabs Scribe."""
    _need_voice()
    _public_budget(request, "transcribe", PUBLIC_TRANSCRIBE_RULES)
    kind = (audio.content_type or "").split(";")[0].strip().lower()
    if kind not in AUDIO_TYPES:
        raise HTTPException(415, f"Send webm, ogg or wav audio, not {kind or 'an unknown type'}.")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, f"The recording is over {MAX_AUDIO_BYTES // (1024 * 1024)} MB; keep it under {MAX_AUDIO_S} s.")
    if not data:
        raise HTTPException(422, "The recording is empty.")
    seconds = audio_seconds(data)
    longest = max(s for s in (seconds, duration_s, 0.0) if s is not None)
    if longest > MAX_AUDIO_S + _AUDIO_SLACK_S:
        raise HTTPException(413, f"The recording is {longest:.0f} s long; {MAX_AUDIO_S} s is the most.")

    def run():
        client = _client()
        return client.speech_to_text.convert(
            model_id=STT_MODEL, file=(audio.filename or f"request.{kind.split('/')[-1]}", data, kind),
            language_code="en", tag_audio_events=False, request_options=_OPTIONS,
        )

    try:
        result = await asyncio.to_thread(_once_more_on_5xx, run)
    except Exception as e:
        raise _error(e, "speech-to-text")
    text = (getattr(result, "text", "") or "").strip()
    return {"text": text}


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SPEAK_CHARS)


def _cache_dir() -> Path:
    return store.artifact_dir() / "voice"


def cache_path(text: str, voice_id: str, model: str = TTS_MODEL) -> Path:
    key = hashlib.sha256("\n".join((text, voice_id, model)).encode("utf-8")).hexdigest()
    return _cache_dir() / f"{key}.mp3"


@router.post("/speak")
async def speak(body: SpeakRequest, request: Request) -> FileResponse:
    """One of Caliper's own sentences as MP3, made once and then served from artifacts/voice/."""
    _need_voice()
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Nothing to say.")
    voice_id = _env("ELEVENLABS_VOICE_ID")
    path = cache_path(text, voice_id)
    if not path.is_file():
        # a cached sentence costs nothing, so only new ones count
        _public_budget(request, "speak", PUBLIC_SPEAK_RULES)
        def run() -> bytes:
            client = _client()
            # the SDK streams chunks, and an error can come with any of them, so join inside the try
            return b"".join(client.text_to_speech.convert(
                voice_id, text=text, model_id=TTS_MODEL, output_format=TTS_FORMAT, request_options=_OPTIONS,
            ))

        try:
            audio = await asyncio.to_thread(_once_more_on_5xx, run)
        except Exception as e:
            raise _error(e, "text-to-speech")
        if not audio:
            raise HTTPException(502, "ElevenLabs sent back no audio.")
        path.parent.mkdir(parents=True, exist_ok=True)
        # written whole, then renamed, so a half-written file is never served from the cache
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(audio)
        tmp.replace(path)
    return FileResponse(path, media_type="audio/mpeg")


def run_events(run_id: str) -> list[dict]:
    """The run's events: from this process's socket history, else from the live run's log on disk."""
    run = ws._runs.get(run_id)
    lines = list(run.history) if run is not None else []
    if not lines:
        path = store.run_log_path(run_id)
        if path.is_file():
            lines = path.read_text(encoding="utf-8").splitlines()
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return events


def whole(x: float) -> int:
    # half up, like Math.round in the UI's narrator (Python's round() rounds 124.5 to 124)
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def say_number(n: int) -> str:
    words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]
    return words[n] if 0 <= n < len(words) else str(n)


def say_duration(seconds: float) -> str:
    # under two minutes in seconds, then whole minutes; rounded half up, like Math.round in the UI's narrator
    if seconds < 120:
        s = whole(seconds)
        return f"{s} second{'' if s == 1 else 's'}"
    m = whole(seconds / 60)
    return f"{m} minute{'' if m == 1 else 's'}"


def run_facts(events: list[dict]) -> dict | None:
    """What a finished run's events say, the numbers the summary and the call use; None before run_done."""
    done = next((e for e in events if e.get("type") == "run_done"), None)
    if done is None:
        return None
    passed = {e["design_id"]: e for e in events if e.get("type") == "candidate_passed"}
    winners = [passed[w] for w in done.get("winners", []) if w in passed]
    grams = [w["report"].get("grams_est") for w in winners if w["report"].get("grams_est") is not None]
    sheet = next((e["sheet"] for e in events if e.get("type") == "spec_ready"), {})
    first = min(winners, key=lambda w: w["t"]) if winners else None
    lightest = min(winners, key=lambda w: w["report"]["grams_est"]) if grams else None
    return {
        "designers": sum(1 for e in events if e.get("type") == "designer_started"),
        "winners": len(done.get("winners", [])),
        "seconds": done["t"],
        "first_pass_s": first["t"] if first else None,
        "first_designer": first["designer_id"] if first else None,
        "lightest_g": lightest["report"]["grams_est"] if lightest else None,
        "lightest_id": lightest["design_id"] if lightest else None,
        "part": sheet.get("part_type") or "part",
        "device_id": sheet.get("device_id"),
    }


def done_sentence(facts: dict) -> str:
    """The run_done sentence, word for word what ui/src/voice/narrate.ts says."""
    n, won = facts["designers"], facts["winners"]
    parts = [f"Done in {say_duration(facts['seconds'])}."]
    if won == 0:
        parts.append(f"None of the {n} designers passed." if n != 1 else "The designer didn't pass.")
    else:
        parts.append(f"{won} of {n} designer{'' if n == 1 else 's'} passed.")
    if facts["lightest_g"] is not None:
        lightest = "The lightest" if won > 1 else "The"
        parts.append(f"{lightest} {facts['part']} uses {whole(facts['lightest_g'])} grams.")
    return " ".join(parts)


class CallRequest(BaseModel):
    run_id: str = Field(pattern=r"^run_[0-9a-f]{8}$")
    # true for the "Call me when it's done" toggle: those ring once per run, however many screens have it on
    auto: bool = False


_call_lock = threading.Lock()
# runs an automatic call already went out for, and when the last call started (for the manual cooldown)
_called: set[str] = set()
_last_call = 0.0


def _calls_log() -> Path:
    return _cache_dir() / "calls.jsonl"


def _load_called() -> None:
    # the runs called before a restart, so a reconnecting screen can't ring again for them
    if _called or not _calls_log().is_file():
        return
    for line in _calls_log().read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("auto"):
            _called.add(row["run_id"])


def _print_ready(design_id: str | None) -> str:
    if not design_id:
        return "no"
    from api import print as print_api

    try:
        report, _ = print_api.design_report(design_id)
    except Exception as e:
        log.warning("print check for the call (%s) failed: %s", design_id, e)
        return "not checked"
    return "yes" if report.print_ready else "no"


def call_details(run_id: str, facts: dict) -> str:
    """The short plain-text run summary the agent answers from. Text only, no geometry."""
    from twins.accuracy import accuracy_note, twin_accuracy
    from twins.models import load_twin

    run = (store.get_run(run_id) or {}).get("run", {}) if store.db_path().is_file() else {}
    device = facts["device_id"] or run.get("device_id")
    accuracy, name = "unknown", device or "the device"
    try:
        twin = load_twin(device) if device else None
    except (OSError, ValueError):
        twin = None
    if twin is not None:
        name = re.sub(r"\s*\(.*\)$", "", twin.name)
        accuracy = twin_accuracy(twin)
    note = accuracy_note(accuracy)
    lines = [
        f"Request: {(run.get('request') or 'not recorded')[:300]}",
        f"Device: {name}",
        f"Designers: {facts['designers']}, passed: {facts['winners']}",
        f"Run time: {whole(facts['seconds'])} seconds",
        "First passing design: "
        + (f"after {whole(facts['first_pass_s'])} seconds, by designer {facts['first_designer']}"
           if facts["first_pass_s"] is not None else "none"),
        f"Lightest passing {facts['part']}: "
        + (f"{whole(facts['lightest_g'])} grams" if facts["lightest_g"] is not None else "none"),
        f"Print-ready (lightest design): {_print_ready(facts['lightest_id'])}",
        f"Device twin accuracy: {accuracy}{' (' + note + ')' if note else ''}",
    ]
    return ". ".join(lines) + "."


@router.post("/call")
async def call(body: CallRequest, request: Request) -> dict:
    """Rings CALIPER_NOTIFY_PHONE through the ElevenLabs agent: it reads the run summary, and Qwen answers questions."""
    global _last_call
    if not is_local(request):
        # the access middleware already refuses these; kept here so the rule doesn't depend on it
        raise HTTPException(403, access.CALL_REFUSED)
    if not call_enabled():
        raise HTTPException(503, "Phone calls are off: they need ELEVENLABS_AGENT_ID, ELEVENLABS_PHONE_NUMBER_ID and "
                                 "CALIPER_NOTIFY_PHONE in ~/caliper-api/.env")
    facts = run_facts(run_events(body.run_id))
    if facts is None:
        raise HTTPException(409, f"{body.run_id} hasn't finished (or this API never saw it), so there's no summary yet.")
    with _call_lock:
        _load_called()
        if body.auto and body.run_id in _called:
            return {"called": False, "reason": "already called for this run"}
        wait = CALL_COOLDOWN_S - (time.monotonic() - _last_call)
        if _last_call and wait > 0:
            raise HTTPException(429, f"A call went out moments ago; try again in {wait:.0f} s.")
        # claimed before ringing, so a second screen's auto call can't slip in while this one dials
        if body.auto:
            _called.add(body.run_id)
        _last_call = time.monotonic()
    summary = done_sentence(facts)
    details = await asyncio.to_thread(call_details, body.run_id, facts)

    def run():
        client = _client()
        return client.conversational_ai.twilio.outbound_call(
            agent_id=_env("ELEVENLABS_AGENT_ID"),
            agent_phone_number_id=_env("ELEVENLABS_PHONE_NUMBER_ID"),
            to_number=_env("CALIPER_NOTIFY_PHONE"),
            conversation_initiation_client_data={"dynamic_variables": {"summary": summary, "details": details}},
            request_options=_OPTIONS,
        )

    try:
        # never retried: a retry could ring the phone twice
        result = await asyncio.to_thread(run)
    except Exception as e:
        with _call_lock:
            _called.discard(body.run_id)
        raise _error(e, "phone call")
    if not getattr(result, "success", False):
        with _call_lock:
            _called.discard(body.run_id)
        raise HTTPException(502, f"ElevenLabs couldn't start the call: {getattr(result, 'message', '') or 'no reason given'}")
    conversation_id = getattr(result, "conversation_id", None)
    call_sid = getattr(result, "call_sid", None) or getattr(result, "callSid", None)
    log.info("voice call for %s to %s: conversation %s", body.run_id, mask_phone(_env("CALIPER_NOTIFY_PHONE")),
             conversation_id)
    row = {"run_id": body.run_id, "auto": body.auto, "conversation_id": conversation_id, "call_sid": call_sid,
           "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    try:
        _calls_log().parent.mkdir(parents=True, exist_ok=True)
        with _calls_log().open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError as e:
        log.warning("couldn't log the call: %s", e)
    return {"called": True, "conversation_id": conversation_id, "call_sid": call_sid, "summary": summary,
            "phone": mask_phone(_env("CALIPER_NOTIFY_PHONE"))}
