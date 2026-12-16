import importlib.util
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from api import replay, store

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = {
    "id": "zenscreen", "name": "ASUS ZenScreen 15.6in PLACEHOLDER (round numbers, not measured)", "mass_g": None,
    "body": [{"shape": "box", "size": [360, 10, 225], "at": [0, 0, 112.5]}], "ports": [], "support_face": "-Z",
}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


facts_mod = load("demo_facts")
check_mod = load("replay_check")


def passed(design_id: str, grams: float | None, t: float):
    return SimpleNamespace(type="candidate_passed", design_id=design_id, t=t, report=SimpleNamespace(grams_est=grams))


def test_the_winner_has_the_fewest_grams_and_a_tie_goes_to_the_first_pass():
    events = [passed("a", 55.66, 106.0), passed("b", 47.53, 249.6), passed("c", 47.54, 120.0), SimpleNamespace(type="telemetry", t=1)]
    # 47.53 and 47.54 are the same to 0.1 g, so the earlier pass wins
    assert facts_mod.pick_winner(events) == {"design_id": "c", "grams_est": 47.54, "t": 120.0}
    assert facts_mod.pick_winner([passed("x", None, 1.0), passed("y", 90.0, 5.0)])["design_id"] == "y"
    assert facts_mod.pick_winner([SimpleNamespace(type="run_done", t=3)]) is None


def facts(**kw) -> dict:
    return {
        "run_id": "run_7e1837f9", "started_at_utc": "2026-10-11T03:53:33+00:00", "started_local": "2026-10-10 20:53:33 PDT",
        "commit": "d0869e6", "commit_basis": "HEAD of ~/caliper-api when the run started (git reflog)", "device_id": "zenscreen",
        "twin_name": PLACEHOLDER["name"], "twin_size_whd_mm": "360x225x10", "twin_basis": "the twin file",
        "placeholder": True, "designers": 16, "winners": 7, "finished": True, "first_green_s": 101.9,
        "first_green_design": "run_7e1837f9-d11i0", "total_s": 379.9, "tok_per_s_generating": 151.2, "tok_per_s_mean": 146.0,
        "winner": {"design_id": "run_7e1837f9-d03i2", "grams_est": 47.53, "t": 249.6}, **kw,
    }


def test_readme_names_the_run_its_commit_and_the_placeholder_twin():
    text = facts_mod.readme(facts())
    assert "run_7e1837f9, recorded on the GX10 at 2026-10-10 20:53:33 PDT" in text
    assert "commit d0869e6" in text and 'placeholder twin "ASUS ZenScreen 15.6in PLACEHOLDER' in text
    assert '", 360x225x10 mm (W x H x D).' in text
    assert "To be replaced by the real MB169CK demo recording." in text
    assert "16 designers, 7 winners, first green at 101.9 s, 379.9 s in all" in text
    real = facts_mod.readme(facts(twin_name="ASUS ZenScreen MB169CK", twin_size_whd_mm="360x226x12", placeholder=False))
    assert "To be replaced" not in real and ', twin "ASUS ZenScreen MB169CK", 360x226x12 mm' in real


ESTIMATED = "ASUS ZenScreen MB169CK (spec size; USB-C position estimated, not measured)"


def test_a_twin_that_is_not_measured_is_refused_without_its_own_flag():
    estimated = facts(placeholder=False, twin_name=ESTIMATED, twin_accuracy="estimated", twin_size_whd_mm="360x226x12")
    code, why = facts_mod.refusal(estimated, False, False)
    assert code == facts_mod.ESTIMATED_EXIT and "--allow-estimated" in why and "estimated, not measured" in why
    # the placeholder flag doesn't cover an estimated twin, and the other way round
    assert facts_mod.refusal(estimated, True, False)[0] == facts_mod.ESTIMATED_EXIT
    assert facts_mod.refusal(estimated, False, True) is None
    assert facts_mod.refusal(facts(), False, True)[0] == facts_mod.PLACEHOLDER_EXIT
    assert facts_mod.refusal(facts(), True, False) is None
    measured = facts(placeholder=False, twin_name="ASUS ZenScreen MB169CK", twin_accuracy="measured")
    assert facts_mod.refusal(measured, False, False) is None
    # facts written before the field existed are read by their name
    assert facts_mod.accuracy(facts(placeholder=False, twin_name=ESTIMATED)) == "estimated"
    assert facts_mod.accuracy(facts()) == "placeholder" and facts_mod.accuracy(facts(placeholder=False, twin_name=None)) == "placeholder"


def test_an_estimated_run_says_so_in_the_readme_and_the_summary(tmp_path):
    from twins.accuracy import CHECK_BEFORE_PRINTING

    estimated = facts(placeholder=False, twin_name=ESTIMATED, twin_accuracy="estimated", twin_size_whd_mm="360x226x12")
    text = facts_mod.readme(estimated)
    assert 'estimated twin "ASUS ZenScreen MB169CK (spec size; USB-C position estimated, not measured)", 360x226x12 mm' in text
    assert "Twin accuracy: estimated (USB-C position estimated, not measured)." in text
    assert "To be replaced by a recording made after the port is measured." in text and "MB169CK demo recording" not in text
    assert "Twin accuracy: measured." in facts_mod.readme(facts(placeholder=False, twin_name="ASUS ZenScreen MB169CK"))
    (tmp_path / "facts.json").write_text(json.dumps(estimated), encoding="utf-8")
    said = facts_mod.summary(tmp_path, 0)
    assert "  twin accuracy: estimated (USB-C position estimated, not measured)" in said
    assert said.splitlines()[-1] == CHECK_BEFORE_PRINTING and "DO NOT PRINT" not in said
    (tmp_path / "facts.json").write_text(json.dumps(facts()), encoding="utf-8")
    assert "  twin accuracy: placeholder" in facts_mod.summary(tmp_path, 0)


