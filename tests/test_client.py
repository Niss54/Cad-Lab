import asyncio
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from grammar.fixup import tidy_template
from grammar.schema import DesignTemplate, design_template_json_schema
from llm.client import LLMError, chat_json

EXAMPLE = Path(__file__).resolve().parents[1] / "grammar" / "examples" / "zenscreen_cradle_handwritten.json"
GOOD = EXAMPLE.read_text(encoding="utf-8")


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, body))
        content = self.server.replies.pop(0)
        out = json.dumps(
            {
                "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def server(monkeypatch):
    """A fake llama-server: answers with the queued replies and records each request."""
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.requests, srv.replies = [], []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("LLM_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    yield srv
    srv.shutdown()
    srv.server_close()


def _ask(**kw):
    messages = [{"role": "system", "content": "design"}, {"role": "user", "content": "a cradle"}]
    return asyncio.run(chat_json(messages, DesignTemplate, **kw))


def test_sends_schema_with_thinking_off(server):
    server.replies = [GOOD]
    t, info = _ask()
    assert t.output == "stand"
    path, body = server.requests[0]
    assert path == "/v1/chat/completions"
    assert body["response_format"]["json_schema"] == {"name": "DesignTemplate", "schema": design_template_json_schema()}
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert (info["tokens_in"], info["tokens_out"], info["retries"], info["valid_raw"]) == (100, 50, 0, True)


def test_llm_url_with_v1_suffix_still_works(server, monkeypatch):
    port = server.server_address[1]
    monkeypatch.setenv("LLM_URL", f"http://127.0.0.1:{port}/v1/")
    server.replies = [GOOD]
    _ask()
    assert server.requests[0][0] == "/v1/chat/completions"


def test_retries_once_on_invalid_json(server):
    server.replies = ['{"strategy": "cut off', GOOD]
    t, info = _ask()
    assert t.output == "stand"
    assert len(server.requests) == 2
    assert (info["retries"], info["valid_raw"], info["tokens_out"]) == (1, False, 100)
    # the retry shows the model its bad reply and why it failed
    retry = server.requests[1][1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": '{"strategy": "cut off'}
    assert "not valid JSON" in retry[-1]["content"]


def test_raises_after_second_invalid_reply(server):
    server.replies = ["{", "{"]
    with pytest.raises(LLMError, match="invalid twice") as err:
        _ask()
    assert len(server.requests) == 2
    assert err.value.info["tokens_out"] == 100


def test_fixup_applied_before_validation(server):
    bad = json.loads(GOOD)
    bad["output"] = "missing"
    bad["params"][5]["default"] = 40
    server.replies = [json.dumps(bad)]
    t, info = _ask(fixup=tidy_template)
    assert len(server.requests) == 1
    assert t.output == "stand" and t.params[5].default == 25
    assert info["valid_raw"] is False and info["retries"] == 0
    assert len(info["fixed"]) == 2


def test_images_encoded_in_last_user_message(server):
    server.replies = [GOOD]
    pngs = [b"\x89PNG\r\n\x1a\nfront", b"\x89PNG\r\n\x1a\nside"]
    messages = [
        {"role": "system", "content": "review"},
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "{}"},
        {"role": "user", "content": "look at these"},
    ]
    asyncio.run(chat_json(messages, DesignTemplate, images=pngs))
    sent = server.requests[0][1]["messages"]
    assert sent[1]["content"] == "first"
    assert sent[3]["content"] == [
        {"type": "text", "text": "look at these"},
        *({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(p).decode()}} for p in pngs),
    ]
    # the caller's messages are left alone
    assert messages[3]["content"] == "look at these"


def test_fixup_reason_goes_back_in_the_retry(server):
    # channel -> channel_up -> channel_tilt -> channel: no order can build these, so tidy_template refuses it
    looped = json.loads(GOOD)
    next(op for op in looped["ops"] if op["id"] == "channel")["a"] = "channel_up"
    server.replies = [json.dumps(looped), GOOD]
    t, info = _ask(fixup=tidy_template)
    assert t.output == "stand" and info["retries"] == 1 and info["valid_raw"] is True
    feedback = server.requests[1][1]["messages"][-1]["content"]
    assert "use each other in a circle" in feedback and "not valid JSON" not in feedback
