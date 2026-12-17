"""Warm llama-server's prompt cache before a demo: one designer request with the shared prompt prefix."""
# usage, on the GX10 with Qwen up (scripts/start_qwen.sh): python scripts/warmup.py
# the UI's "Warm up" button does the same through POST /warmup

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from api.warmup import warm
    from llm.client import LLMError

    try:
        r = asyncio.run(warm())
    except LLMError as e:
        print(f"couldn't warm up: {e}")
        return 1
    print(f"warm in {r['seconds']:.1f} s ({r['prompt_tokens']} prompt tokens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
