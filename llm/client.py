"""Async JSON chat with llama-server (Qwen3.6): schema enforced, thinking off, one retry."""

import base64
import json
import os
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from grammar.patch import RecommendationSet, recommendation_set_json_schema
from grammar.schema import DesignTemplate, _flatten, design_template_json_schema

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

M = TypeVar("M", bound=BaseModel)
Fixup = Callable[[dict], tuple[dict, list[str]]]

# 16 slots share the GPU, so one long reply can take minutes
TIMEOUT_S = 600


class LLMError(RuntimeError):
    """The server failed, or both replies were invalid; .info has the tokens and time spent."""

    def __init__(self, message: str, info: dict) -> None:
        super().__init__(message)
        self.info = info


class LLMServerError(LLMError):
    """llama-server didn't answer or returned an HTTP error: not the model's fault."""


def base_url() -> str:
    # LLM_URL works with or without a trailing /v1
    url = os.getenv("LLM_URL", "http://127.0.0.1:8001").rstrip("/")
    return url.removesuffix("/v1")


@lru_cache(maxsize=None)
def schema_for(model_cls: type[BaseModel]) -> dict:
    """Flat JSON schema for structured output; callers must not change it."""
    if model_cls is DesignTemplate:
        return design_template_json_schema()
    if model_cls is RecommendationSet:
        return recommendation_set_json_schema()
    raw = model_cls.model_json_schema()
    return _flatten(raw, raw.get("$defs", {}))


def _png_part(png: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}}


def _with_images(messages: list[dict], images: list[bytes]) -> list[dict]:
    # images go in the last user message; the caller's list is left alone
    out = [dict(m) for m in messages]
    for m in reversed(out):
        if m.get("role") == "user":
            content = m.get("content") or ""
            parts = list(content) if isinstance(content, list) else [{"type": "text", "text": content}]
            m["content"] = parts + [_png_part(png) for png in images]
            return out
    raise ValueError("images need a user message to go in")


def _valid(model_cls: type[BaseModel], data) -> bool:
    try:
        model_cls.model_validate(data)
        return True
    except ValidationError:
        return False


def _why(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5])
    if isinstance(e, json.JSONDecodeError):
        return f"not valid JSON ({e})"
    # a fixup's own reason, e.g. ops that use each other in a circle
    return str(e)


def _done(info: dict) -> dict:
    info["seconds"] = round(info["seconds"], 3)
    info["tok_per_s"] = round(info["tokens_out"] / info["seconds"], 1) if info["seconds"] else 0.0
    return info


def _body(convo: list[dict], temperature: float, max_tokens: int, seed: int | None) -> dict:
    body = {
        "model": os.getenv("MODEL_NAME", "qwen3.6"),
        "messages": convo,
        "chat_template_kwargs": {"enable_thinking": False},
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if seed is not None:
        body["seed"] = seed
    return body


async def _post(client: httpx.AsyncClient, body: dict, info: dict) -> dict:
    # one request; adds its time and tokens to info and returns the first choice
    url = f"{base_url()}/v1/chat/completions"
    t0 = time.perf_counter()
    try:
        r = await client.post(url, json=body)
    except httpx.HTTPError as e:
        info["seconds"] += time.perf_counter() - t0
        raise LLMServerError(f"llama-server at {url} didn't answer: {type(e).__name__}: {e}", _done(info)) from None
    info["seconds"] += time.perf_counter() - t0
    if r.status_code != 200:
        raise LLMServerError(f"llama-server returned {r.status_code}: {r.text[:300]}", _done(info))
    reply = r.json()
    usage = reply.get("usage") or {}
    info["tokens_in"] += int(usage.get("prompt_tokens") or 0)
    info["tokens_out"] += int(usage.get("completion_tokens") or 0)
    return reply["choices"][0]


async def chat_text(
    messages: list[dict], temperature: float = 0.7, max_tokens: int = 2048, seed: int | None = None
) -> tuple[str, dict]:
    """One plain-text reply (no schema, thinking off), plus usage info. Raises LLMServerError."""
    info = {"tokens_in": 0, "tokens_out": 0, "seconds": 0.0, "tok_per_s": 0.0, "finish_reason": ""}
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        choice = await _post(client, _body(list(messages), temperature, max_tokens, seed), info)
    info["finish_reason"] = choice.get("finish_reason") or ""
    return choice["message"].get("content") or "", _done(info)


async def chat_json(
    messages: list[dict],
    model_cls: type[M],
    schema: dict | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    images: list[bytes] | None = None,
    fixup: Fixup | None = None,
    seed: int | None = None,
) -> tuple[M, dict]:
    """One structured reply validated as model_cls, plus usage info. Raises LLMError."""
    schema = schema if schema is not None else schema_for(model_cls)
    convo = _with_images(messages, images) if images else list(messages)
    response_format = {"type": "json_schema", "json_schema": {"name": model_cls.__name__, "schema": schema}}
    info = {"tokens_in": 0, "tokens_out": 0, "seconds": 0.0, "tok_per_s": 0.0, "retries": 0, "fixed": [], "valid_raw": False}
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        for attempt in range(2):
            body = {**_body(convo, temperature, max_tokens, seed), "response_format": response_format}
            choice = await _post(client, body, info)
            text = choice["message"].get("content") or ""
            try:
                data = json.loads(text)
                if attempt == 0:
                    info["valid_raw"] = _valid(model_cls, data)
                fixes: list[str] = []
                if fixup is not None:
                    data, fixes = fixup(data)
                obj = model_cls.model_validate(data)
            except ValueError as e:
                # ValidationError and JSONDecodeError are both ValueErrors
                why = _why(e)
                if choice.get("finish_reason") == "length":
                    why = f"it was cut off at max_tokens={max_tokens}, keep it shorter; {why}"
                if attempt == 0:
                    convo = [
                        *convo,
                        {"role": "assistant", "content": text},
                        {"role": "user", "content": f"That reply was not valid: {why}. Send the whole JSON again, fixed."},
                    ]
                continue
            info["retries"] = attempt
            info["fixed"] = fixes
            return obj, _done(info)
    info["retries"] = 1
    raise LLMError(f"{model_cls.__name__}: reply was invalid twice: {why}", _done(info))
