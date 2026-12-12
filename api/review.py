"""Review mode: one design in, Qwen's checked fixes out (search.review.review_design), as plain JSON."""

import asyncio
import json
import logging
import math
import os
import re
import threading
from pathlib import Path

from api import store
from grammar.schema import DesignTemplate
from twins.models import NO_DEVICE, ConstraintSheet, DeviceTwin

log = logging.getLogger(__name__)

# samples per sweep; tests make it smaller
K = 64
# llm.client's chat by default; tests put a fake here
CHAT = None
_ID = re.compile(r"^review_[0-9a-f]{8}$")

_pool = None
_pool_lock = threading.Lock()


def shared_pool():
    """The checker pool reviews share: made on first use, made again if a worker crash broke it."""
    global _pool
    from checks.pool import make_pool

    with _pool_lock:
        if _pool is None or getattr(_pool, "_broken", False):
            _pool = make_pool(int(os.getenv("N_WORKERS", "16")))
        return _pool


def shutdown_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None


def review_dir() -> Path:
    return store.artifact_dir() / "reviews"


def file_path(review_id: str, suffix: str) -> Path | None:
    """A review's .json, .stl or .png, or None if the id isn't one of ours."""
    return review_dir() / f"{review_id}{suffix}" if _ID.match(review_id) else None


def to_json(x):
    """A ReviewResult (dataclass or pydantic) as plain JSON; json has no infinity, so a miss without a number is null."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    if isinstance(x, dict):
        return {k: to_json(v) for k, v in x.items()}
    if hasattr(x, "model_dump"):
        return to_json(x.model_dump(mode="json"))
    if hasattr(x, "__dataclass_fields__"):
        return {k: to_json(getattr(x, k)) for k in x.__dataclass_fields__}
    return x


# the real failed designs in grammar/examples/review/, with the twin and fit task each came from
# (from the commit that added them, 38f9221: two live ZenScreen runs and an E1 GX10 run)
EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "grammar" / "examples" / "review"
EXAMPLES = {
    "failed_retained": ("zenscreen", "01_zenscreen_stand", "live run run_86336996, designer 0: nothing holds the screen's back"),
    "failed_valid_solid": ("zenscreen", "01_zenscreen_stand", "live run run_fc6d28c6, designer 2: comes out as 2 separate pieces"),
    "failed_collision": ("gx10", "04_gx10_vertical", "E1 run, seed 2: collides with the GX10 on its -Z side"),
}


def examples() -> list[dict]:
    """The example designs as they are on disk, each with its twin and task; files without an entry are skipped."""
    out = []
    for name, (twin_id, task, about) in EXAMPLES.items():
        path = EXAMPLES_DIR / f"{name}.json"
        if path.is_file():
            template = json.loads(path.read_text(encoding="utf-8"))
            out.append({"name": name, "twin_id": twin_id, "task": task, "about": about, "template": template})
    return out


def _load_review_design():
    # imported per review, so a broken search/ import fails that review, not the API (tests swap this)
    from search.review import review_design

    return review_design


def make_files(
    review_id: str, template: DesignTemplate, twin: DeviceTwin | None, sheet: ConstraintSheet, pool
) -> dict:
    """The best patched design's STL and render, next to the review's JSON."""
    from checks.geometry import export_stl
    from checks.render import render_views

    urls = {"stl_url": None, "png_url": None}
    for kind, fn, args in (
        ("stl", export_stl, (str(file_path(review_id, ".stl")),)),
        ("png", render_views, (str(file_path(review_id, ".png")), 1024)),
    ):
        try:
            pool.submit(fn, template, {}, twin, sheet, *args).result(timeout=120)
            urls[f"{kind}_url"] = f"/reviews/{review_id}/{kind}"
        except Exception:
            # OpenCascade, a timeout or a broken pool: no file is fine, the review's numbers still stand
            log.exception("review %s: no %s", review_id, kind)
    return urls


def run(
    review_id: str, template: DesignTemplate, twin: DeviceTwin | None, sheet: ConstraintSheet,
    rounds: int | None = None,
) -> dict:
    """Runs on a worker thread with its own event loop, like a live run; returns and saves the JSON."""
    pool = shared_pool()
    extra = {"chat": CHAT} if CHAT is not None else {}
    if rounds is not None:
        extra["rounds"] = rounds
    # the recommender's render goes next to the reviews, not in its default folder
    result = asyncio.run(
        _load_review_design()(template, twin, sheet, k=K, pool=pool, artifact_dir=review_dir(), **extra)
    )
    # the twin and sheet go with it, so the print check later knows the bed and which twin it fits
    twin_id = twin.id if twin is not None else NO_DEVICE
    out = {"review_id": review_id, **to_json(result), "twin_id": twin_id, "sheet": sheet.model_dump(mode="json")}

    best = getattr(result, "best_template", None)
    if isinstance(best, dict):
        best = DesignTemplate.model_validate(best)
    review_dir().mkdir(parents=True, exist_ok=True)
    out.update(make_files(review_id, best, twin, sheet, pool) if best is not None else {"stl_url": None, "png_url": None})
    file_path(review_id, ".json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out
