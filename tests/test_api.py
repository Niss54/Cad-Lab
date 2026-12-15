import asyncio
import importlib.util
import json
import math
import platform
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from fastapi.testclient import TestClient

from api import live, replay, store, telemetry
from api.events import (
    CandidatePassedEvent,
    DesignerStartedEvent,
    RepairStartedEvent,
    RunDoneEvent,
    SpecReadyEvent,
    SweepProgressEvent,
    TelemetryEvent,
    TemplateReadyEvent,
    parse_event,
)
from api.main import app
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "sample_events.jsonl"
RUN = {"request": "a stand for my ZenScreen", "device_id": "zenscreen", "n_designers": 16, "time_budget_s": 90, "mode": "grammar"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "demo_assets")
    # replay tests play the sample run, whatever fixtures/demo_run.jsonl holds; ~40 s played 40x faster
    monkeypatch.setenv("REPLAY", "true")
    monkeypatch.setattr(replay, "fixture_path", lambda: SAMPLE)
    monkeypatch.setenv("REPLAY_SPEED", "40")
    # the demo settings' own defaults, whatever this machine's .env says
    for name in ("DEMO_N", "DEMO_ITERS", "DEMO_BUDGET_S"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as c:
        yield c


def read_until_done(client, run_id: str) -> list:
    events = []
    deadline = time.monotonic() + 30
    with client.websocket_connect(f"/ws/runs/{run_id}") as sock:
        while not events or not isinstance(events[-1], RunDoneEvent):
            assert time.monotonic() < deadline, "no run_done within 30 s"
            events.append(parse_event(sock.receive_text()))
    return events


def play(client) -> tuple[str, list]:
    """Start a run and read its socket until run_done."""
    run_id = client.post("/runs", json=RUN).json()["run_id"]
    return run_id, read_until_done(client, run_id)


def test_run_streams_valid_events_ending_with_run_done(client, tmp_path):
    run_id, events = play(client)
    assert all(e.run_id == run_id for e in events)
    assert sum(isinstance(e, RunDoneEvent) for e in events) == 1
    assert {"spec_ready", "designer_started", "template_ready", "candidate_passed"} <= {e.type for e in events}

    # design ids carry the run id, everywhere they appear
    passed = [e for e in events if isinstance(e, CandidatePassedEvent)]
    for e in passed:
        assert e.design_id.startswith(f"{run_id}-") and e.report.sample_id.startswith(f"{run_id}-")
        assert e.report.design_id == e.design_id and e.stl_url == f"/designs/{e.design_id}/stl"
    assert events[-1].winners == [e.design_id for e in passed]

    # the winners were saved, so a reconnecting UI can resync from GET /runs/{id}
    run = client.get(f"/runs/{run_id}").json()
    assert run["run"]["source"] == "replay" and run["run"]["mode"] == "grammar"
    assert run["run"]["constraint"]["device_id"] == "zenscreen"
    assert {d["id"] for d in run["designs"] if d["best_report"]} == set(events[-1].winners)

    # no STL files yet, so the UI is told not to ask for any
    assert not any(d["has_stl"] or d["has_png"] for d in run["designs"])

    # a renamed design still serves the STL recorded under its original id
    winner = events[-1].winners[0]
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts" / f"{winner.removeprefix(run_id + '-')}.stl").write_bytes(b"solid t\nendsolid t\n")
    r = client.get(f"/designs/{winner}/stl")
    assert r.status_code == 200 and r.content.startswith(b"solid")
    has = {d["id"]: d["has_stl"] for d in client.get(f"/runs/{run_id}").json()["designs"]}
    assert has[winner] and not any(v for k, v in has.items() if k != winner)


def test_replay_socket_gets_only_recorded_telemetry(client, monkeypatch):
    # slow enough that the 2 Hz sampler ticks several times while the socket is open
    monkeypatch.setenv("REPLAY_SPEED", "10")
    monkeypatch.setattr(telemetry, "_latest", None)
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    recorded = {e.model_dump_json(exclude={"run_id"}) for e in map(parse_event, lines) if isinstance(e, TelemetryEvent)}

    _, events = play(client)
    got = [e for e in events if isinstance(e, TelemetryEvent)]
    assert got and all(e.model_dump_json(exclude={"run_id"}) in recorded for e in got)
    assert telemetry.latest() is not None, "the sampler never ran, so this test proved nothing"


def test_two_replays_get_different_design_ids(client):
    first_id, first = play(client)
    _, second = play(client)
    a, b = set(first[-1].winners), set(second[-1].winners)
    assert a and b and a.isdisjoint(b)
    # the second replay didn't take over the first one's designs
    assert {d["id"] for d in client.get(f"/runs/{first_id}").json()["designs"]} == a


def test_null_gpu_util_parses():
    line = '{"type":"telemetry","run_id":"r","t":0.5,"gpu_util":null,"tok_per_s":0,"cpu_cores":[1.0],"checks_per_s":0,"mem_used_gb":1.5}'
    assert parse_event(line).gpu_util is None
    sample = {"gpu_util": None, "tok_per_s": 0.0, "cpu_cores": [1.0], "checks_per_s": 0.0, "mem_used_gb": 1.5}
    assert parse_event(telemetry.event_json("r", 0.5, sample)).gpu_util is None


def test_unknown_device_and_run(client):
    assert client.post("/runs", json={**RUN, "device_id": "toaster"}).status_code == 404
    assert client.get("/runs/run_nope").status_code == 404


def test_twins_and_files(client, tmp_path):
    twins = client.get("/twins").json()
    ids = {t["id"] for t in twins}
    assert {"gx10", "zenscreen"} <= ids
    # each twin says how far its numbers can be trusted, so the UI never reads that out of the name
    from twins.accuracy import twin_accuracy

    assert all(t["accuracy"] == twin_accuracy(t["name"]) for t in twins)
    assert next(t for t in twins if t["id"] == "gx10")["accuracy"] == "measured"
    assert client.get("/designs/nope/stl").status_code == 404
    assert client.get("/designs/nope/png").status_code == 404

    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts" / "d00r0.stl").write_bytes(b"solid t\nendsolid t\n")
    (tmp_path / "artifacts" / "d00r0.png").write_bytes(PNG)
    r = client.get("/designs/d00r0/stl")
    assert r.status_code == 200 and r.content.startswith(b"solid")
    r = client.get("/designs/d00r0/png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == PNG


def test_telemetry_has_one_entry_per_core(client):
    s = client.get("/telemetry").json()
    # 20 on the GX10
    assert len(s["cpu_cores"]) == psutil.cpu_count()
    assert s["mem_used_gb"] > 0
    assert s["gpu_util"] is None or 0 <= s["gpu_util"] <= 100


def test_check_rate_counts_new_samples_over_two_seconds():
    rate = telemetry.CheckRate()
    rate.note("r", 0, 10, now=100.0)
    rate.note("r", 0, 30, now=100.5)
    rate.note("r", 1, 8, now=101.0)
    # designer 0 moved on to a new template: its count starts over
    rate.note("r", 0, 4, now=101.5)
    assert rate.rate(now=101.5) == pytest.approx((10 + 20 + 8 + 4) / 2)
    # only the last 2 s count
    assert rate.rate(now=103.2) == pytest.approx(4 / 2)


def test_token_rate_from_slots():
    def slots(*decoded):
        return [{"id": i, "id_task": task, "next_token": [{"n_decoded": n}]} for i, (task, n) in enumerate(decoded)]

    tokens = telemetry.TokenRate()
    assert tokens.update(slots((1, 10), (2, 0)), now=10.0) == 0.0
    # slot 0 decoded 40 more; slot 1 took a new task, whose first count isn't trusted (it can be the old task's)
    assert tokens.update(slots((1, 50), (3, 4000)), now=10.5) == pytest.approx(40 / 0.5)
    # from then on the new task's growth counts
    assert tokens.update(slots((1, 50), (3, 4015)), now=11.0) == pytest.approx(15 / 0.5)
    # nothing new
    assert tokens.update(slots((1, 50), (3, 4015)), now=11.5) == 0.0


# a fake search.loop.run_design: one designer that passes after one fix, emitting what the loop emits
PNG = b"\x89PNG\r\n\x1a\nfake"
_SAMPLE_EVENTS = [parse_event(line) for line in SAMPLE.read_text(encoding="utf-8").splitlines()]
_SHEET = next(e.sheet for e in _SAMPLE_EVENTS if e.type == "spec_ready")
_TEMPLATE = next(e.template for e in _SAMPLE_EVENTS if e.type == "template_ready")
_REPORT = next(e.report for e in _SAMPLE_EVENTS if e.type == "candidate_passed")
_RECS = {
    "summary": "the slot is too shallow to hold the screen",
    "recommendations": [
        {
            "kind": "fix",
            "issue": "back (+Y) face: 120 mm2 contact, top of contact 8 mm up",
            "evidence": "check:supported",
            "change": {"action": "set_param", "name": "block_h", "value": 30},
            "expected": "contact reaches 25 mm up the back",
            "confidence": 0.8,
        }
    ],
}


class FakeLoop:
    def __init__(self) -> None:
        self.gate = threading.Event()
        self.calls: list[dict] = []

    async def run_design(self, request, twin, **kw):
        self.calls.append({"request": request, "twin": twin.id, **kw})
        run_id, emit, art = kw["run_id"], kw["emit"], Path(kw["artifact_dir"])
        art.mkdir(parents=True, exist_ok=True)
        t = iter(range(100))
        emit(SpecReadyEvent(run_id=run_id, t=next(t), sheet=_SHEET))
        emit(DesignerStartedEvent(run_id=run_id, t=next(t), designer_id=0, hint="cradle"))
        emit(TemplateReadyEvent(run_id=run_id, t=next(t), designer_id=0, template=_TEMPLATE))
        emit(SweepProgressEvent(run_id=run_id, t=next(t), designer_id=0, evaluated=32, passed=0, total=65))
        emit(RepairStartedEvent(run_id=run_id, t=next(t), designer_id=0, summary="slot too shallow", attempt=1))
        reviewed, win = f"{run_id}-d00i0", f"{run_id}-d00i1"
        (art / f"{reviewed}.png").write_bytes(PNG)
        # CALIPER_08's two events come as plain dicts, like the loop sends them
        emit({"type": "recommendations_ready", "run_id": run_id, "t": next(t), "designer_id": 0, "iteration": 1, "recs": _RECS})
        emit({
            "type": "iteration_done", "run_id": run_id, "t": next(t), "designer_id": 0, "iteration": 1,
            "report": _REPORT.model_dump(mode="json"), "png_urls": [f"/designs/{reviewed}/png"], "kept": True,
        })
        (art / f"{win}.stl").write_bytes(b"solid t\nendsolid t\n")
        (art / f"{win}.png").write_bytes(PNG)
        report = _REPORT.model_copy(update={"design_id": win, "sample_id": f"{win}-best"})
        emit(CandidatePassedEvent(run_id=run_id, t=next(t), designer_id=0, design_id=win, report=report, stl_url=f"/designs/{win}/stl"))
        # hold the run open until the test lets it finish
        await asyncio.to_thread(self.gate.wait, 10)
        emit(RunDoneEvent(run_id=run_id, t=next(t), winners=[win]))
        return SimpleNamespace(winners=[win], seconds=1.0)


@pytest.fixture
def fake_loop(client, monkeypatch):
    monkeypatch.setenv("REPLAY", "false")
    fake = FakeLoop()
    monkeypatch.setattr(live, "_load_run_design", lambda: fake.run_design)
    yield fake
    fake.gate.set()
    # let the run thread give the live slot back before the next test
    deadline = time.monotonic() + 5
    while live.current() is not None and time.monotonic() < deadline:
        time.sleep(0.05)


def _export_module():
    spec = importlib.util.spec_from_file_location("export_run", ROOT / "scripts" / "export_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_live_run_streams_the_loop_and_serves_its_files(client, fake_loop, tmp_path, monkeypatch):
    r = client.post("/runs", json={**RUN, "n_designers": 4, "time_budget_s": None})
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    assert client.get(f"/runs/{run_id}").json()["run"]["source"] == "live"

    fake_loop.gate.set()
    events = read_until_done(client, run_id)
    call = fake_loop.calls[0]
    # the request set 4 designers; iterations and budget are the demo defaults
    assert (call["n"], call["max_iters"], call["k"], call["time_budget_s"], call["use_render"]) == (4, 5, 64, 600, True)
    types = [e.type for e in events if e.type != "telemetry"]
    assert types == [
        "spec_ready", "designer_started", "template_ready", "sweep_progress", "repair_started",
        "recommendations_ready", "iteration_done", "candidate_passed", "run_done",
    ]
    recs = next(e for e in events if e.type == "recommendations_ready").recs
    assert recs.recommendations[0].change.action == "set_param"

    win = events[-1].winners[0]
    design = client.get(f"/runs/{run_id}").json()["designs"][0]
    assert design["id"] == win and design["has_stl"] and design["has_png"] and design["hint"] == "cradle"
    assert client.get(f"/designs/{win}/stl").content.startswith(b"solid")
    reviewed = next(e for e in events if e.type == "iteration_done").png_urls[0]
    assert client.get(reviewed).content == PNG
    # every event is in the run's log for export
    assert store.run_log_path(run_id).read_text(encoding="utf-8").count('"type":"candidate_passed"') == 1

    # export it, then replay it from the exported files alone
    exported = _export_module().export(run_id, tmp_path / "fx")
    assert exported["finished"] and exported["winners"] == 1 and not exported["missing"]
    assert sorted(exported["copied"]) == sorted([f"{win}.png", f"{win}.stl", f"{run_id}-d00i0.png"])

    monkeypatch.setenv("REPLAY", "true")
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "empty"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "fx" / "demo_assets")
    monkeypatch.setattr(replay, "fixture_path", lambda: tmp_path / "fx" / "demo_run.jsonl")
    rid = client.post("/runs", json=RUN).json()["run_id"]
    replayed = read_until_done(client, rid)
    assert replayed[-1].winners == [f"{rid}-{win}"]
    assert client.get(f"/designs/{rid}-{win}/stl").content.startswith(b"solid")
    assert client.get(f"/designs/{rid}-{win}/png").content == PNG
    url = next(e for e in replayed if e.type == "iteration_done").png_urls[0]
    assert url == f"/designs/{rid}-{run_id}-d00i0/png" and client.get(url).content == PNG
    design = client.get(f"/runs/{rid}").json()["designs"][0]
    assert design["has_stl"] and design["has_png"]


def test_live_run_that_crashes_still_ends(client, monkeypatch):
    monkeypatch.setenv("REPLAY", "false")

    async def broken(request, twin, **kw):
        raise RuntimeError("llama-server didn't answer")

    monkeypatch.setattr(live, "_load_run_design", lambda: broken)
    run_id = client.post("/runs", json=RUN).json()["run_id"]
    events = read_until_done(client, run_id)
    assert events[-1].winners == []
    deadline = time.monotonic() + 5
    while live.current() is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert live.current() is None
    assert "llama-server didn't answer" in client.get(f"/runs/{run_id}").json()["run"]["error"]


def _wait_idle(seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while live.current() is not None and time.monotonic() < deadline:
        time.sleep(0.05)


def test_cancel_ends_the_run_and_the_next_one_starts(client, monkeypatch):
    import asyncio
    import threading

    monkeypatch.setenv("REPLAY", "false")
    started = threading.Event()

    async def endless(request, twin, **kw):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(live, "_load_run_design", lambda: endless)
    run_id = client.post("/runs", json=RUN).json()["run_id"]
    assert started.wait(5) and client.get("/status").json()["live_run"] == run_id
    # only the run in progress can be stopped
    assert client.post("/runs/run_nope/cancel").status_code == 409
    assert client.post(f"/runs/{run_id}/cancel").json() == {"run_id": run_id, "stopped": True}
    events = read_until_done(client, run_id)
    assert events[-1].type == "run_done" and events[-1].winners == []
    _wait_idle()
    assert client.get("/status").json()["live_run"] is None
    assert client.get(f"/runs/{run_id}").json()["run"]["error"] == "stopped by user"
    assert client.post(f"/runs/{run_id}/cancel").status_code == 409
    # the slot is free again: a second run starts
    started.clear()
    second = client.post("/runs", json=RUN)
    assert second.status_code == 200 and started.wait(5)
    assert client.post(f"/runs/{second.json()['run_id']}/cancel").status_code == 200
    _wait_idle()
    assert live.current() is None


def test_warmup_sends_the_designer_prefix(client, monkeypatch):
    import llm.client
    from agents import load_prompt

    sent = []

    async def fake_chat_text(messages, temperature=0.7, max_tokens=2048, seed=None):
        sent.append((messages, max_tokens))
        return "", {"tokens_in": 4321, "tokens_out": 1, "seconds": 0.1, "tok_per_s": 0.0, "finish_reason": "length"}

    monkeypatch.setattr(llm.client, "chat_text", fake_chat_text)
    r = client.post("/warmup")
    assert r.status_code == 200 and r.json()["prompt_tokens"] == 4321 and r.json()["seconds"] >= 0
    [(messages, max_tokens)] = sent
    # one token back: llama-server only reads, and caches, the prompt
    assert max_tokens == 1
    assert messages[0] == {"role": "system", "content": load_prompt("designer")}
    assert messages[1]["content"].startswith("Constraint sheet:") and "Strategy hint" not in messages[1]["content"]


def test_warmup_reports_qwen_being_down(client, monkeypatch):
    import llm.client

    async def down(*args, **kwargs):
        raise llm.client.LLMServerError("llama-server at http://127.0.0.1:8001 didn't answer", {})

    monkeypatch.setattr(llm.client, "chat_text", down)
    r = client.post("/warmup")
    assert r.status_code == 503 and r.json()["detail"].startswith("Couldn't warm up Qwen")


def test_demo_settings_come_from_env_unless_the_request_sets_them(client, fake_loop, monkeypatch):
    monkeypatch.setenv("DEMO_N", "3")
    monkeypatch.setenv("DEMO_ITERS", "2")
    monkeypatch.setenv("DEMO_BUDGET_S", "45")
    assert client.get("/status").json() == {
        "live_run": None, "review": None, "replay": False, "demo": {"n": 3, "max_iters": 2, "budget_s": 45.0},
        # the machine the API really runs on (aarch64 on the GX10)
        "host": socket.gethostname(), "machine": platform.machine(),
        # the test client has no address on the local network
        "call_allowed": False,
    }

    run_id = client.post("/runs", json={"request": "a stand", "device_id": "zenscreen"}).json()["run_id"]
    # a run in progress shows, so preflight can say NO-GO
    assert client.get("/status").json()["live_run"] == run_id
    assert client.get(f"/runs/{run_id}").json()["run"]["n_designers"] == 3
    fake_loop.gate.set()
    read_until_done(client, run_id)
    call = fake_loop.calls[0]
    assert (call["n"], call["max_iters"], call["time_budget_s"]) == (3, 2, 45.0)

    deadline = time.monotonic() + 5
    while live.current() is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    body = {"request": "a stand", "device_id": "zenscreen", "n_designers": 6, "max_iters": 4, "time_budget_s": 90}
    run_id = client.post("/runs", json=body).json()["run_id"]
    read_until_done(client, run_id)
    call = fake_loop.calls[1]
    assert (call["n"], call["max_iters"], call["time_budget_s"]) == (6, 4, 90)


# review mode, with a stand-in for search.review.review_design
STL = b"solid t\nendsolid t\n"
EXAMPLE =ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"
TASK_SHEET = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))["sheet"]


@dataclass
class FakeFix:
    outcome: str
    lines: list[str]


@dataclass
class FakeReview:
    baseline: dict
    fixes: list[FakeFix]
    best_template: object
    seconds: float
    qwen_calls: int


class FakeReviewer:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.gate: threading.Event | None = None
        self.error: Exception | None = None

    async def review_design(self, template, twin, sheet, *, k=64, pool=None, chat=None, artifact_dir=None, **kw):
        self.calls.append({"template": template, "twin": twin.id, "sheet": sheet, "k": k, "pool": pool, **kw})
        if self.gate is not None:
            await asyncio.to_thread(self.gate.wait, 10)
        if self.error is not None:
            raise self.error
        fixes = [FakeFix("proven_fix", ["retained 0 -> 1", "back contact 0 mm2 -> 2400 mm2"]), FakeFix("no_gain", [])]
        # a check without a number for its miss is infinite; it has to come back as null
        return FakeReview({"passed": False, "violation": math.inf}, fixes, template, 1.5, 2)


@pytest.fixture
def reviewer(client, monkeypatch):
    from api import review

    fake = FakeReviewer()
    monkeypatch.setattr(review, "_load_review_design", lambda: fake.review_design)
    monkeypatch.setattr(review, "shared_pool", lambda: None)

    def files(review_id, template, twin, sheet, pool):
        review.file_path(review_id, ".stl").write_bytes(STL)
        review.file_path(review_id, ".png").write_bytes(PNG)
        return {"stl_url": f"/reviews/{review_id}/stl", "png_url": f"/reviews/{review_id}/png"}

    monkeypatch.setattr(review, "make_files", files)
    yield fake
    if fake.gate is not None:
        fake.gate.set()


def _review_body(**kw) -> dict:
    return {"template": json.loads(EXAMPLE.read_text(encoding="utf-8")), "twin_id": "zenscreen", **kw}


def test_review_returns_and_saves_the_result(client, reviewer, tmp_path):
    r = client.post("/review", json=_review_body(task="01_zenscreen_stand"))
    assert r.status_code == 200, r.text
    out = r.json()
    review_id = out["review_id"]
    assert out["fixes"][0] == {"outcome": "proven_fix", "lines": ["retained 0 -> 1", "back contact 0 mm2 -> 2400 mm2"]}
    assert out["baseline"]["violation"] is None and out["qwen_calls"] == 2 and out["seconds"] == 1.5
    assert out["best_template"]["strategy"] == "tilted slot cradle on a flat base"
    call = reviewer.calls[0]
    assert call["twin"] == "zenscreen" and call["sheet"].model_dump(mode="json") == ConstraintSheet.model_validate(TASK_SHEET).model_dump(mode="json")
    assert call["k"] == 64

    saved = tmp_path / "artifacts" / "reviews" / f"{review_id}.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == out
    assert client.get(out["stl_url"]).content.startswith(b"solid")
    assert client.get(out["png_url"]).content == PNG
    assert client.get(f"/reviews/{review_id}/json").json() == out
    assert client.get("/reviews/review_00000000/stl").status_code == 404
    assert client.get("/reviews/nope/png").status_code == 404


def test_review_inputs(client, reviewer):
    assert client.post("/review", json={**_review_body(task="01_zenscreen_stand"), "twin_id": "toaster"}).status_code == 404
    assert client.post("/review", json=_review_body(task="99_nope")).status_code == 404
    assert client.post("/review", json=_review_body(task="../secrets")).status_code == 404
    assert client.post("/review", json=_review_body()).status_code == 422
    # a sheet given inline is used as is
    sheet = {**TASK_SHEET, "notes": "inline"}
    assert client.post("/review", json=_review_body(sheet=sheet)).status_code == 200
    assert reviewer.calls[-1]["sheet"].notes == "inline"


def test_review_and_live_run_take_turns(client, fake_loop, reviewer):
    # a live run holds the GX10: no review
    run_id = client.post("/runs", json={"request": "a stand", "device_id": "zenscreen"}).json()["run_id"]
    busy = client.post("/review", json=_review_body(task="01_zenscreen_stand"))
    assert busy.status_code == 409 and run_id in busy.json()["detail"]
    fake_loop.gate.set()
    read_until_done(client, run_id)
    deadline = time.monotonic() + 5
    while live.current() is not None and time.monotonic() < deadline:
        time.sleep(0.05)

    # a review holds it: no live run
    reviewer.gate = threading.Event()
    result = {}
    worker = threading.Thread(target=lambda: result.update(r=client.post("/review", json=_review_body(task="01_zenscreen_stand"))))
    worker.start()
    deadline = time.monotonic() + 5
    while client.get("/status").json()["review"] is None and time.monotonic() < deadline:
        time.sleep(0.05)
    review_id = client.get("/status").json()["review"]
    assert review_id
    busy = client.post("/runs", json={"request": "a stand", "device_id": "zenscreen"})
    assert busy.status_code == 409 and review_id in busy.json()["detail"] and "A review" in busy.json()["detail"]
    reviewer.gate.set()
    worker.join(10)
    assert result["r"].status_code == 200 and result["r"].json()["review_id"] == review_id
    assert client.get("/status").json()["review"] is None


def test_review_reports_qwen_being_down(client, reviewer):
    import llm.client

    reviewer.error = llm.client.LLMServerError("llama-server at http://127.0.0.1:8001 didn't answer", {})
    r = client.post("/review", json=_review_body(task="01_zenscreen_stand"))
    assert r.status_code == 503 and r.json()["detail"].startswith("The review couldn't reach Qwen")
    # the GX10 is free again
    assert client.get("/status").json()["review"] is None



# the real search.review.review_design through POST /review, with a fake Qwen (as in tests/test_review.py):
# the device stands on a T only while |shift| < 8.47 mm, so moving shift to -5..5 is a fix the checker can prove
TEE = {
    "strategy": "tee",
    "params": [{"name": "shift", "min": 30, "max": 100, "default": 80, "unit": "mm"}],
    "device_pose": {"at": ["$shift", 0, 35], "rotate_deg": [0, 0, 0]},
    "ops": [
        {"op": "box", "id": "column", "size": [20, 20, 31], "at": [0, 0, 15.5], "centered": True},
        {"op": "box", "id": "plate", "size": [60, 150, 5], "at": [0, 0, 32.5], "centered": True},
        {"op": "union", "id": "tee", "a": "column", "b": "plate"},
    ],
    "output": "tee",
}
TEE_SHEET = {
    "part_type": "stand", "device_id": "gx10", "orientation": {"tilt_deg": None, "face_up": "+Z"}, "open_ports": [],
    "must_be_stable": True, "objective": "min_material", "notes": "", "max_overhang_frac": 1.0,
}
GOOD_FIX = {
    "summary": "move the device over the column",
    "recommendations": [{
        "kind": "fix", "issue": "the device hangs off the T", "evidence": "check:stable",
        "change": {"action": "set_range", "name": "shift", "min": -5, "max": 5}, "expected": "it stands", "confidence": 0.8,
    }],
}


class FakeChat:
    def __init__(self, reply: dict) -> None:
        self.reply = reply
        self.calls = 0

    async def __call__(self, messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
        self.calls += 1
        info = {"tokens_in": 100, "tokens_out": 50, "seconds": 0.1, "retries": 0, "fixed": [], "valid_raw": True}
        return model_cls.model_validate(self.reply), info


def test_review_with_the_real_review_design(client, monkeypatch, tmp_path):
    from api import main, review
    from twins.models import load_twin

    # stability needs the device's mass, which the gx10 twin file doesn't have yet
    heavy = load_twin("gx10").model_copy(update={"mass_g": 1200.0})
    monkeypatch.setattr(main, "load_twin", lambda twin_id: heavy if twin_id == "gx10" else load_twin(twin_id))
    monkeypatch.setenv("N_WORKERS", "2")
    monkeypatch.setattr(review, "K", 8)
    chat = FakeChat(GOOD_FIX)
    monkeypatch.setattr(review, "CHAT", chat)
    try:
        r = client.post("/review", json={"template": TEE, "twin_id": "gx10", "sheet": TEE_SHEET})
    finally:
        review.shutdown_pool()
    assert r.status_code == 200, r.text
    out = r.json()
    assert chat.calls == 1 and out["error"] is None
    assert out["baseline"]["first_failure"] == "stable"
    # Qwen's fix, and next to it the sweep's own set_range (ReviewedFix.source says which)
    assert [f["verdict"] for f in out["fixes"] if f["source"] == "qwen"] == ["proven_fix"]
    assert -5 <= out["best_template"]["params"][0]["default"] <= 5
    # the best patched design's mesh and render, made on the shared pool
    assert len(client.get(out["stl_url"]).content) > 84
    # a real PNG: the same 8-byte signature as the fake one above
    assert client.get(out["png_url"]).content.startswith(PNG[:8])
    assert (tmp_path / "artifacts" / "reviews" / f"{out['review_id']}.json").is_file()


# the Results tab: only what's in RESULTS_DIR
def _results(tmp_path, monkeypatch):
    folder = tmp_path / "results"
    (folder / "figures").mkdir(parents=True)
    monkeypatch.setenv("RESULTS_DIR", str(folder))
    return folder


def test_results_commit_from_either_generator(client, tmp_path, monkeypatch):
    folder = _results(tmp_path, monkeypatch)
    (folder / "RESULTS.md").write_text(
        "# Caliper results\n\nGenerated by eval/build_final.py at commit 6dc99e2. Intervals are 95% bootstrap intervals.\n",
        encoding="utf-8",
    )
    assert client.get("/results").json()["commit"] == "6dc99e2"
    (folder / "RESULTS.md").write_text("Generated 2026-10-10 by eval/summarize.py at commit unknown, from runs.jsonl.\n", encoding="utf-8")
    assert client.get("/results").json()["commit"] is None


def test_results_reads_the_folder_as_it_is(client, tmp_path, monkeypatch):
    folder = _results(tmp_path, monkeypatch)
    (folder / "RESULTS.md").write_text("# Caliper results\n\nGenerated 2026-10-10T20:25:14 by eval/summarize.py at commit abc1234, from runs.jsonl.\n", encoding="utf-8")
    (folder / "fig_e1_grammar.png").write_bytes(PNG)
    (folder / "figures" / "fig_extra.png").write_bytes(PNG)
    (folder / "summary.csv").write_text("experiment,condition,metric,value\nE1,grammar,pass_rate,0.5\nE1,freeform,pass_rate,0.25\n", encoding="utf-8")
    (folder / "failures.csv").write_text("experiment,tag,count\nE1,bed_fit,3\n", encoding="utf-8")
    (folder / "runs.jsonl").write_text("{}\n", encoding="utf-8")
    (folder / ".gitkeep").write_text("", encoding="utf-8")

    out = client.get("/results").json()
    assert out["empty"] is False and out["commit"] == "abc1234"
    assert out["results_md"]["text"].startswith("# Caliper results") and out["results_md"]["modified"]
    assert [f["name"] for f in out["figures"]] == ["fig_e1_grammar.png", "fig_extra.png"]
    assert out["summary"] == [
        {"experiment": "E1", "condition": "grammar", "metric": "pass_rate", "value": "0.5"},
        {"experiment": "E1", "condition": "freeform", "metric": "pass_rate", "value": "0.25"},
    ]
    assert out["tables"]["failures"]["rows"] == [{"experiment": "E1", "tag": "bed_fit", "count": "3"}]
    # every file with its time; hidden ones left out
    assert {f["name"] for f in out["files"]} == {
        "RESULTS.md", "fig_e1_grammar.png", "figures/fig_extra.png", "summary.csv", "failures.csv", "runs.jsonl"
    }
    assert all(f["modified"] for f in out["files"])
    for figure in out["figures"]:
        r = client.get(figure["url"])
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == PNG
    assert client.get(out["results_md"]["url"]).text.startswith("# Caliper results")
    assert "pass_rate" in client.get(out["tables"]["summary"]["url"]).text


def test_results_when_there_is_nothing_yet(client, tmp_path, monkeypatch):
    folder = _results(tmp_path, monkeypatch)
    (folder / ".gitkeep").write_text("", encoding="utf-8")
    assert client.get("/results").json() == {"empty": True}
    monkeypatch.setenv("RESULTS_DIR", str(tmp_path / "not_there"))
    assert client.get("/results").json() == {"empty": True}


def test_results_files_stay_inside_the_folder(client, tmp_path, monkeypatch):
    from api import results

    folder = _results(tmp_path, monkeypatch)
    (folder / "RESULTS.md").write_text("# ok\n", encoding="utf-8")
    (folder / "runs.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / "secret.md").write_text("# not yours\n", encoding="utf-8")
    assert client.get("/results/files/RESULTS.md").status_code == 200
    # ../ (encoded, so the client can't tidy it away) and a type the tab doesn't serve
    assert client.get("/results/files/%2E%2E/secret.md").status_code == 404
    assert client.get("/results/files/runs.jsonl").status_code == 404
    assert results.file_path("../secret.md") is None and results.file_path("figures/../../secret.md") is None



def test_review_rounds_reach_review_design(client, reviewer):
    assert client.post("/review", json=_review_body(task="01_zenscreen_stand", rounds=2)).status_code == 200
    assert reviewer.calls[-1]["rounds"] == 2
    # left out: review_design's own default
    assert client.post("/review", json=_review_body(task="01_zenscreen_stand")).status_code == 200
    assert "rounds" not in reviewer.calls[-1]
    assert client.post("/review", json=_review_body(task="01_zenscreen_stand", rounds=9)).status_code == 422


def test_tasks_and_review_examples(client):
    tasks = {t["name"]: t for t in client.get("/tasks").json()}
    assert tasks["01_zenscreen_stand"]["device_id"] == "zenscreen" and tasks["01_zenscreen_stand"]["part_type"] == "stand"
    assert all(t["request"] for t in tasks.values())
    twins = {t["id"] for t in client.get("/twins").json()}
    examples = client.get("/review/examples").json()
    assert {e["name"] for e in examples} == {"failed_retained", "failed_valid_solid", "failed_collision"}
    for e in examples:
        # each is a real design the grammar accepts, for a twin and task that exist
        assert DesignTemplate.model_validate(e["template"]).strategy
        assert e["twin_id"] in twins and e["task"] in tasks and tasks[e["task"]]["device_id"] == e["twin_id"]
