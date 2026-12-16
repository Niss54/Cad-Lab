import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def script(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("any_prompt_test", ROOT / "scripts" / "any_prompt_test.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUT", tmp_path)
    monkeypatch.setattr(module, "ROWS", tmp_path / "any_prompt.jsonl")
    return module


def row(id: str, kind: str, expect: str, outcome: str, attempt: int = 1, **over) -> dict:
    base = {
        "id": id, "kind": kind, "expect": expect, "request": f"request {id}", "device_id": None, "attempt": attempt,
        "commit": "abc1234", "n_designers": 4, "max_iters": 3, "time_budget_s": 180, "k": 64, "spec": None,
        "question": None, "missing_info": [], "outcome": outcome, "reason": "", "first_pass_s": None, "grams": None,
        "winners": 0, "seconds": 12.3, "lineages": [], "png": None,
    }
    return {**base, **over}


def test_the_test_list_is_well_formed():
    doc = json.loads((ROOT / "eval" / "any_prompt_tests.json").read_text(encoding="utf-8"))
    tests = doc["tests"]
    ids = [t["id"] for t in tests]
    assert len(ids) == len(set(ids)) and len(ids) >= 25
    assert {t["kind"] for t in tests} == {"device", "freestanding", "edge"}
    assert {t["expect"] for t in tests} <= {"design", "question", "fail", "either"}
    assert doc["settings"] == {"n_designers": 4, "max_iters": 3, "time_budget_s": 180, "k": 64}
    # a picked device is always one of the library's
    assert {t["device_id"] for t in tests} <= {None, "zenscreen", "gx10"}


def test_report_counts_only_what_the_rows_say(script):
    cup = {"clear": True, "device_kind": "none", "part": "A cup", "device_id": None, "device_name": None,
           "device_width": None, "device_height": None, "device_thickness": None}
    phone = {**cup, "device_kind": "new", "part": "A phone stand", "device_name": "phone",
             "device_width": {"value": 71, "unit": "mm"}}
    rows = [
        row("f1", "freestanding", "design", "passed", spec=cup, first_pass_s=21.4, grams=30.25, winners=2, png="png/f1.png",
            size_mm=[69.0, 69.0, 66.5]),
        row("f2", "freestanding", "design", "failed", spec=cup, reason="closest design fails printable: 30% overhang",
            lineages=[{"designer_id": 0, "hint": "tall cup", "status": "dead", "reason": "3 iterations without passing",
                       "first_failure": "printable"}]),
        row("d1", "device", "question", "question", spec=phone, question="What is the phone's thickness in mm?"),
        row("d2", "device", "design", "failed", device_id="gx10", reason="closest design fails supported: 2%"),
        # the second attempt is the one that counts
        row("d2", "device", "design", "passed", attempt=2, device_id="gx10", first_pass_s=50, grams=80, winners=1),
    ]
    script.ROWS.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    tests = [{"id": i} for i in ("d1", "d2", "f1", "f2", "x1")]
    text = script.report(tests)
    # d2 passed only on its retry, and the sentence says so
    assert "2 device prompts: 1 of the 1 that ran passed every check (0 on the first run), 1 was answered with a question" in text
    assert "(1 were run more than once: the ones that failed got one retry, and RESULTS.md lists the rest)" in text
    assert "2 freestanding prompts: 1 of the 2 that ran passed every check" in text
    assert "| Device prompts | 2 | 1 | 1 | 0 | 1 | 2 of 2 |" in text
    assert "| Freestanding prompts | 2 | 2 | 1 | 1 | 0 | 1 of 2 |" in text
    assert "Run a second time after failing once (the table shows the second run): d2." in text
    assert "Not run yet: x1." in text
    assert "asked: What is the phone's thickness in mm?" in text
    assert "new device: phone (width 71 mm, height not given, thickness not given)" in text
    assert "picked device: gx10" in text
    assert "**f2** (request f2): closest design fails printable: 30% overhang" in text
    assert "design (not met)" in text and "![f1](png/f1.png)" in text
    # the measured size is next to the request, because no check compares the two
    assert "| 30.2 | 69 x 69 x 66.5 | 12 |" in text and "No check looks for the features" in text


def test_a_run_repeated_after_a_change_is_listed_with_its_reason(script):
    rows = [
        row("f1", "freestanding", "design", "passed"),
        row("f1", "freestanding", "design", "passed", attempt=2, why_again="sizes fixed"),
        row("d2", "device", "design", "failed"),
        row("d2", "device", "design", "passed", attempt=2, why_again=""),
    ]
    script.ROWS.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    text = script.report([{"id": "f1"}, {"id": "d2"}])
    assert "Run a second time after failing once (the table shows the second run): d2." in text
    assert "Run again after a change (sizes fixed; the table shows the last run): f1." in text


def test_results_line_with_no_rows(script):
    assert script.results_line({}) == "No requests have been run yet."


def test_the_results_sentence_is_copied_into_the_docs_between_their_markers(script, tmp_path, monkeypatch):
    monkeypatch.setattr(script, "ROOT", tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text("a <!-- any-prompt:line -->old<!-- /any-prompt:line --> b\n", encoding="utf-8")
    (tmp_path / "docs" / "DEMO_CHECKLIST.md").write_text("no marker here\n", encoding="utf-8")
    assert script.sync_docs("3 of 4 passed.") == ["README.md"]
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == (
        "a <!-- any-prompt:line -->3 of 4 passed.<!-- /any-prompt:line --> b\n"
    )
    # a second time changes nothing
    assert script.sync_docs("3 of 4 passed.") == []


def test_both_docs_mark_a_place_for_the_results_sentence():
    for name in ("README.md", "docs/DEMO_CHECKLIST.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert text.count("<!-- any-prompt:line -->") == 1 and text.count("<!-- /any-prompt:line -->") == 1


def test_a_pass_on_a_request_that_cannot_be_printed_is_called_out(script):
    rows = [
        row("x6", "edge", "fail", "failed", reason="closest design fails bed_fit"),
        row("x6", "edge", "fail", "passed", attempt=2, why_again="a prompt change", size_mm=[45.2, 45.2, 59.8]),
        row("f1", "freestanding", "design", "passed"),
    ]
    script.ROWS.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    text = script.report([{"id": "x6"}, {"id": "f1"}])
    assert "1 of those passes is not what was asked (x6: a size that can't be printed was left out of the part)" in text
    assert "## Passed, but not what was asked" in text and "the passing part measures 45.2 x 45.2 x 59.8 mm" in text
