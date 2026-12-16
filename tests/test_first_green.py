import importlib.util
import json
from pathlib import Path
from statistics import mean

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "sample_events.jsonl"


@pytest.fixture(scope="module")
def first_green():
    spec = importlib.util.spec_from_file_location("first_green", ROOT / "scripts" / "first_green.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sample_run_numbers(first_green):
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    s = first_green.summarize(lines)
    # the sample's first candidate_passed is d03r0 at 13.4 s; run_done at 39.6 s with three winners
    assert (s["first_green_s"], s["first_green_design"], s["winners"], s["total_s"]) == (13.4, "d03r0", 3, 39.6)
    assert s["designers"] == 16 and s["finished"] and s["bad_lines"] == 0
    tok = [json.loads(x)["tok_per_s"] for x in lines if '"type":"telemetry"' in x]
    assert s["tok_per_s_mean"] == pytest.approx(mean(tok))
    assert s["tok_per_s_generating"] == pytest.approx(mean([x for x in tok if x > 0]))
    assert s["tok_per_s_peak"] == max(tok)


def test_reads_a_live_runs_log_by_id(first_green, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path))
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "run_0000beef.jsonl").write_text(SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    assert first_green.main(["run_0000beef"]) == 0
    out = capsys.readouterr().out
    assert "first green: 13.4 s (d03r0)" in out and "winners: 3" in out and "total: 39.6 s" in out


def test_unfinished_run_without_a_pass(first_green, tmp_path, capsys):
    started = [x for x in SAMPLE.read_text(encoding="utf-8").splitlines() if '"designer_started"' in x][:2]
    path = tmp_path / "early.jsonl"
    path.write_text("\n".join(started) + "\nnot json\n", encoding="utf-8")
    assert first_green.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "NOT finished yet" in out and "first green: none" in out and "1 lines didn't parse" in out
