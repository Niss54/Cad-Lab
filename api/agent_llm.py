"""The phone agent's brain: ElevenLabs sends the call's conversation here and Qwen on this GX10 answers it."""
# the one door from the tunnel to llama-server: POST /llm/v1/chat/completions with the secret token, nothing else.
# ElevenLabs only turns speech into text and text into speech; every answer is written by the local model.
# Talk to Caliper: Caliper's own tools (api/voice_tools.py) pass through so Qwen can call them; no other tool does.

import hmac
import json
import logging
import os
import time

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.background import BackgroundTask

from api import access, store

log = logging.getLogger(__name__)
router = APIRouter(prefix="/llm")

# short spoken answers: the agent's prompt asks for under two sentences (a tool call's arguments fit too)
MAX_TOKENS = 200
MAX_MESSAGES = 60
MAX_BODY_BYTES = 64 * 1024
ROLES = {"system", "user", "assistant"}
# the only tools Qwen may be offered and may call: Talk to Caliper's own, which run on this GX10
CALIPER_TOOLS = {"start_design", "run_status", "devices"}
# a phone call asks a few questions a minute; anything faster isn't a call
RATE_RULES = [(60, 60.0)]
TIMEOUT = httpx.Timeout(30.0, connect=3.0)


def token() -> str:
    return os.getenv("CALIPER_LLM_TOKEN", "").strip()


def llm_url() -> str:
    return os.getenv("LLM_URL", "http://127.0.0.1:8001").rstrip("/") + "/v1/chat/completions"


def _text(content) -> str:
    # OpenAI messages carry a string or a list of {type: text, text: ...} parts
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("type") == "text")
    return ""


def _tool_calls(m: dict) -> list[dict]:
    # an assistant's calls of Caliper's tools, reduced to id, name and the arguments text
    calls = []
    for c in m.get("tool_calls") or []:
        f = c.get("function") if isinstance(c, dict) else None
        if isinstance(f, dict) and f.get("name") in CALIPER_TOOLS and isinstance(c.get("id"), str):
            args = f.get("arguments")
            calls.append({"id": c["id"], "type": "function",
                          "function": {"name": f["name"], "arguments": args if isinstance(args, str) else json.dumps(args or {})}})
    return calls


def clean_messages(raw) -> list[dict]:
    """Role and text from each message; calls of Caliper's tools and their results; everything else is dropped."""
    if not isinstance(raw, list):
        return []
    messages = []
    called: set[str] = set()
    for m in raw[-MAX_MESSAGES:]:
        if not isinstance(m, dict):
            continue
        role, text = m.get("role"), _text(m.get("content"))
        if role == "assistant" and (calls := _tool_calls(m)):
            called.update(c["id"] for c in calls)
            messages.append({"role": "assistant", "content": text, "tool_calls": calls})
        elif role == "tool":
            # a result only when it answers a call of ours that is in this conversation
            if m.get("tool_call_id") in called:
                messages.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": text[:4000]})
        elif role in ROLES and text.strip():
            messages.append({"role": role, "content": text})
    return messages


def caliper_tools(raw) -> list[dict]:
    """The caller's tool list, keeping only Caliper's own tools and only their name, description and parameters."""
    tools = []
    for t in raw if isinstance(raw, list) else []:
        f = t.get("function") if isinstance(t, dict) else None
        if isinstance(f, dict) and f.get("name") in CALIPER_TOOLS:
            tools.append({"type": "function", "function": {
                "name": f["name"], "description": str(f.get("description") or "")[:1000],
                "parameters": f.get("parameters") if isinstance(f.get("parameters"), dict) else {"type": "object", "properties": {}},
            }})
    return tools


