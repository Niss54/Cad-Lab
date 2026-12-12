"""Warms llama-server's prompt cache with the designer's shared prompt prefix, so a demo's first designs start fast."""

import time


def designer_messages() -> list[dict]:
    """The start every designer's prompt shares, whatever the request: the grammar guide and the general rules.
    No sheet and no device: those come with each request, after this."""
    from agents import load_prompt

    return [
        {"role": "system", "content": load_prompt("designer")},
        {"role": "user", "content": "Constraint sheet:"},
    ]


async def warm() -> dict:
    """One request, one token back: llama-server reads and caches the whole prompt. Raises llm.client.LLMError."""
    from llm.client import chat_text

    t0 = time.perf_counter()
    _, info = await chat_text(designer_messages(), temperature=0.0, max_tokens=1)
    return {"seconds": round(time.perf_counter() - t0, 2), "prompt_tokens": info["tokens_in"]}
