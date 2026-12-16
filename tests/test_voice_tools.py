import json
from types import SimpleNamespace

import pytest

from api import access, narrate, voice_tools
from tests.test_api import RUN, client, fake_loop, read_until_done  # noqa: F401  (fixtures)

TOKEN = "tool-token-for-tests"
H = {voice_tools.TOKEN_HEADER: TOKEN}


@pytest.fixture
def tools(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VOICE_TOOL_TOKEN", TOKEN)
    # the real start limit, which tests/conftest.py turns off for everything else
    monkeypatch.setattr(access, "limiter", access.Limiter())
    return client


def test_no_token_in_env_means_no_tools(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VOICE_TOOL_TOKEN", "")
    assert client.get("/voice/tools/devices", headers=H).status_code == 404


def test_every_tool_needs_the_token(tools):
    for headers in ({}, {voice_tools.TOKEN_HEADER: "wrong"}):
        assert tools.get("/voice/tools/devices", headers=headers).status_code == 401
        assert tools.get("/voice/tools/run_status?run_id=run_00000000", headers=headers).status_code == 401
        assert tools.post("/voice/tools/start_design", json={"request": "a stand"}, headers=headers).status_code == 401


def test_devices_are_the_library_names(tools):
    body = tools.get("/voice/tools/devices", headers=H).json()
    names = {d["id"]: d["name"] for d in body["devices"]}
    assert names["zenscreen"] == "ZenScreen MB169CK" and names["gx10"] == "Ascent GX10"
    assert all(len(d["size_mm"]) == 3 for d in body["devices"])
    assert voice_tools.match_device("the zen screen") == "zenscreen"
    assert voice_tools.match_device("GX10") == "gx10"
    assert voice_tools.match_device("my iPad") is None
    # too short to mean anything: never a library device by accident
    assert voice_tools.match_device("a") is None and voice_tools.match_device("tv") is None


def test_start_design_runs_like_post_runs_and_status_follows_the_events(tools, fake_loop):  # noqa: F811
    r = tools.post("/voice/tools/start_design", json={"request": "A desk stand at 70 degrees", "device": "ZenScreen"}, headers=H)
    body = r.json()
    assert r.status_code == 200 and body["run_id"].startswith("run_") and body["designers"] == 4
    run_id = body["run_id"]
    assert tools.get("/status").json()["live_run"] == run_id

    # a second start inside 30 s waits; nothing new starts
    again = tools.post("/voice/tools/start_design", json={"request": "another stand", "device": "ZenScreen"}, headers=H).json()
    assert again["error"].startswith("A design started moments ago")

    fake_loop.gate.set()
    events = [json.loads(e.model_dump_json()) for e in read_until_done(tools, run_id)]
    # the run thread has run by now: one run, on the ZenScreen, with 4 designers
    (call,) = fake_loop.calls
    assert (call["twin"], call["n"]) == ("zenscreen", 4)
    status = tools.get(f"/voice/tools/run_status?run_id={run_id}", headers=H).json()
    passed = [e for e in events if e["type"] == "candidate_passed"]
    done = next(e for e in events if e["type"] == "run_done")
    assert status["state"] == "finished"
    assert status["designers"] == sum(e["type"] == "designer_started" for e in events)
    assert status["passed"] == len(done["winners"]) and status["dead"] == 0
    assert status["first_pass_s"] == round(min(e["t"] for e in passed), 1)
    assert status["elapsed_s"] == round(done["t"], 1)
    assert status["best"]["design_id"] == done["winners"][0]
    assert status["best"]["grams"] == round(passed[0]["report"]["grams_est"])
    # the narrator's own last sentence: the done sentence, never a model's words
    assert status["last_event_sentence"] == narrate.narrate(events, voice_tools.device_name)[-1]
    assert status["last_event_sentence"].startswith("Done in ")


def test_a_missing_number_comes_back_as_a_question(tools, monkeypatch):
    from agents import spec_agent

    # live, so the request is read first (replay mode would just play the recording)
    monkeypatch.setenv("REPLAY", "false")

    async def plan(request, selected=None):
        return SimpleNamespace(question="How wide and how tall is the iPad, in millimeters?", missing_info=["iPad width", "iPad height"])

    monkeypatch.setattr(spec_agent, "plan_request", plan)
    body = tools.post("/voice/tools/start_design", json={"request": "a stand for my iPad", "device": "iPad"}, headers=H).json()
    assert body == {"question": "How wide and how tall is the iPad, in millimeters?", "missing_info": ["iPad width", "iPad height"]}
    assert tools.get("/status").json()["live_run"] is None
    # a question uses up nothing: the caller's answer can start at once
    assert access.limiter.take("voice_tool_start", voice_tools.START_RULES) is None


def test_an_unknown_run(tools):
    body = tools.get("/voice/tools/run_status?run_id=run_00000000", headers=H).json()
    assert body["state"] == "unknown"
    assert tools.get("/voice/tools/run_status?run_id=../etc", headers=H).json()["state"] == "unknown"


def test_the_narrator_says_what_the_ui_says():
    # the same events give the same sentences as ui/src/voice/narrate.ts (its own test data)
    events = [
        {"type": "spec_ready", "t": 0.5, "sheet": {"part_type": "stand", "device_id": "zenscreen"}},
        {"type": "designer_started", "t": 1.0, "designer_id": 0},
        {"type": "designer_started", "t": 1.1, "designer_id": 1},
        {"type": "template_ready", "t": 30.0, "designer_id": 0},
        {"type": "iteration_done", "t": 45.0, "designer_id": 1, "iteration": 1, "tries": [
            {"source": "seat", "action": "set_pose", "summary": "move it up 12.34 mm onto the base", "outcome": "kept",
             "before": "collision: 16,202 mm3", "after": "passes"}]},
        {"type": "candidate_passed", "t": 50.9, "designer_id": 1, "design_id": "d1", "report": {"grams_est": 61.4}},
        {"type": "candidate_passed", "t": 130.0, "designer_id": 0, "design_id": "d0", "report": {"grams_est": 42.6}},
        {"type": "run_done", "t": 204.4, "winners": ["d1", "d0"]},
    ]
    assert narrate.narrate(events, lambda _id: "ZenScreen MB169CK") == [
        "Two designers are working on a stand for the ZenScreen MB169CK.",
        "Designer 1: moved the device up 12.3 millimeters. It now passes every check.",
        "Designer 1 found a stand that passes every check after 51 seconds. It uses 61 grams of plastic.",
        "Designer 0 passed too, after 2 minutes. It uses 43 grams of plastic.",
        "Done in 3 minutes. 2 of 2 designers passed. The lightest stand uses 43 grams.",
    ]


def test_a_part_with_no_device_is_named_by_what_was_asked_for():
    events = [
        {"type": "spec_ready", "t": 0.5, "sheet": {"part_type": "object", "device_id": "none", "part": "toy robot figure"}},
        {"type": "designer_started", "t": 1.0, "designer_id": 0},
        {"type": "designer_started", "t": 1.1, "designer_id": 1},
        {"type": "template_ready", "t": 30.0, "designer_id": 0},
    ]
    assert narrate.narrate(events, lambda _id: "should not be said") == ["Two designers are working on a toy robot figure."]


def test_the_talk_agent_uses_qwen_and_only_caliper_tools():
    import importlib.util

    from tests.test_api import ROOT

    spec = importlib.util.spec_from_file_location("talk_agent", ROOT / "scripts" / "talk_agent.py")
    talk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(talk)
    configs = talk.tool_configs("https://caliper.example", "secret_9")
    assert [c["name"] for c in configs] == ["devices", "start_design", "run_status"]
    for c in configs:
        assert c["type"] == "webhook" and c["api_schema"]["url"].startswith("https://caliper.example/voice/tools/")
        # the token travels as a workspace secret, never as plain text in the tool
        assert c["api_schema"]["request_headers"] == {voice_tools.TOKEN_HEADER: {"secret_id": "secret_9"}}
    llm = {"url": "https://caliper.example/llm/v1", "model_id": "qwen", "api_key": {"secret_id": "s"}, "api_type": "chat_completions"}
    body = talk.agent_body("voice_a", llm, ["t1", "t2", "t3"])
    prompt = body["conversation_config"]["agent"]["prompt"]
    assert prompt["llm"] == "custom-llm" and prompt["custom_llm"] == llm and prompt["tool_ids"] == ["t1", "t2", "t3"]
    assert body["conversation_config"]["agent"]["first_message"] == "Hi, this is Caliper on the GX10. What would you like me to design?"
    assert "Only say numbers that come from the tools" in prompt["prompt"]


def test_a_replaced_run_says_so_instead_of_a_result(tools, monkeypatch):
    from api import live

    events = [{"type": "spec_ready", "t": 0.5, "sheet": {"part_type": "tray", "device_id": "gx10"}},
              {"type": "run_done", "t": 1.2, "winners": []}]
    monkeypatch.setattr(voice_tools.voice, "run_events", lambda run_id: events)
    monkeypatch.setitem(live.errors, "run_0000abcd", live.REPLACED)
    body = tools.get("/voice/tools/run_status?run_id=run_0000abcd", headers=H).json()
    assert body["state"] == "stopped"
    assert body["last_event_sentence"] == "This run ended before it finished: it was replaced by a newer request."
    # an internal error is never passed on word for word
    monkeypatch.setitem(live.errors, "run_0000abcd", "RuntimeError: /home/asus/caliper-api/secret path")
    body = tools.get("/voice/tools/run_status?run_id=run_0000abcd", headers=H).json()
    assert body["last_event_sentence"] == "This run ended before it finished: it hit an error on the GX10."


def test_the_designer_count_is_said_as_soon_as_they_start(tools, monkeypatch):
    # the saved history has no telemetry ticks: the count still comes out once the designers have started
    events = [{"type": "spec_ready", "t": 0.5, "sheet": {"part_type": "stand", "device_id": "zenscreen"}}] + [
        {"type": "designer_started", "t": 1.0 + i / 10, "designer_id": i} for i in range(4)]
    monkeypatch.setattr(voice_tools.voice, "run_events", lambda run_id: events)
    body = tools.get("/voice/tools/run_status?run_id=run_0000abcd", headers=H).json()
    assert body["state"] == "running" and body["designers"] == 4
    assert body["last_event_sentence"] == "Four designers are working on a stand for the ZenScreen MB169CK."
