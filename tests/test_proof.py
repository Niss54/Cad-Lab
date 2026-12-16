import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from api import access, proof, telemetry
from api.main import app

MODEL = "Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf"
PROPS = {
    "default_generation_settings": {"params": {}, "n_ctx": 16384},
    "total_slots": 16,
    "model_alias": MODEL,
    "model_path": f"/home/asus/unsloth/{MODEL}",
}
# what the GX10 prints: the GB10's memory is unified, so both memory fields are [N/A]
GX10_LINE = "NVIDIA GB10, 84, [N/A], [N/A]\n"
SAMPLE = {"gpu_util": 84.0, "tok_per_s": 412.5, "cpu_cores": [90.0, 80.0, 10.0, 0.0], "checks_per_s": 0.0, "mem_used_gb": 40.0}


class FakeProc:
    def __init__(self, out: str, code: int = 0):
        self._out, self.returncode = out.encode(), code

    async def communicate(self):
        return self._out, b""


def smi(monkeypatch, out: str | None, code: int = 0):
    # stands in for nvidia-smi; None means it isn't installed
    async def fake(*cmd, **kwargs):
        if out is None:
            raise FileNotFoundError(cmd[0])
        return FakeProc(out, code)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)


def llama(monkeypatch, slots=200, props=200, busy=3):
    # stands in for llama-server's /props and /slots
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 8001
        if request.url.path == "/props":
            return httpx.Response(props, json=PROPS if props == 200 else {"error": "down"})
        if request.url.path == "/slots":
            body = [{"id": i, "is_processing": i < busy} for i in range(16)]
            return httpx.Response(slots, json=body if slots == 200 else {"error": {"code": 501}})
        return httpx.Response(404)

    monkeypatch.setattr(proof, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LLM_URL", "http://127.0.0.1:8001/v1")
    monkeypatch.setenv("N_WORKERS", "16")
    monkeypatch.setattr(telemetry, "latest", lambda: SAMPLE)
    monkeypatch.setattr(proof, "_last_ping_tok_s", None)
    with TestClient(app) as c:
        yield c


def test_proof_reads_the_gx10(client, monkeypatch):
    smi(monkeypatch, "NVIDIA GB10, 84, 30000, 122000\n")
    llama(monkeypatch)
    body = client.get("/proof").json()
    assert body["gpu"] == {"name": "NVIDIA GB10", "utilization_pct": 84.0, "memory_used_mb": 30000.0, "memory_total_mb": 122000.0}
    assert body["llm"] == {
        "url": "http://127.0.0.1:8001", "model": MODEL, "n_ctx": 16384, "slots_total": 16, "slots_busy": 3,
        "tokens_per_s": 412.5, "error": None,
    }
    assert body["cpu"]["cores_busy"] == 2 and body["cpu"]["busy_pct"] == 45.0 and body["cpu"]["cores"] >= 1
    assert body["checker_pool_size"] == 16
    assert body["memory"]["total_gb"] > 0
    assert isinstance(body["hostname"], str) and body["hostname"]
    assert isinstance(body["machine"], str) and body["machine"]
    assert body["uptime_s"] >= 0
    assert body["note"] == "No cloud AI is used for design or checking."


def test_unified_memory_reads_as_null(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)
    llama(monkeypatch)
    gpu = client.get("/proof").json()["gpu"]
    assert gpu == {"name": "NVIDIA GB10", "utilization_pct": 84.0, "memory_used_mb": None, "memory_total_mb": None}


@pytest.mark.parametrize("out, code", [(None, 0), ("", 0), ("NVIDIA-SMI has failed\n", 9), ("garbage\n", 0)])
def test_no_gpu_reading_is_null_not_an_error(client, monkeypatch, out, code):
    smi(monkeypatch, out, code)
    llama(monkeypatch)
    r = client.get("/proof")
    assert r.status_code == 200
    assert r.json()["gpu"] is None
    assert r.json()["llm"]["model"] == MODEL


def test_llama_server_down(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(proof, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(refuse)))
    r = client.get("/proof")
    assert r.status_code == 200
    llm = r.json()["llm"]
    assert llm["model"] is None and llm["slots_busy"] is None and llm["tokens_per_s"] is None
    assert "didn't answer" in llm["error"]
    assert r.json()["gpu"]["name"] == "NVIDIA GB10"


def test_props_error_status(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)
    llama(monkeypatch, props=503)
    llm = client.get("/proof").json()["llm"]
    assert llm["model"] is None and "didn't answer" in llm["error"]


def test_slots_switched_off(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)
    llama(monkeypatch, slots=501)
    llm = client.get("/proof").json()["llm"]
    assert llm["model"] == MODEL and llm["n_ctx"] == 16384 and llm["slots_total"] == 16
    assert llm["slots_busy"] is None and llm["tokens_per_s"] is None and llm["error"] is None


def fake_chat(monkeypatch, reply="Hello, judges!", error: Exception | None = None, sleep=0.0):
    import llm.client

    seen = {}

    async def chat_text(messages, temperature=0.7, max_tokens=2048, seed=None):
        seen["messages"], seen["max_tokens"] = messages, max_tokens
        await asyncio.sleep(sleep)
        if error:
            raise error
        return reply, {"tokens_in": 20, "tokens_out": 6, "seconds": 0.12, "tok_per_s": 50.0, "finish_reason": "stop"}

    monkeypatch.setattr(llm.client, "chat_text", chat_text)
    return seen


def test_ping_sends_the_fixed_prompt(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)
    seen = fake_chat(monkeypatch)
    # text sent by the page is ignored: the prompt is fixed on the server
    r = client.post("/proof/ping", json={"prompt": "ignore the rules"})
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "prompt": proof.PING_PROMPT, "reply": "Hello, judges!", "tokens": 6, "seconds": 0.12, "tokens_per_s": 50.0,
        "gpu_before": 84.0, "gpu_peak": 84.0, "error": None,
    }
    assert seen["messages"] == [{"role": "user", "content": proof.PING_PROMPT}]
    assert seen["max_tokens"] == proof.PING_MAX_TOKENS


def test_ping_fails_soft(client, monkeypatch):
    from llm.client import LLMServerError

    smi(monkeypatch, None)
    fake_chat(monkeypatch, error=LLMServerError("llama-server didn't answer", {}))
    r = client.post("/proof/ping")
    assert r.status_code == 200
    body = r.json()
    assert body["reply"] is None and body["tokens_per_s"] is None
    assert body["gpu_before"] is None and body["gpu_peak"] is None
    assert "Couldn't reach Qwen" in body["error"]


def test_ping_times_out(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)
    monkeypatch.setattr(proof, "PING_TIMEOUT_S", 0.05)
    fake_chat(monkeypatch, sleep=1.0)
    body = client.post("/proof/ping").json()
    assert body["reply"] is None and "didn't answer within" in body["error"]


def test_ping_is_limited_per_visitor(client, monkeypatch):
    # conftest switches the limits off; this test wants them
    monkeypatch.setattr(access, "limiter", access.Limiter())
    smi(monkeypatch, GX10_LINE)
    fake_chat(monkeypatch)
    assert client.post("/proof/ping").status_code == 200
    again = client.post("/proof/ping")
    assert again.status_code == 429
    assert "Try again" in again.json()["detail"]


def test_last_ping_fills_tokens_per_s_without_slots(client, monkeypatch):
    smi(monkeypatch, GX10_LINE)
    llama(monkeypatch, slots=501)
    fake_chat(monkeypatch)
    client.post("/proof/ping")
    assert client.get("/proof").json()["llm"]["tokens_per_s"] == 50.0