def upstream_body(body: dict, messages: list[dict]) -> dict:
    """What llama-server gets: our model, our limits, thinking off, and Caliper's own tools if offered. Nothing else."""
    payload = {
        "model": os.getenv("MODEL_NAME", "qwen3.6"),
        "messages": messages,
        "stream": body.get("stream") is not False,
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    tools = caliper_tools(body.get("tools"))
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    return payload


def _log_path():
    return store.artifact_dir() / "voice" / "agent_llm.jsonl"


def _record(row: dict) -> None:
    # stays on the GX10: the proof that a call's question was answered here
    log.info("agent question answered by Qwen in %.1f s: %r -> %r", row["seconds"], row["question"], row["answer"])
    try:
        _log_path().parent.mkdir(parents=True, exist_ok=True)
        with _log_path().open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError as e:
        log.warning("couldn't log the agent's question: %s", e)


def _answer_from_sse(data: bytes) -> str:
    said = []
    for line in data.decode("utf-8", "replace").splitlines():
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            continue
        try:
            delta = json.loads(line[5:])["choices"][0].get("delta", {})
        except (ValueError, KeyError, IndexError):
            continue
        said.append(delta.get("content") or "")
        # a tool call streams its name once, then its arguments in pieces
        for call in delta.get("tool_calls") or []:
            f = call.get("function") or {}
            said.append(f"[{f['name']}] " if f.get("name") else (f.get("arguments") or ""))
    return "".join(said)


async def _chat(request: Request):
    secret = token()
    if not secret:
        # no token in .env: the door doesn't exist
        raise HTTPException(404, "Not Found")
    given = request.headers.get("authorization", "")
    given = given[7:].strip() if given[:7].lower() == "bearer " else ""
    if not hmac.compare_digest(given.encode(), secret.encode()):
        raise HTTPException(401, "Wrong or missing token.")
    wait = access.limiter.take("agent_llm", RATE_RULES)
    if wait is not None:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": str(int(wait) + 1)})
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(413, "The conversation is too long.")
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(422, "Send a chat completions JSON body.")
    messages = clean_messages(body.get("messages"))
    if not any(m["role"] == "user" for m in messages):
        raise HTTPException(422, "No user message.")
    payload = upstream_body(body, messages)
    question = next(m["content"] for m in reversed(messages) if m["role"] == "user")[:200]
    started = time.monotonic()
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "messages": len(messages), "question": question,
           "from": request.headers.get("user-agent", "")[:80]}

    client = httpx.AsyncClient(timeout=TIMEOUT)
    try:
        res = await client.send(client.build_request("POST", llm_url(), json=payload), stream=True)
    except httpx.HTTPError as e:
        await client.aclose()
        raise HTTPException(502, f"Qwen on the GX10 didn't answer: {type(e).__name__}")
    if res.status_code != 200:
        await res.aclose()
        await client.aclose()
        raise HTTPException(502, f"Qwen on the GX10 answered {res.status_code}.")

    if not payload["stream"]:
        data = await res.aread()
        await res.aclose()
        await client.aclose()
        try:
            message = json.loads(data)["choices"][0]["message"]
            calls = [f"[{c['function']['name']}] {c['function'].get('arguments', '')}" for c in message.get("tool_calls") or []]
            answer = (message.get("content") or "") + " ".join(calls)
        except (ValueError, KeyError, IndexError, TypeError):
            answer = ""
        _record({**row, "answer": answer[:300], "seconds": round(time.monotonic() - started, 2)})
        return JSONResponse(json.loads(data) if answer else {"error": "no answer"}, status_code=200 if answer else 502)

    seen = bytearray()

    async def relay():
        async for chunk in res.aiter_bytes():
            seen.extend(chunk)
            yield chunk

    async def done():
        await res.aclose()
        await client.aclose()
        _record({**row, "answer": _answer_from_sse(bytes(seen))[:300], "seconds": round(time.monotonic() - started, 2)})

    return StreamingResponse(relay(), media_type="text/event-stream", background=BackgroundTask(done),
                             headers={"Cache-Control": "no-cache"})


# ElevenLabs adds /chat/completions to the agent's server URL; both spellings of that URL end up here
@router.post("/v1/chat/completions")
async def chat_v1(request: Request):
    return await _chat(request)


@router.post("/chat/completions")
async def chat(request: Request):
    return await _chat(request)
