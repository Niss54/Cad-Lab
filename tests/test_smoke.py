import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("smoke", ROOT / "scripts" / "smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
Fail = smoke.Fail


def test_each_api_line_passes_on_a_good_answer_and_fails_on_a_bad_one():
    assert smoke.llm_line({"status": "ok"}) == "llama-server /health ok"
    with pytest.raises(Fail, match="loading"):
        smoke.llm_line({"status": "loading model"})
    assert smoke.status_line({"live_run": None, "replay": False, "review": None}) == \
        "/status: live run none, replay False, review none"
    with pytest.raises(Fail, match="no \\['replay'\\]"):
        smoke.status_line({"live_run": None})
    twins = [{"id": "gx10", "accuracy": "measured"}, {"id": "zenscreen", "accuracy": "estimated"}]
    assert smoke.twins_line(twins) == "/twins: gx10 measured, zenscreen estimated"
    with pytest.raises(Fail, match="no accuracy for \\['zenscreen'\\]"):
        smoke.twins_line([{"id": "zenscreen"}])
    assert smoke.results_line({"empty": False, "commit": "4bac0b4", "figures": [{}, {}]}) == \
        "/results: commit 4bac0b4, 2 figures"
    with pytest.raises(Fail, match="no figures"):
        smoke.results_line({"empty": False, "commit": "4bac0b4", "figures": []})
    with pytest.raises(Fail, match="no commit"):
        smoke.results_line({"empty": True})
    assert smoke.tasks_line([{"name": "06_gx10_tray", "device_id": "gx10"}]) == "/tasks: 1 fit tasks"
    with pytest.raises(Fail):
        smoke.tasks_line([])


def test_the_ui_line_compares_the_served_bundle_with_the_build():
    built = '<script type="module" src="/assets/index-DiLvZ4kE.js"></script><link href="/assets/index-Ab12.css">'
    assert smoke.bundle_names(built) == ["assets/index-Ab12.css", "assets/index-DiLvZ4kE.js"]
    assert smoke.ui_line(built, built) == "GET /: index-Ab12.css, index-DiLvZ4kE.js"
    with pytest.raises(Fail, match="restart the api session"):
        smoke.ui_line(built.replace("DiLvZ4kE", "OldBuild"), built)
    with pytest.raises(Fail, match="build the UI first"):
        smoke.ui_line(built, "<html></html>")


def test_the_git_line_needs_both_commits_and_them_equal():
    assert smoke.git_line("a" * 40, "a" * 40) == "commit aaaaaaa == origin/main"
    with pytest.raises(Fail, match="at bbbbbbb, origin/main is at aaaaaaa"):
        smoke.git_line("b" * 40, "a" * 40)
    with pytest.raises(Fail, match="couldn't read"):
        smoke.git_line("a" * 40, "")


def _fixture(tmp_path: Path, winners: list[str]) -> Path:
    events = [{"type": "spec_ready", "sheet": {"device_id": "zenscreen", "part_type": "stand"}},
              {"type": "run_done", "winners": winners}]
    path = tmp_path / "demo_run.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    return path


def test_the_print_check_uses_the_winner_the_committed_print_bundle_was_made_for(tmp_path):
    fixture = _fixture(tmp_path, ["run_x-d03i0", "run_x-d00i0"])
    assert smoke.fixture_winner(fixture) == ("run_x-d03i0", "zenscreen", "stand")
    printed = tmp_path / "print" / "stand"
    printed.mkdir(parents=True)
    (printed / "print_report.json").write_text(json.dumps({"design_id": "run_x-d00i0"}), encoding="utf-8")
    assert smoke.fixture_winner(fixture, tmp_path / "print")[0] == "run_x-d00i0"
    with pytest.raises(Fail, match="no run_done with a winner"):
        smoke.fixture_winner(_fixture(tmp_path, []))
    # the fit task for that device and part type sets the bed and overhang limits
    assert smoke.task_for("zenscreen", "stand", ROOT / "eval" / "fit_tasks") == "01_zenscreen_stand"
    assert smoke.task_for("toaster", "stand", ROOT / "eval" / "fit_tasks") is None


def test_the_print_line_needs_print_ready_and_the_twins_note():
    from twins.accuracy import CHECK_BEFORE_PRINTING

    report = {"print_ready": True, "grams": 90.4, "twin_accuracy": "estimated", "reasons": []}
    assert smoke.print_line(report, CHECK_BEFORE_PRINTING + "\n\n# Print") == \
        "print_ready true, 90.4 g, twin estimated, note: CHECK BEFORE PRINTING"
    with pytest.raises(Fail, match="CHECK BEFORE PRINTING note"):
        smoke.print_line(report, "# Print")
    assert smoke.print_line({**report, "twin_accuracy": "measured"}, "# Print") == "print_ready true, 90.4 g, twin measured"
    with pytest.raises(Fail, match="print_ready is false: overhang"):
        smoke.print_line({**report, "print_ready": False, "reasons": ["overhang"]}, "")


def test_run_all_prints_one_line_each_and_fails_if_any_fails():
    lines = []

    def boom() -> str:
        raise Fail("no answer")

    def crash() -> str:
        raise ConnectionRefusedError("[Errno 111] refused")

    assert smoke.run_all([("a", lambda: "fine")], out=lines.append) == 0
    assert lines[0].startswith("PASS  a: fine (") and lines[-1].startswith("smoke: 1/1 passed")
    lines.clear()
    assert smoke.run_all([("a", lambda: "fine"), ("b", boom), ("c", crash)], out=lines.append) == 1
    assert lines[1] == "FAIL  b: no answer" and lines[2] == "FAIL  c: ConnectionRefusedError: [Errno 111] refused"
    assert lines[-1].startswith("smoke: 1/3 passed")
