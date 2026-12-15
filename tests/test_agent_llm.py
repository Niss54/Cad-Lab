import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from api import access, agent_llm
from api.main import app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "tok_test_never_real_abcd"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SSE = (b'data: {"choices":[{"delta":{"role":"assistant","content":null}}]}\n\n'
       b'data: {"choices":[{"delta":{"content":"Ninety "}}]}\n\n'
       b'data: {"choices":[{"delta":{"content":"grams."}}]}\n\n'
       b"data: [DONE]\n\n")
ASK = {
    "model": "gpt-4o", "stream": True, "temperature": 1.3, "max_tokens": 4000, "user": "caller",
    "tools": [{"type": "function", "function": {"name": "end_call"}}], "tool_choice": "auto",
    "elevenlabs_extra_body": {"anything": 1},
    "messages": [
        {"role": "system", "content": "Answer ONLY from this run summary: Lightest passing stand: 90 grams."},
        {"role": "assistant", "content": "Done in 3 minutes."},
        {"role": "tool", "content": "ignored", "tool_call_id": "x"},
        {"role": "user", "content": [{"type": "text", "text": "How many grams?"}]},
    ],
}


class Qwen:
    """Stands in for llama-server: records what reached it and answers with `reply`."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.reply = httpx.Response(200, content=SSE, headers={"content-type": "text/event-stream"})
        self.error: Exception | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture
def qwen(monkeypatch) -> Qwen:
    server = Qwen()
    real = httpx.AsyncClient
    monkeypatch.setattr(agent_llm.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(server.handle), **kw))
    return server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("LLM_URL", "http://127.0.0.1:8001")
    monkeypatch.setenv("MODEL_NAME", "qwen3.6")
    monkeypatch.setenv("CALIPER_LLM_TOKEN", TOKEN)
    with TestClient(app) as c:
        yield c


def test_the_door_does_not_exist_without_a_token(client, qwen, monkeypatch):
    monkeypatch.setenv("CALIPER_LLM_TOKEN", "")
    assert client.post("/llm/v1/chat/completions", json=ASK, headers=AUTH).status_code == 404
    assert client.post("/llm/v1/chat/completions", json=ASK, headers={"Authorization": "Bearer "}).status_code == 404
    assert qwen.requests == []


def test_a_wrong_or_missing_token_never_reaches_qwen(client, qwen):
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}, {"X-Api-Key": TOKEN}):
        res = client.post("/llm/v1/chat/completions", json=ASK, headers=headers)
        assert res.status_code == 401, headers
        assert TOKEN not in res.text
    assert qwen.requests == []


def test_only_chat_completions_is_forwarded(client, qwen):
    # everything else under /llm/ is refused, token or not
    for path in ("/llm/v1/models", "/llm/v1/completions", "/llm/v1/embeddings", "/llm/props", "/llm/slots", "/llm/"):
        assert client.post(path, json=ASK, headers=AUTH).status_code == 404, path
        assert client.get(path, headers=AUTH).status_code == 404, path
    assert client.get("/llm/v1/chat/completions", headers=AUTH).status_code == 405
    assert qwen.requests == []


def test_the_agents_question_goes_to_qwen_with_our_limits(client, qwen, tmp_path):
    res = client.post("/llm/v1/chat/completions", json=ASK, headers=AUTH)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    # the stream is passed on byte for byte
    assert res.content == SSE

    (sent,) = qwen.requests
    assert str(sent.url) == "http://127.0.0.1:8001/v1/chat/completions"
    assert "authorization" not in sent.headers
    # our model and limits; the caller's model, tools, token limit and extras are dropped
    assert json.loads(sent.content) == {
        "model": "qwen3.6",
        "messages": [
            {"role": "system", "content": "Answer ONLY from this run summary: Lightest passing stand: 90 grams."},
            {"role": "assistant", "content": "Done in 3 minutes."},
            {"role": "user", "content": "How many grams?"},
        ],
        "stream": True,
        "temperature": 0,
        "max_tokens": agent_llm.MAX_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
    }

    # the GX10's own record that the question was answered here
    (row,) = [json.loads(line) for line in (tmp_path / "artifacts" / "voice" / "agent_llm.jsonl").read_text().splitlines()]
    assert row["question"] == "How many grams?" and row["answer"] == "Ninety grams." and row["messages"] == 3
    assert TOKEN not in json.dumps(row)


def test_the_other_spelling_of_the_url_and_a_plain_answer(client, qwen):
    answer = {"choices": [{"message": {"role": "assistant", "content": "Ninety grams."}}]}
    qwen.reply = httpx.Response(200, json=answer)
    res = client.post("/llm/chat/completions", json={**ASK, "stream": False}, headers=AUTH)
    assert res.status_code == 200 and res.json() == answer
    assert json.loads(qwen.requests[0].content)["stream"] is False


def test_bad_requests_and_a_qwen_that_is_down(client, qwen):
    assert client.post("/llm/v1/chat/completions", content=b"not json", headers=AUTH).status_code == 422
    assert client.post("/llm/v1/chat/completions", json={"messages": []}, headers=AUTH).status_code == 422
    only_system = {"messages": [{"role": "system", "content": "hi"}]}
    assert client.post("/llm/v1/chat/completions", json=only_system, headers=AUTH).status_code == 422
    big = {"messages": [{"role": "user", "content": "x" * (agent_llm.MAX_BODY_BYTES + 1)}]}
    assert client.post("/llm/v1/chat/completions", json=big, headers=AUTH).status_code == 413
    assert qwen.requests == []

    qwen.error = httpx.ConnectError("refused")
    res = client.post("/llm/v1/chat/completions", json=ASK, headers=AUTH)
    assert res.status_code == 502 and "Qwen on the GX10" in res.json()["detail"]
    qwen.error = None
    qwen.reply = httpx.Response(503, json={"error": "loading"})
    assert client.post("/llm/v1/chat/completions", json=ASK, headers=AUTH).status_code == 502


def test_requests_are_rate_limited(client, qwen, monkeypatch):
    # conftest switches the limits off; this test wants them
    monkeypatch.setattr(access, "limiter", access.Limiter())
    monkeypatch.setattr(agent_llm, "RATE_RULES", [(2, 60.0)])
    codes = [client.post("/llm/v1/chat/completions", json=ASK, headers=AUTH).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_the_agent_is_set_up_with_qwen_as_its_llm():
    spec = importlib.util.spec_from_file_location("voice_agent", ROOT / "scripts" / "voice_agent.py")
    voice_agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(voice_agent)
    llm = voice_agent.custom_llm("https://caliper.example", "Qwen3.6-35B-A3B", "secret_1")
    assert llm == {"url": "https://caliper.example/llm/v1", "model_id": "Qwen3.6-35B-A3B",
                   "api_key": {"secret_id": "secret_1"}, "api_type": "chat_completions"}
    prompt = voice_agent.conversation_config("voice_a", llm)["agent"]["prompt"]
    # never a cloud model, and no tools (the door passes none on)
    assert prompt["llm"] == "custom-llm" and prompt["custom_llm"] == llm
    assert "built_in_tools" not in prompt and "tools" not in prompt
    assert "{{details}}" in prompt["prompt"] and "don't have that number" in prompt["prompt"]


TALK = {
    "model": "gpt-4o", "stream": True,
    "tools": [
        {"type": "function", "function": {"name": "start_design", "description": "Start a design", "x-extra": 1,
                                          "parameters": {"type": "object", "properties": {"request": {"type": "string"}}}}},
        {"type": "function", "function": {"name": "end_call", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "send_email", "parameters": {"type": "object"}}},
    ],
    "messages": [
        {"role": "system", "content": "You are Caliper."},
        {"role": "user", "content": "Design a desk stand for the ZenScreen."},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "start_design", "arguments": "{\"request\": \"a desk stand\"}"}},
            {"id": "call_2", "type": "function", "function": {"name": "send_email", "arguments": "{}"}},
        ]},
        {"role": "tool", "tool_call_id": "call_1", "content": "{\"run_id\": \"run_0123abcd\"}"},
        {"role": "tool", "tool_call_id": "call_2", "content": "sent"},
    ],
}


def test_only_caliper_tools_and_their_results_reach_qwen(client, qwen):
    res = client.post("/llm/v1/chat/completions", json=TALK, headers=AUTH)
    assert res.status_code == 200
    (sent,) = qwen.requests
    body = json.loads(sent.content)
    # Caliper's own tool, with only its name, description and parameters; end_call and anything else are dropped
    assert body["tools"] == [{"type": "function", "function": {
        "name": "start_design", "description": "Start a design",
        "parameters": {"type": "object", "properties": {"request": {"type": "string"}}}}}]
    assert body["tool_choice"] == "auto"
    assert body["messages"] == [
        {"role": "system", "content": "You are Caliper."},
        {"role": "user", "content": "Design a desk stand for the ZenScreen."},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "start_design", "arguments": "{\"request\": \"a desk stand\"}"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": "{\"run_id\": \"run_0123abcd\"}"},
    ]


def test_a_streamed_tool_call_is_logged(client, qwen, tmp_path):
    qwen.reply = httpx.Response(200, content=(
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"run_status","arguments":""}}]}}]}\n\n'
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"{\\"run_id\\": \\"run_0123abcd\\"}"}}]}}]}\n\n'
        b"data: [DONE]\n\n"), headers={"content-type": "text/event-stream"})
    client.post("/llm/v1/chat/completions", json=TALK, headers=AUTH)
    rows = [json.loads(line) for line in (tmp_path / "artifacts" / "voice" / "agent_llm.jsonl").read_text().splitlines()]
    assert rows[-1]["answer"] == '[run_status] {"run_id": "run_0123abcd"}'
