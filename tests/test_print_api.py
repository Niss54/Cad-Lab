import json
from pathlib import Path

import pytest
import trimesh
from fastapi.testclient import TestClient

from api import review, store
from api.main import app
from checks.report import CheckReport
from twins.models import load_twin

ROOT = Path(__file__).resolve().parents[1]
SHEET = json.loads((ROOT / "eval" / "fit_tasks" / "01_zenscreen_stand.json").read_text(encoding="utf-8"))["sheet"]
DESIGN = "run_0123abcd-d02i1"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "demo_assets")
    monkeypatch.setenv("REPLAY", "false")
    with TestClient(app) as c:
        yield c


def passed_design(tmp_path: Path, grams_est: float = 29.8) -> Path:
    """A passed design the way a live run leaves it: its STL in ARTIFACT_DIR and its run, design and report rows."""
    stl = tmp_path / "artifacts" / f"{DESIGN}.stl"
    stl.parent.mkdir(parents=True, exist_ok=True)
    trimesh.creation.box((40, 30, 20)).export(str(stl))
    store.save_run("run_0123abcd", "a stand", "zenscreen", "grammar", 4, "2026-10-11T00:00:00", source="live")
    store.set_constraint("run_0123abcd", json.dumps(SHEET))
    store.save_design(DESIGN, "run_0123abcd", status="passed")
    report = CheckReport(params={}, valid_solid=True, passed=True, grams_est=grams_est, overhang_frac=0.0, score=-grams_est)
    store.save_sample(f"{DESIGN}-best", DESIGN, "{}")
    store.save_report(f"{DESIGN}-best", True, report.score, report.model_dump_json(), str(stl))
    return stl


def test_design_print_report_is_computed_from_its_stl_and_cached(client, tmp_path):
    stl = passed_design(tmp_path)
    r = client.get(f"/designs/{DESIGN}/print")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["design_id"] == DESIGN and rep["stl"] == f"{DESIGN}_print.stl"
    assert rep["print_ready"] and rep["bodies"] == 1 and rep["watertight"] and rep["fits_bed"]
    assert rep["sheet_from"] == "run run_0123abcd" and rep["part_type"] == "stand" and rep["limits_from"] == "sheet"
    assert rep["grams"] == pytest.approx(29.8, abs=0.1) and rep["grams_est"] == 29.8 and rep["grams_agree"]
    twin = load_twin("zenscreen")
    assert rep["twin_name"] == twin.name and rep["placeholder_twin"] == ("PLACEHOLDER" in twin.name.upper())
    # cached next to the STL, and served from there the second time
    cached = stl.parent / f"{DESIGN}_print.json"
    assert cached.is_file()
    assert client.get(f"/designs/{DESIGN}/print").json() == rep


def test_design_placed_stl_and_3mf(client, tmp_path):
    passed_design(tmp_path)
    r = client.get(f"/designs/{DESIGN}/print.stl")
    assert r.status_code == 200
    assert f'filename="{DESIGN}_print.stl"' in r.headers["content-disposition"]
    path = tmp_path / "placed.stl"
    path.write_bytes(r.content)
    placed = trimesh.load(str(path))
    assert placed.bounds[0][2] == pytest.approx(0) and placed.bounds[:, :2].mean(axis=0) == pytest.approx([0, 0])

    rep = client.get(f"/designs/{DESIGN}/print").json()
    three = client.get(f"/designs/{DESIGN}/print.3mf")
    if rep["three_mf"]:
        assert three.status_code == 200 and f'filename="{DESIGN}_print.3mf"' in three.headers["content-disposition"]
    else:
        # this machine's trimesh can't write 3MF: a 404 that says why
        assert three.status_code == 404 and three.json()["detail"] == rep["three_mf_note"]
        assert rep["three_mf_note"].startswith("3MF not written")


def test_a_design_without_an_stl_is_404(client):
    for suffix in ("print", "print.stl", "print.3mf"):
        r = client.get(f"/designs/run_0123abcd-d09i0/{suffix}")
        assert r.status_code == 404
        assert r.json()["detail"] == "no STL for this design: only passed designs have meshes"


def test_review_print_routes(client, tmp_path):
    review_id = "review_0000beef"
    folder = review.review_dir()
    folder.mkdir(parents=True, exist_ok=True)
    trimesh.creation.box((50, 40, 10)).export(str(folder / f"{review_id}.stl"))
    (folder / f"{review_id}.json").write_text(json.dumps({
        "review_id": review_id, "twin_id": "zenscreen", "sheet": SHEET, "final": {"grams": 24.8},
    }), encoding="utf-8")
    rep = client.get(f"/reviews/{review_id}/print").json()
    assert rep["design_id"] == review_id and rep["print_ready"]
    assert rep["sheet_from"] == f"review {review_id}" and rep["grams_est"] == 24.8 and rep["grams_agree"]
    assert rep["twin_name"] == load_twin("zenscreen").name
    r = client.get(f"/reviews/{review_id}/print.stl")
    assert r.status_code == 200 and f'filename="{review_id}_print.stl"' in r.headers["content-disposition"]
    # the review's own files still come from /reviews/{id}/{kind}
    assert client.get(f"/reviews/{review_id}/json").json()["twin_id"] == "zenscreen"
    assert client.get(f"/reviews/{review_id}/stl").status_code == 200

    missing = client.get("/reviews/review_00000000/print")
    assert missing.status_code == 404 and "no STL for this review" in missing.json()["detail"]
    assert client.get("/reviews/nope/print.stl").status_code == 404


def test_an_older_review_without_its_sheet_uses_the_default_limits(client):
    review_id = "review_0000cafe"
    folder = review.review_dir()
    folder.mkdir(parents=True, exist_ok=True)
    trimesh.creation.box((50, 40, 10)).export(str(folder / f"{review_id}.stl"))
    (folder / f"{review_id}.json").write_text(json.dumps({"review_id": review_id}), encoding="utf-8")
    rep = client.get(f"/reviews/{review_id}/print").json()
    assert rep["limits_from"] == "defaults" and rep["sheet_from"] is None
    assert rep["twin_name"] is None and rep["placeholder_twin"] is None
