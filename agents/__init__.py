"""Qwen agents: spec (request -> ConstraintSheet), designer (-> DesignTemplate), recommender (-> RecommendationSet)."""

import json
import re
from functools import cache
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "prompts"
EXAMPLES = Path(__file__).resolve().parents[1] / "grammar" / "examples"
_EXAMPLE = re.compile(r"\{\{example:([a-z0-9_]+)\}\}")


@cache
def load_prompt(name: str) -> str:
    """agents/prompts/<name>.md with {{example:x}} replaced by grammar/examples/x.json; identical on every call."""
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")

    def example(m: re.Match) -> str:
        return json.dumps(json.loads((EXAMPLES / f"{m.group(1)}.json").read_text(encoding="utf-8")))

    return _EXAMPLE.sub(example, text)
