import io
import json
import struct
import wave
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from api import access, store, voice
from api.main import app

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "fixtures" / "demo_run.jsonl"
DEMO_RUN = "run_6d631895"
KEY = "sk_test_never_real_1234"
PHONE = "+15550008088"
VOICE_ENV = ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "ELEVENLABS_AGENT_ID", "ELEVENLABS_PHONE_NUMBER_ID",
             "CALIPER_NOTIFY_PHONE")


class Upstream(Exception):
    """Stands in for the SDK's ApiError: a status code and ElevenLabs' JSON body."""

    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(f"status {status_code}")
        self.status_code = status_code
        self.body = {"detail": {"status": "error", "message": message}}


class FakeElevenLabs:
    """Records every SDK call; `fail` holds exceptions to raise, one per call, before answering normally."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.fail: list[Exception] = []
        self.text_to_speech = SimpleNamespace(convert=self._tts)
        self.speech_to_text = SimpleNamespace(convert=self._stt)
        self.conversational_ai = SimpleNamespace(twilio=SimpleNamespace(outbound_call=self._call))

    def _record(self, name, args, kwargs):
        self.calls.append((name, args, kwargs))
        if self.fail:
            raise self.fail.pop(0)

    def _tts(self, *args, **kwargs):
        self._record("tts", args, kwargs)
        return iter([b"ID3", b"fake-mp3"])

    def _stt(self, *args, **kwargs):
        self._record("stt", args, kwargs)
        return SimpleNamespace(text="  make the base wider  ")

    def _call(self, *args, **kwargs):
        self._record("call", args, kwargs)
        return SimpleNamespace(success=True, message="ok", conversation_id="conv_test_1", call_sid="CA_test_1")

    def named(self, name: str) -> list:
        return [c for c in self.calls if c[0] == name]


@pytest.fixture
def fake(monkeypatch) -> FakeElevenLabs:
    sdk = FakeElevenLabs()
    monkeypatch.setattr(voice, "_client", lambda: sdk)
    return sdk


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "demo_assets")
    # whatever this machine's .env holds, every test starts with voice off
    for name in VOICE_ENV:
        monkeypatch.setenv(name, "")
    monkeypatch.setattr(voice, "_called", set())
    monkeypatch.setattr(voice, "_last_call", 0.0)
    # the print check needs the mesh stack; its own tests cover it
    monkeypatch.setattr(voice, "_print_ready", lambda design_id: "yes" if design_id else "no")
    # the GX10's own browser: a loopback address and no tunnel headers
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c


def turn_on(monkeypatch, calls: bool = False) -> None:
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice_a")
    if calls:
        monkeypatch.setenv("ELEVENLABS_AGENT_ID", "agent_test")
        monkeypatch.setenv("ELEVENLABS_PHONE_NUMBER_ID", "phnum_test")
        monkeypatch.setenv("CALIPER_NOTIFY_PHONE", PHONE)


def wav_bytes(seconds: float, rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(rate)
        w.writeframes(b"\x80" * int(seconds * rate))
    return buf.getvalue()


def finished_demo_run() -> None:
    # the recorded replay run, as a live run's log on disk
    path = store.run_log_path(DEMO_RUN)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEMO.read_text(encoding="utf-8"), encoding="utf-8")


def test_status_is_off_without_a_key(client, fake):
    body = client.get("/voice/status").json()
    assert body["enabled"] is False and body["call_enabled"] is False and body["phone"] == ""
    assert "stay on the GX10" in body["privacy"]
    assert body["privacy"].startswith("Voice uses ElevenLabs (cloud, optional). Only spoken requests, status sentences "
                                      "and a short run summary are sent. Device dimensions, designs and meshes stay on "
                                      "the GX10.")
    assert client.post("/voice/speak", json={"text": "hello"}).status_code == 503
    files = {"audio": ("a.wav", wav_bytes(1), "audio/wav")}
    assert client.post("/voice/transcribe", files=files).status_code == 503
    assert fake.calls == []


def test_status_masks_the_phone(client, monkeypatch):
    turn_on(monkeypatch, calls=True)
    # the Talk to Caliper agent's id is public (the browser widget embeds it); set here, whatever this machine's .env says
    monkeypatch.setenv("ELEVENLABS_TALK_AGENT_ID", "agent_talk")
    res = client.get("/voice/status")
    assert res.json() == {"enabled": True, "call_enabled": True, "privacy": voice.PRIVACY, "phone": "***-***-8088",
                          "talk_agent": "agent_talk"}
    assert PHONE not in res.text and "5550008088" not in res.text and KEY not in res.text


def test_speak_returns_mp3_and_caches_it(client, fake, monkeypatch, tmp_path):
    turn_on(monkeypatch)
    res = client.post("/voice/speak", json={"text": "Designer 6 passed."})
    assert res.status_code == 200 and res.headers["content-type"] == "audio/mpeg" and res.content == b"ID3fake-mp3"
    (_, args, kwargs), = fake.named("tts")
    assert args == ("voice_a",) and kwargs["text"] == "Designer 6 passed." and kwargs["model_id"] == voice.TTS_MODEL
    assert kwargs["request_options"] == {"timeout_in_seconds": 10, "max_retries": 0}
    cached = voice.cache_path("Designer 6 passed.", "voice_a")
    assert cached.parent == tmp_path / "artifacts" / "voice" and cached.read_bytes() == b"ID3fake-mp3"

    # the same sentence again comes from the cache; another voice is another file
    assert client.post("/voice/speak", json={"text": "Designer 6 passed."}).content == b"ID3fake-mp3"
    assert len(fake.named("tts")) == 1
    assert voice.cache_path("Designer 6 passed.", "voice_b") != cached


def test_speak_limits(client, fake, monkeypatch):
    turn_on(monkeypatch)
    assert client.post("/voice/speak", json={"text": "x" * 401}).status_code == 422
    assert client.post("/voice/speak", json={"text": ""}).status_code == 422
    assert client.post("/voice/speak", json={"text": "   "}).status_code == 422
    assert client.post("/voice/speak", json={"text": "x" * 400}).status_code == 200
    assert len(fake.named("tts")) == 1


def test_a_401_says_what_to_check_and_is_not_retried(client, fake, monkeypatch):
    turn_on(monkeypatch)
    fake.fail = [Upstream(401, "Invalid API key")]
    res = client.post("/voice/speak", json={"text": "hello"})
    assert res.status_code == 502
    detail = res.json()["detail"]
    assert "refused the API key (401)" in detail and "Invalid API key" in detail and "ELEVENLABS_API_KEY" in detail
    assert KEY not in res.text
    assert len(fake.named("tts")) == 1
    # nothing half-made lands in the cache
    assert not voice.cache_path("hello", "voice_a").exists()


def test_other_4xx_are_not_retried_and_5xx_once(client, fake, monkeypatch):
    turn_on(monkeypatch)
    fake.fail = [Upstream(422, "text too long")]
    res = client.post("/voice/speak", json={"text": "one"})
    assert res.status_code == 502 and "(422)" in res.json()["detail"] and len(fake.calls) == 1

    fake.calls.clear()
    fake.fail = [Upstream(503)]
    assert client.post("/voice/speak", json={"text": "two"}).status_code == 200
    assert len(fake.calls) == 2

    fake.calls.clear()
    fake.fail = [Upstream(500), Upstream(500)]
    assert client.post("/voice/speak", json={"text": "three"}).status_code == 502
    assert len(fake.calls) == 2


def test_timeouts_and_quota(client, fake, monkeypatch):
    turn_on(monkeypatch)
    fake.fail = [httpx.ReadTimeout("slow")]
    res = client.post("/voice/speak", json={"text": "slow"})
    assert res.status_code == 504 and "10 s" in res.json()["detail"] and len(fake.calls) == 1
    fake.fail = [Upstream(429, "quota exceeded")]
    res = client.post("/voice/speak", json={"text": "busy"})
    assert res.status_code == 429 and "quota exceeded" in res.json()["detail"]


def test_transcribe_sends_the_audio_to_scribe(client, fake, monkeypatch):
    turn_on(monkeypatch)
    audio = wav_bytes(2)
    res = client.post("/voice/transcribe", files={"audio": ("req.wav", audio, "audio/wav")}, data={"duration_s": "2.1"})
    assert res.status_code == 200 and res.json() == {"text": "make the base wider"}
    (_, _, kwargs), = fake.named("stt")
    assert kwargs["model_id"] == voice.STT_MODEL == "scribe_v2"
    assert kwargs["file"] == ("req.wav", audio, "audio/wav")
    # a browser's "audio/webm;codecs=opus" counts as webm
    webm = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
    res = client.post("/voice/transcribe", files={"audio": ("r.webm", webm, "audio/webm;codecs=opus")})
    assert res.status_code == 200


def test_transcribe_limits(client, fake, monkeypatch):
    turn_on(monkeypatch)
    post = lambda data, kind="audio/wav", **form: client.post(  # noqa: E731
        "/voice/transcribe", files={"audio": ("r", data, kind)}, data=form)
    assert post(b"\x00" * (2 * 1024 * 1024 + 1)).status_code == 413
    assert post(wav_bytes(32)).status_code == 413
    assert post(wav_bytes(5), duration_s="45").status_code == 413
    assert post(b"").status_code == 422
    assert post(b"hello", kind="text/plain").status_code == 415
    assert post(wav_bytes(30)).status_code == 200
    assert len(fake.named("stt")) == 1


def ogg_page(granule: int, payload: bytes = b"") -> bytes:
    return b"OggS" + bytes([0, 4]) + struct.pack("<q", granule) + b"\x00" * 13 + payload


def webm_with_cluster_at(ms: int) -> bytes:
    timecode = ms.to_bytes(3, "big")
    # EBML header, a cluster of unknown size, then its Timecode element (E7, 3 bytes)
    return (b"\x1a\x45\xdf\xa3\x80" + b"\x00" * 20 + b"\x1f\x43\xb6\x75\x01\xff\xff\xff\xff\xff\xff\xff"
            + b"\xe7\x83" + timecode + b"\xa3\x81\x00")


def test_audio_seconds_reads_the_container():
    assert voice.audio_seconds(wav_bytes(3)) == pytest.approx(3.0)
    opus = ogg_page(0, b"OpusHead") + ogg_page(48000 * 12)
    assert voice.audio_seconds(opus) == pytest.approx(12.0)
    assert voice.audio_seconds(webm_with_cluster_at(31_250)) == pytest.approx(31.25)
    assert voice.audio_seconds(b"not audio") is None


def test_run_summary_comes_from_the_events():
    facts = voice.run_facts([json.loads(line) for line in DEMO.read_text(encoding="utf-8").splitlines()])
    assert facts["designers"] == 8 and facts["winners"] == 2 and facts["first_designer"] == 3
    assert round(facts["first_pass_s"]) == 73 and round(facts["lightest_g"]) == 165
    # the same words ui/src/voice/narrate.test.mjs expects for run_done
    assert voice.done_sentence(facts) == "Done in 3 minutes. 2 of 8 designers passed. The lightest stand uses 165 grams."
    assert voice.run_facts([]) is None


def test_call_sends_only_the_summary_text(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    res = client.post("/voice/call", json={"run_id": DEMO_RUN})
    assert res.status_code == 200
    body = res.json()
    assert body["called"] is True and body["conversation_id"] == "conv_test_1" and body["phone"] == "***-***-8088"
    assert PHONE not in res.text

    (_, args, kwargs), = fake.named("call")
    assert args == ()
    assert set(kwargs) == {"agent_id", "agent_phone_number_id", "to_number", "conversation_initiation_client_data",
                           "request_options"}
    assert (kwargs["agent_id"], kwargs["agent_phone_number_id"], kwargs["to_number"]) == ("agent_test", "phnum_test", PHONE)
    assert list(kwargs["conversation_initiation_client_data"]) == ["dynamic_variables"]
    dynamic = kwargs["conversation_initiation_client_data"]["dynamic_variables"]
    assert set(dynamic) == {"summary", "details"}
    assert dynamic["summary"] == "Done in 3 minutes. 2 of 8 designers passed. The lightest stand uses 165 grams."
    details = dynamic["details"]
    assert "Lightest passing stand: 165 grams" in details and "First passing design: after 73 seconds, by designer 3" in details
    assert "Designers: 8, passed: 2" in details and "Print-ready (lightest design): yes" in details
    assert "Device twin accuracy: estimated" in details
    # plain words, no JSON and none of the design itself
    for leak in ("{", "[", "template", "params", "mesh", "stl", "op ", "bbox", "mm"):
        assert leak not in details.lower(), leak


def test_calls_are_blocked_through_the_tunnel(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    # what cloudflared and ngrok add to a request they forward
    for headers in ({"CF-Connecting-IP": "203.0.113.9"}, {"X-Forwarded-For": "203.0.113.9"},
                    {"X-Forwarded-Host": "caliper.trycloudflare.com"}):
        res = client.post("/voice/call", json={"run_id": DEMO_RUN, "auto": True}, headers=headers)
        assert res.status_code == 403 and res.json()["detail"] == access.CALL_REFUSED
        # and the public page never shows the call controls or the number
        status = client.get("/voice/status", headers=headers).json()
        assert status["enabled"] is True and status["call_enabled"] is False and status["phone"] == ""
    assert fake.named("call") == []
    # the blocked tries didn't use up the run's one automatic call
    assert client.post("/voice/call", json={"run_id": DEMO_RUN, "auto": True}).json()["called"] is True


def test_the_public_page_shares_a_voice_budget(client, fake, monkeypatch):
    turn_on(monkeypatch)
    # conftest switches the limits off; this test wants them, with the per-visitor ones out of the way
    monkeypatch.setattr(access, "limiter", access.Limiter())
    monkeypatch.setattr(access, "VOICE_RULES", [(1000, 3600.0)])
    monkeypatch.setattr(voice, "PUBLIC_SPEAK_RULES", [(2, 60.0)])
    monkeypatch.setattr(voice, "PUBLIC_TRANSCRIBE_RULES", [(1, 60.0)])
    tunnel = {"CF-Connecting-IP": "203.0.113.9"}
    say = lambda text, headers: client.post("/voice/speak", json={"text": text}, headers=headers).status_code
    assert [say(t, tunnel) for t in ("one", "two", "three")] == [200, 200, 429]
    # a sentence that's already cached costs nothing and still plays; the GX10's own browser has no budget
    assert say("one", tunnel) == 200
    assert [say(t, {}) for t in ("four", "five", "six")] == [200, 200, 200]
    assert len(fake.named("tts")) == 5

    files = {"audio": ("a.wav", wav_bytes(1), "audio/wav")}
    assert client.post("/voice/transcribe", files=files, headers=tunnel).status_code == 200
    assert client.post("/voice/transcribe", files=files, headers=tunnel).status_code == 429
    assert client.post("/voice/transcribe", files=files).status_code == 200


def test_calls_only_from_the_venue(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    outside = TestClient(app, client=("203.0.113.9", 40000))
    assert outside.post("/voice/call", json={"run_id": DEMO_RUN}).status_code == 403
    assert outside.get("/voice/status").json()["call_enabled"] is False
    assert fake.named("call") == []
    # a laptop on the venue's network, next to the GX10
    venue = TestClient(app, client=("169.233.72.20", 40000))
    assert venue.get("/voice/status").json()["call_enabled"] is True
    assert venue.post("/voice/call", json={"run_id": DEMO_RUN}).status_code == 200


def test_the_route_refuses_by_itself_too(client, fake, monkeypatch):
    # without the middleware's own refusal the route still says no
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    monkeypatch.setattr(access, "CALL_REFUSED", "refused by the route")
    monkeypatch.setattr(voice, "is_local", lambda request: False)
    res = client.post("/voice/call", json={"run_id": DEMO_RUN})
    assert res.status_code == 403 and res.json()["detail"] == "refused by the route"
    assert fake.named("call") == []


def test_no_call_when_calls_are_off(client, fake, monkeypatch):
    turn_on(monkeypatch)
    finished_demo_run()
    res = client.post("/voice/call", json={"run_id": DEMO_RUN})
    assert res.status_code == 503 and fake.calls == []
    assert client.get("/voice/status").json()["call_enabled"] is False


def test_auto_calls_ring_once_per_run(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    first = client.post("/voice/call", json={"run_id": DEMO_RUN, "auto": True}).json()
    second = client.post("/voice/call", json={"run_id": DEMO_RUN, "auto": True}).json()
    assert first["called"] is True and second == {"called": False, "reason": "already called for this run"}
    # after a restart too: the calls log remembers
    monkeypatch.setattr(voice, "_called", set())
    monkeypatch.setattr(voice, "_last_call", 0.0)
    assert client.post("/voice/call", json={"run_id": DEMO_RUN, "auto": True}).json()["called"] is False
    assert len(fake.named("call")) == 1


def test_manual_calls_wait_for_the_cooldown(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    assert client.post("/voice/call", json={"run_id": DEMO_RUN}).status_code == 200
    res = client.post("/voice/call", json={"run_id": DEMO_RUN})
    assert res.status_code == 429 and len(fake.named("call")) == 1


def test_call_needs_a_finished_run_and_a_real_id(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    assert client.post("/voice/call", json={"run_id": "run_00000000"}).status_code == 409
    assert client.post("/voice/call", json={"run_id": "../../etc"}).status_code == 422
    assert fake.calls == []


def test_a_failed_call_is_not_retried_and_can_ring_again(client, fake, monkeypatch):
    turn_on(monkeypatch, calls=True)
    finished_demo_run()
    fake.fail = [Upstream(503)]
    res = client.post("/voice/call", json={"run_id": DEMO_RUN, "auto": True})
    assert res.status_code == 502 and len(fake.named("call")) == 1
    assert DEMO_RUN not in voice._called


def test_mask_phone():
    assert voice.mask_phone("+1 (925) 555-8088") == "***-***-8088"
    assert voice.mask_phone("") == ""
