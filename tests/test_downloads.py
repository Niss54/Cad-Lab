"""Recent runs, the per-design downloads (report, template, dimensions) and a finished run sent from its log."""

import csv
import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import replay, store
from api.events import RunDoneEvent, parse_event
from api.main import app
from api.recorder import Recorder
from grammar.schema import DesignTemplate

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "sample_events.jsonl"
RUN = {"request": "a stand for my ZenScreen", "device_id": "zenscreen", "n_designers": 16, "time_budget_s": 90, "mode": "grammar"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "demo_assets")
    monkeypatch.setenv("REPLAY", "true")
    monkeypatch.setattr(replay, "fixture_path", lambda: SAMPLE)
    monkeypatch.setenv("REPLAY_SPEED", "40")
    with TestClient(app) as c:
        yield c


def play(client) -> str:
    run_id = client.post("/runs", json=RUN).json()["run_id"]
    deadline = time.monotonic() + 30
    with client.websocket_connect(f"/ws/runs/{run_id}") as sock:
        while not isinstance(parse_event(sock.receive_text()), RunDoneEvent):
            assert time.monotonic() < deadline, "no run_done within 30 s"
    return run_id


def sample_events(kind: str) -> list[dict]:
    return [e for e in map(json.loads, SAMPLE.read_text(encoding="utf-8").splitlines()) if e["type"] == kind]


def test_recent_runs_lists_the_finished_replay(client):
    run_id = play(client)
    rows = client.get("/runs", params={"limit": 10}).json()
    assert rows[0]["id"] == run_id
    assert rows[0]["request"] == RUN["request"]
    assert rows[0]["winners"] == len(sample_events("candidate_passed"))
    assert rows[0]["status"] == "finished"
    assert rows[0]["device_id"] == "zenscreen"


def test_passed_design_downloads(client):
    run_id = play(client)
    design_id = next(d["id"] for d in client.get(f"/runs/{run_id}").json()["designs"] if d["status"] == "passed")

    r = client.get(f"/designs/{design_id}/report.json")
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    body = r.json()
    assert body["design_id"] == design_id and body["run_id"] == run_id
    assert body["report"]["passed"] is True
    assert body["device"]["id"] == "zenscreen" and body["device"]["name"] and body["device"]["accuracy"]
    assert body["params"] == body["report"]["params"]

    t = client.get(f"/designs/{design_id}/template.json")
    assert t.status_code == 200
    template = DesignTemplate.model_validate(t.json())
    # the checked values are the defaults, so the file rebuilds the design that was checked
    assert {p.name: p.default for p in template.params} == pytest.approx(body["params"])

    c = client.get(f"/designs/{design_id}/dims.csv")
    assert c.status_code == 200 and c.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(c.text)))
    names = {row["name"]: row for row in rows}
    for name, value in body["params"].items():
        assert float(names[name]["value"]) == pytest.approx(value)
    assert [names[f"bbox_{a}"]["unit"] for a in "xyz"] == ["mm", "mm", "mm"]


def test_unknown_design_is_a_clear_404(client):
    for route in ("report.json", "template.json", "dims.csv"):
        r = client.get(f"/designs/run_00000000-d09i9/{route}")
        assert r.status_code == 404
        assert "unknown design" in r.json()["detail"]


def test_a_design_that_did_not_pass_can_still_be_downloaded(client):
    # what the recorder saves from iteration_done: a designer's best design that hasn't passed
    store.save_run("run_feedface", "a stand", "zenscreen", "grammar", 1, "2026-10-11T00:00:00+00:00", "live")
    started = {"type": "designer_started", "run_id": "run_feedface", "t": 1.0, "designer_id": 0, "hint": "cradle"}
    template = {**sample_events("template_ready")[0], "run_id": "run_feedface", "designer_id": 0}
    # live iteration reports leave design_id and sample_id empty; the design is named like the loop names it
    report = dict(sample_events("candidate_passed")[0]["report"], passed=False, design_id="", sample_id="", reasons=["supported: no"])
    done = {"type": "iteration_done", "run_id": "run_feedface", "t": 9.0, "designer_id": 0, "iteration": 1, "report": report, "png_urls": [], "kept": False}
    rec = Recorder("run_feedface")
    for e in (started, template, done):
        rec.see(parse_event(json.dumps(e)))

    body = client.get("/designs/run_feedface-d00i1/report.json").json()
    assert body["status"] == "checked" and body["report"]["passed"] is False
    assert body["designer_hint"] == "cradle"
    assert DesignTemplate.model_validate(client.get("/designs/run_feedface-d00i1/template.json").json())
    assert "bbox_x" in client.get("/designs/run_feedface-d00i1/dims.csv").text
    assert client.get("/runs").json()[0]["winners"] == 0


def test_a_finished_run_is_sent_from_its_log(client, tmp_path):
    # after an API restart the run isn't in memory any more; its event log still has every event
    log = tmp_path / "artifacts" / "runs" / "run_0123abcd.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {"type": "designer_started", "run_id": "run_0123abcd", "t": 2.0, "designer_id": 0, "hint": "cradle"},
        {"type": "telemetry", "run_id": "run_0123abcd", "t": 1.0, "gpu_util": 50.0, "tok_per_s": 60.0, "cpu_cores": [1.0], "checks_per_s": 0.0, "mem_used_gb": 40.0},
        {"type": "run_done", "run_id": "run_0123abcd", "t": 3.0, "winners": []},
    ]
    log.write_text("".join(json.dumps(e) + "\n" for e in lines), encoding="utf-8")
    with client.websocket_connect("/ws/runs/run_0123abcd") as sock:
        got = [json.loads(sock.receive_text())["type"] for _ in lines]
    assert got == ["telemetry", "designer_started", "run_done"]


def test_an_unknown_run_socket_is_refused(client):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/runs/run_99999999") as sock:
            sock.receive_text()
