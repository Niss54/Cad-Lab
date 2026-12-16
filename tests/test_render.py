import json
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from checks.pool import make_pool
from checks.render import render_views
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, load_twin

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = DesignTemplate.model_validate_json(
    (ROOT / "grammar" / "examples" / "zenscreen_cradle_handwritten.json").read_text(encoding="utf-8")
)
TASK = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))
SHEET = ConstraintSheet.model_validate(TASK["sheet"])
ZEN = load_twin("zenscreen")


# runs inside a spawned worker, so it lives at module level
def timed_render(path: str, size: int) -> tuple[str, float]:
    t0 = time.perf_counter()
    out = render_views(EXAMPLE, {}, ZEN, SHEET, path, size=size)
    return str(out), time.perf_counter() - t0


def test_render_views_in_a_spawn_worker(tmp_path, capsys):
    pool = make_pool(1)
    try:
        first = pool.submit(timed_render, str(tmp_path / "first.png"), 1024).result(timeout=120)
        path, secs = pool.submit(timed_render, str(tmp_path / "views.png"), 1024).result(timeout=120)
        small, _ = pool.submit(timed_render, str(tmp_path / "small.png"), 512).result(timeout=120)
    finally:
        pool.shutdown(wait=True)
    with capsys.disabled():
        print(f"\nrender in a spawn worker: first {first[1]:.2f} s (loads matplotlib), then {secs:.2f} s")
    assert secs < 2.0

    img = np.asarray(Image.open(path).convert("RGB")).astype(int)
    assert img.shape == (1024, 1024, 3) and Path(path).stat().st_size > 20_000
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    # the blue part, the red USB-C keep-out and the grey device ghost all show up
    assert ((b > 120) & (b - r > 60)).sum() > 2000
    assert ((r > 180) & (g < 90) & (b < 90)).sum() > 20
    assert ((abs(r - g) < 12) & (abs(g - b) < 20) & (r < 235) & (r > 120)).sum() > 2000
    # the four views each draw something
    for quarter in (img[:512, :512], img[:512, 512:], img[512:, :512], img[512:, 512:]):
        assert (quarter.sum(axis=2) < 700).sum() > 500
    # no global state: a second size in the same worker comes out at that size
    assert Image.open(small).size == (512, 512)


def test_render_refuses_a_template_that_does_not_compile(tmp_path):
    bad = EXAMPLE.model_copy(deep=True)
    bad.ops[1].radius = -1
    with pytest.raises(ValueError, match="op 1 fillet"):
        render_views(bad, {}, ZEN, SHEET, tmp_path / "bad.png")
    assert not (tmp_path / "bad.png").exists()