def test_twin_size_is_width_height_thickness():
    assert facts_mod.twin_size(PLACEHOLDER) == "360x225x10"


def test_summary_ends_with_do_not_print_for_a_placeholder_twin(tmp_path):
    (tmp_path / "facts.json").write_text(json.dumps(facts()), encoding="utf-8")
    bundle = tmp_path / "print" / "run_7e1837f9-d03i2"
    bundle.mkdir(parents=True)
    (bundle / "print_report.json").write_text(json.dumps({"grams": 47.6, "print_ready": True, "reasons": []}), encoding="utf-8")
    text = facts_mod.summary(tmp_path, 0)
    assert "time to first green: 101.9 s (run_7e1837f9-d11i0)" in text
    assert "winners: 7 of 16 designers" in text and "total: 379.9 s" in text
    assert "Qwen tokens/s: 151 while generating, 146 mean" in text
    assert "winning design: run_7e1837f9-d03i2, 47.6 g PLA solid" in text and "print-ready: yes" in text
    assert "replay check: OK" in text
    assert text.splitlines()[-1] == "DO NOT PRINT: made for a placeholder device twin, not the real screen."
    (tmp_path / "facts.json").write_text(json.dumps(facts(placeholder=False, twin_name="ASUS ZenScreen MB169CK")), encoding="utf-8")
    assert "DO NOT PRINT" not in facts_mod.summary(tmp_path, 1) and "replay check: FAILED" in facts_mod.summary(tmp_path, 1)


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_head_at_reads_the_checkouts_reflog(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q"], check=True)
    (repo / "a.txt").write_text("a")
    subprocess.run([*git, "add", "a.txt"], check=True)
    subprocess.run([*git, "commit", "-qm", "one"], check=True)
    sha = subprocess.run([*git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    monkeypatch.setenv("CALIPER_CHECKOUT", str(repo))
    assert facts_mod.head_at(datetime.now(UTC) + timedelta(seconds=5)) == sha
    assert facts_mod.head_at(datetime(2020, 1, 1, tzinfo=UTC)) is None


def test_the_twin_a_run_used_is_the_file_if_it_did_not_change_since(tmp_path, monkeypatch):
    import twins.models

    monkeypatch.setattr(twins.models, "LIBRARY", tmp_path)
    (tmp_path / "zenscreen.json").write_text(json.dumps(PLACEHOLDER), encoding="utf-8")
    later = datetime.now(UTC) + timedelta(minutes=1)
    twin, basis = facts_mod.twin_at_run("zenscreen", later, None)
    assert twin["name"] == PLACEHOLDER["name"] and basis.startswith("the twin file, unchanged")
    # the file changed after the run and there's no commit to look in: unknown, never guessed
    twin, basis = facts_mod.twin_at_run("zenscreen", later - timedelta(days=1), None)
    assert twin is None and basis.startswith("unknown")


def test_replay_and_assets_can_point_at_an_export(tmp_path, monkeypatch):
    monkeypatch.delenv("REPLAY_FIXTURE", raising=False)
    assert replay.fixture_path().parent == ROOT / "fixtures"
    monkeypatch.setenv("REPLAY_FIXTURE", str(tmp_path / "demo_run.jsonl"))
    assert replay.fixture_path() == tmp_path / "demo_run.jsonl"

    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "run_7e1837f9-d03i2.stl").write_text("solid x\nendsolid x\n")
    monkeypatch.setenv("DEMO_ASSETS_DIR", str(assets))
    # a replayed id carries the replay run's prefix; the asset has the recorded id
    assert store.find_stl("run_0000beef-run_7e1837f9-d03i2") == assets / "run_7e1837f9-d03i2.stl"


def test_replay_check_compares_the_socket_with_the_recording(tmp_path):
    lines = [
        {"type": "spec_ready", "t": 0.1, "sheet": {"device_id": "zenscreen"}},
        {"type": "designer_started", "t": 0.2}, {"type": "designer_started", "t": 0.2},
        {"type": "telemetry", "t": 0.5, "tok_per_s": 120.0, "checks_per_s": 30.0},
        {"type": "telemetry", "t": 1.0, "tok_per_s": 0.0, "checks_per_s": 30.0},
        {"type": "candidate_passed", "t": 2.0},
        {"type": "run_done", "t": 3.0, "winners": ["r-d00i0"]},
    ]
    fixture = tmp_path / "demo_run.jsonl"
    fixture.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    want = check_mod.recorded(fixture)
    assert want == {"events": 7, "designers": 2, "passed": 1, "winners": ["r-d00i0"], "seconds": 3.0,
                    "device_id": "zenscreen", "telemetry": 2, "both_busy_pct": 50.0}
    got = check_mod.received(lines[1:3] + lines[5:])
    assert got == {"designers": 2, "passed": 1, "winners": ["r-d00i0"], "telemetry": 0}


@pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash")
@pytest.mark.parametrize("script", ["finalize_demo.sh", "demo_ready.sh"])
def test_the_shell_scripts_parse(script):
    assert subprocess.run(["bash", "-n", str(ROOT / "scripts" / script)]).returncode == 0


@pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash")
def test_finalize_needs_a_run_id():
    done = subprocess.run(["bash", str(ROOT / "scripts" / "finalize_demo.sh")], capture_output=True, text=True)
    assert done.returncode == 2 and "usage: bash scripts/finalize_demo.sh <run_id>" in done.stdout
