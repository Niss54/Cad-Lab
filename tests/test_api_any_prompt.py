import asyncio
import threading
import time

import pytest
from fastapi.testclient import TestClient

from agents import spec_agent
from agents.spec_agent import GeneralSpec, Plan, resolve
from api import live, replay, store
from api.events import RunDoneEvent, SpecReadyEvent, parse_event
from api.main import app
from llm.client import LLMError
from twins.models import NO_DEVICE, load_twin
from twins.tmp import FROM_NUMBERS

LIBRARY = [load_twin("zenscreen"), load_twin("gx10")]
PICKED = {"request": "a stand for this screen", "device_id": "zenscreen", "n_designers": 2}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "demo_assets")
    monkeypatch.setenv("REPLAY", "false")
    monkeypatch.setattr(replay, "fixture_path", lambda: tmp_path / "none.jsonl")
    for name in ("DEMO_N", "DEMO_ITERS", "DEMO_BUDGET_S"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as c:
        yield c
    for run_id in list(live._bridges):
        live.cancel(run_id)
    _wait_idle()


def _wait_idle(seconds: float = 8) -> None:
    deadline = time.monotonic() + seconds
    while live.current() is not None and time.monotonic() < deadline:
        time.sleep(0.05)


def read_until_done(client, run_id: str) -> list:
    events = []
    deadline = time.monotonic() + 30
    with client.websocket_connect(f"/ws/runs/{run_id}") as sock:
        while not events or not isinstance(events[-1], RunDoneEvent):
            assert time.monotonic() < deadline, "no run_done within 30 s"
            events.append(parse_event(sock.receive_text()))
    return events


class Endless:
    """A stand-in for run_design that runs until it is cancelled, and remembers what it was called with."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.started = threading.Event()

    async def run_design(self, request, twin, **kw):
        self.calls.append({"request": request, "twin": twin, **kw})
        if kw.get("sheet") is not None:
            kw["emit"](SpecReadyEvent(run_id=kw["run_id"], t=0, sheet=kw["sheet"]))
        self.started.set()
        await asyncio.sleep(60)


@pytest.fixture
def endless(client, monkeypatch):
    fake = Endless()
    monkeypatch.setattr(live, "_load_run_design", lambda: fake.run_design)
    return fake


def spec(**over) -> GeneralSpec:
    base = {
        "part": "desk stand for a phone", "purpose": "Holds a phone upright on a desk", "clear": True,
        "device_kind": "new", "device_id": None, "device_name": "phone", "device_width": {"value": 71, "unit": "mm"},
        "device_height": {"value": 147, "unit": "mm"}, "device_thickness": {"value": 8, "unit": "mm"}, "sizes": [],
        "missing_info": [], "part_type": "stand", "tilt_deg": None, "face_up": "-Y", "open_ports": [],
        "must_be_stable": True, "objective": "min_material", "bed": None, "notes": "",
    }
    return GeneralSpec.model_validate({**base, **over})


CUP = {"device_kind": "none", "device_name": None, "device_width": None, "device_height": None,
       "device_thickness": None, "part_type": "object", "face_up": "+Z", "part": "drinking cup"}


@pytest.fixture
def reader(monkeypatch):
    """Stands in for the one Qwen call: answers with the spec set on it, resolved by the real code."""
    box = {"spec": spec(), "calls": 0, "error": None}

    async def plan_request(request, selected=None, **kw) -> Plan:
        box["calls"] += 1
        if box["error"]:
            raise box["error"]
        return resolve(box["spec"], request, selected, LIBRARY)

    monkeypatch.setattr(spec_agent, "plan_request", plan_request)
    return box


def test_a_new_request_replaces_the_live_run(client, endless):
    first = client.post("/runs", json=PICKED).json()["run_id"]
    assert endless.started.wait(5) and client.get("/status").json()["live_run"] == first
    endless.started.clear()

    second = client.post("/runs", json={**PICKED, "request": "a taller stand for this screen"})
    assert second.status_code == 200
    second = second.json()["run_id"]
    assert second != first and endless.started.wait(5)
    # the old run ended for its listeners and says why; the new one holds the GX10
    assert read_until_done(client, first)[-1].winners == []
    old = client.get(f"/runs/{first}").json()["run"]
    assert old["error"] == "replaced by a new request" and old["stopped"] == "replaced by a new request"
    assert client.get("/status").json()["live_run"] == second
    assert [c["request"] for c in endless.calls] == ["a stand for this screen", "a taller stand for this screen"]

    # Stop ends the newest one and nothing is left running
    assert client.post(f"/runs/{second}/cancel").json() == {"run_id": second, "stopped": True}
    _wait_idle()
    status = client.get("/status").json()
    assert status["live_run"] is None and status["review"] is None
    assert client.get(f"/runs/{second}").json()["run"]["error"] == "stopped by user"


def test_a_run_stuck_in_a_worker_is_abandoned_and_its_late_events_are_dropped(client, monkeypatch):
    monkeypatch.setattr(live, "REPLACE_WAIT_S", 0.3)
    gate, started, emits = threading.Event(), threading.Event(), {}

    async def stuck(request, twin, **kw):
        first_call = not emits
        emits[kw["run_id"]] = kw["emit"]
        started.set()
        if first_call:
            # a blocking wait can't be cancelled: the run's thread stays busy after the cancel
            await asyncio.to_thread(gate.wait, 20)
        await asyncio.sleep(60)

    monkeypatch.setattr(live, "_load_run_design", lambda: stuck)
    try:
        first = client.post("/runs", json=PICKED).json()["run_id"]
        assert started.wait(5)
        started.clear()
        t0 = time.monotonic()
        second = client.post("/runs", json=PICKED)
        assert second.status_code == 200 and time.monotonic() - t0 < 3
        second = second.json()["run_id"]
        assert started.wait(5) and client.get("/status").json()["live_run"] == second
        assert read_until_done(client, first)[-1].type == "run_done"
        assert client.get(f"/runs/{first}").json()["run"]["error"] == "replaced by a new request"
        # what the old run still sends goes nowhere
        emits[first](RunDoneEvent(run_id=first, t=99, winners=["late"]))
        time.sleep(0.3)
        log = store.run_log_path(first).read_text(encoding="utf-8")
        assert "late" not in log and log.count('"type":"run_done"') == 1
    finally:
        gate.set()
    # the old thread finishing doesn't free the slot the new run holds
    time.sleep(0.5)
    assert client.get("/status").json()["live_run"] == second


def test_a_run_started_by_a_script_is_not_replaced(client, endless):
    first = client.post("/runs", json={**PICKED, "source": "eval"}).json()["run_id"]
    assert endless.started.wait(5)
    assert client.get(f"/runs/{first}").json()["run"]["source"] == "eval"
    busy = client.post("/runs", json=PICKED)
    assert busy.status_code == 409 and first in busy.json()["detail"] and "can't be replaced" in busy.json()["detail"]
    assert client.get("/status").json()["live_run"] == first
    assert client.post(f"/runs/{first}/cancel").status_code == 200


def test_a_picked_device_is_read_with_the_request(client, endless, reader):
    reader["spec"] = spec(device_kind="library", device_id="zenscreen", device_name=None, device_width=None,
                          device_height=None, device_thickness=None)
    run_id = client.post("/runs", json=PICKED).json()["run_id"]
    assert endless.started.wait(5)
    call = endless.calls[0]
    # the request is read with the picked device: the run gets that sheet and the request's own words
    assert reader["calls"] == 1 and call["twin"].id == "zenscreen"
    assert call["sheet"].device_id == "zenscreen" and call["tell_request"] is True and "hints" not in call
    assert client.get(f"/runs/{run_id}").json()["run"]["device_id"] == "zenscreen"
    assert client.get(f"/runs/{run_id}/twin").json()["id"] == "zenscreen"


def test_a_picked_device_is_left_out_of_a_request_for_a_part_that_fits_none(client, endless, reader):
    reader["spec"] = spec(**CUP)
    run_id = client.post("/runs", json={"request": "a cup", "device_id": "zenscreen"}).json()["run_id"]
    assert endless.started.wait(5)
    call = endless.calls[0]
    assert call["twin"] is None and call["sheet"].device_id == NO_DEVICE and call["sheet"].part == "drinking cup"
    assert client.get(f"/runs/{run_id}").json()["run"]["device_id"] == NO_DEVICE


def test_missing_numbers_come_back_as_one_question_and_nothing_starts(client, endless, reader):
    reader["spec"] = spec(device_width=None, device_height=None, device_thickness=None)
    r = client.post("/runs", json={"request": "a stand for my phone"})
    assert r.status_code == 200
    assert r.json() == {
        "question": "What are the phone's width, height and thickness in mm?",
        "missing_info": ["the phone's width, height and thickness in mm"],
    }
    assert client.get("/status").json()["live_run"] is None and not endless.calls


def test_a_question_leaves_the_run_that_is_going_alone(client, endless, reader):
    first = client.post("/runs", json=PICKED).json()["run_id"]
    assert endless.started.wait(5)
    reader["spec"] = spec(device_thickness=None)
    r = client.post("/runs", json={"request": "a stand for my phone, 71 x 147 mm"})
    assert r.json()["question"] == "What is the phone's thickness in mm?"
    assert client.get("/status").json()["live_run"] == first


def test_sizes_in_the_request_make_a_twin_for_that_run_only(client, endless, reader):
    # the answer is appended to the request and sent again
    request = "a stand for my phone\n71 x 147 x 8 mm"
    run_id = client.post("/runs", json={"request": request, "device_id": None}).json()["run_id"]
    assert endless.started.wait(5)
    call = endless.calls[0]
    twin = call["twin"]
    assert twin.id.startswith("tmp_") and twin.bbox_mm() == (71, 8, 147)
    assert call["sheet"].device_id == twin.id and "hints" not in call
    # every size the request gives is on the sheet: here the device's three
    assert [x.mm for x in call["sheet"].sizes] == [71, 147, 8]
    # the designers get the person's own words too, so every number reaches them as written
    assert call["tell_request"] is True and call["request"] == request
    assert client.get(f"/runs/{run_id}").json()["run"]["device_id"] == twin.id
    shown = client.get(f"/runs/{run_id}/twin").json()
    assert shown["name"] == f"phone {FROM_NUMBERS}" and shown["accuracy"] == "estimated"
    assert shown["bbox_mm"] == [71, 8, 147] and shown["ports"] == []
    # it is not offered as a library device
    assert all(not t["id"].startswith("tmp_") for t in client.get("/twins").json())
    events = []
    client.post(f"/runs/{run_id}/cancel")
    events = read_until_done(client, run_id)
    assert events[0].type == "spec_ready" and events[0].sheet.device_id == twin.id


def test_a_part_with_no_device_runs_with_no_twin(client, endless, reader):
    reader["spec"] = spec(**CUP)
    run_id = client.post("/runs", json={"request": "a cup"}).json()["run_id"]
    assert endless.started.wait(5)
    call = endless.calls[0]
    assert call["twin"] is None and call["sheet"].device_id == NO_DEVICE and call["sheet"].part_type == "object"
    assert "hints" not in call and call["tell_request"] is True
    assert client.get(f"/runs/{run_id}").json()["run"]["device_id"] == NO_DEVICE
    assert client.get(f"/runs/{run_id}/twin").status_code == 404
    assert client.get("/runs/run_nope/twin").status_code == 404


def test_a_library_device_named_in_the_request_runs_like_a_picked_one(client, endless, reader):
    reader["spec"] = spec(device_kind="library", device_id="gx10", device_name=None, device_width=None,
                          device_height=None, device_thickness=None)
    run_id = client.post("/runs", json={"request": "a tray for my ASUS Ascent GX10"}).json()["run_id"]
    assert endless.started.wait(5)
    call = endless.calls[0]
    assert call["twin"].id == "gx10" and call["sheet"].device_id == "gx10" and call["tell_request"] is True
    assert "hints" not in call
    assert client.get(f"/runs/{run_id}").json()["run"]["device_id"] == "gx10"


def test_qwen_down_while_reading_the_request(client, endless, reader):
    reader["error"] = LLMError("no answer", {})
    r = client.post("/runs", json={"request": "a cup"})
    assert r.status_code == 503 and r.json()["detail"].startswith("Couldn't read the request")
    assert client.get("/status").json()["live_run"] is None


def test_a_question_does_not_use_up_the_visitors_run_allowance(client, endless, reader, monkeypatch):
    # a visitor from outside the GX10's network: one run start every 30 s (api/access.py), counted for real here
    from api import access

    monkeypatch.setattr(access, "limiter", access.Limiter())
    visitor = {"X-Forwarded-For": "203.0.113.9"}
    reader["spec"] = spec(device_width=None, device_height=None, device_thickness=None)
    asked = client.post("/runs", json={"request": "a stand for my phone"}, headers=visitor)
    assert asked.status_code == 200 and "question" in asked.json()
    # the answer comes seconds later and must start the run
    reader["spec"] = spec()
    started = client.post("/runs", json={"request": "a stand for my phone\n71 x 147 x 8 mm"}, headers=visitor)
    assert started.status_code == 200 and started.json()["run_id"].startswith("run_")
    # that start does count: the next one has to wait
    again = client.post("/runs", json={"request": "a stand for my phone\n71 x 147 x 8 mm"}, headers=visitor)
    assert again.status_code == 429 and again.json()["detail"].startswith("Runs are limited")
