import importlib.util
import json
from pathlib import Path

import pytest

from checks.pool import make_pool
from search.fitness import HARD_CHECKS

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("review_batch", ROOT / "scripts" / "review_batch.py")
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)

SHEET = {
    "part_type": "stand", "device_id": "gx10", "orientation": {"tilt_deg": None, "face_up": "+Z"}, "open_ports": [],
    "must_be_stable": True, "objective": "min_material", "notes": "", "max_overhang_frac": 1.0,
}


def plate(size: float, device_z: float) -> dict:
    # a square plate $t thick (top at z = $t) under the gx10, whose bottom face sits at device_z
    return {
        "strategy": "plate",
        "params": [{"name": "t", "min": 4, "max": 6, "default": 5, "unit": "mm"}],
        "device_pose": {"at": [0, 0, device_z], "rotate_deg": [0, 0, 0]},
        "ops": [{"op": "box", "id": "plate", "size": [size, size, "$t"], "at": [0, 0, "$t / 2"], "centered": True}],
        "output": "plate",
    }


def item(template: dict, sheet: dict = SHEET, device_id: str = "gx10") -> dict:
    return {"input_id": "x", "task": "t", "device_id": device_id, "placeholder_twin": False, "sheet": sheet,
            "template": template, "sources": []}


@pytest.fixture(scope="module")
def pool():
    p = make_pool(2)
    yield p
    p.shutdown(wait=True)


def test_a_floating_design_is_seated_to_a_pass_without_any_llm(pool):
    # the device floats 3 mm over the plate at every t, since its pose follows $t
    row = batch.review_one(item(plate(200, "$t + 3")), pool, k=8)
    assert row["first_failure_before"] == "supported" and row["result"] == "passes" and row["qwen_calls"] == 0
    assert (row["checks_before"], row["checks_after"]) == (HARD_CHECKS.index("supported"), len(HARD_CHECKS))
    assert row["mode"] == "deterministic"
    assert row["rounds"][0]["kept"] == "seat" and row["rounds"][0]["verdict"] == "proven_fix"
    assert row["chain"].endswith("round 1: proven_fix (seat)") and row["seconds"] > 0


def test_a_design_with_no_deterministic_fix_is_no_gain(pool):
    # 300 mm wide: too big for the 220 mm bed whatever t is, and neither the seat nor a range move can help
    row = batch.review_one(item(plate(300, 5)), pool, k=8)
    assert row["first_failure_before"] == "bed_fit" and row["result"] == "no_gain"
    assert row["checks_before"] == row["checks_after"] == 1 and row["rounds"][0]["kept"] is None
    assert row["violation_before"] == row["violation_after"]


def test_a_design_that_does_not_validate_is_an_error_row(pool):
    row = batch.review_one(item({"strategy": "nothing"}), pool, k=8)
    assert row["result"] == "error" and "ValidationError" in row["error"]


def _events(path: Path, run_id: str, templates: dict, passed0: set, sheet: dict = SHEET) -> None:
    events = [{"type": "spec_ready", "run_id": run_id, "sheet": sheet}]
    for d, t in templates.items():
        events.append({"type": "template_ready", "run_id": run_id, "designer_id": d, "template": t})
        if d in passed0:
            events.append({"type": "candidate_passed", "run_id": run_id, "designer_id": d, "design_id": f"{run_id}-d{d:02d}i0"})
        else:
            events.append({"type": "repair_started", "run_id": run_id, "designer_id": d, "attempt": 1, "summary": "0/9 passed"})
            # a later template from the same designer is a repair, not iteration 0
            events.append({"type": "template_ready", "run_id": run_id, "designer_id": d, "template": plate(1, 1)})
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")


def test_collect_keeps_only_failed_iteration_0_templates_once_each(tmp_path):
    api = tmp_path / "runs"
    api.mkdir()
    floating, big, fine = plate(200, 8), plate(300, 5), plate(200, 5)
    _events(api / "run_a.jsonl", "run_a", {0: floating, 1: fine}, passed0={1})
    # the same failed design from another run counts once, with both sources
    _events(api / "run_b.jsonl", "run_b", {0: floating, 2: big}, passed0=set())
    # a device with no twin is dropped
    _events(api / "run_c.jsonl", "run_c", {0: big}, passed0=set(), sheet={**SHEET, "device_id": "toaster"})
    e1 = tmp_path / "e1"
    e1.mkdir()
    (e1 / "06_gx10_tray_s0_grammar.json").write_text(json.dumps(big), encoding="utf-8")
    (e1 / "06_gx10_tray_s1_grammar.json").write_text(json.dumps(fine), encoding="utf-8")
    runs = tmp_path / "runs.jsonl"
    runs.write_text("\n".join(json.dumps(r) for r in [
        {"experiment": "E1", "condition": "grammar", "task": "06_gx10_tray", "seed": 0, "solved": False, "fail_tag": "bed"},
        {"experiment": "E1", "condition": "grammar", "task": "06_gx10_tray", "seed": 1, "solved": True},
        {"experiment": "E1", "condition": "freeform", "task": "06_gx10_tray", "seed": 0, "solved": False},
    ]) + "\n", encoding="utf-8")

    inputs, stats = batch.collect(e1, runs, api)
    assert stats == {"found": 5, "inputs": 3, "duplicates": 1, "dropped": {"no twin for toaster": 1}}
    by_template = {json.dumps(i["template"], sort_keys=True): i for i in inputs}
    twice = by_template[json.dumps(floating, sort_keys=True)]
    assert [s["run_id"] for s in twice["sources"]] == ["run_a", "run_b"] and twice["template"] == floating
    # the E1 design keeps its task's own sheet; the live one keeps its run's
    kinds = sorted((i["sources"][0]["kind"], i["task"]) for i in inputs)
    assert kinds == [("API live run", "live gx10 stand"), ("API live run", "live gx10 stand"), ("E1 grammar", "06_gx10_tray")]
    assert all(not i["placeholder_twin"] for i in inputs)


def test_summarize_counts_rates_by_check_from_the_rows():
    def row(first: str, result: str, after: str = "passed", secs: float = 2.0) -> dict:
        return {"input_id": first + result, "task": "t", "placeholder_twin": False, "result": result,
                "first_failure_before": first, "first_failure_after": after, "reason_after": "contact 0 mm2 = 0.0%",
                "rounds": [{"kept": "seat" if result == "passes" else None}], "chain": "c", "seconds": secs,
                "started_at": "2026-10-11T01:40:00", "commit": "abc", "pool_workers": 4, "evals_running": True}

    rows = [row("supported", "passes"), row("collision", "passes"), row("supported", "no_gain", "supported"),
            row("bed_fit", "no_gain", "bed_fit"), row("valid_solid", "passes_as_is", secs=1.0)]
    text = batch.summarize(rows)
    assert "**Fixed to a full pass: 2/4 = 50%" in text and "Deterministic: no LLM" in text
    assert "| supported | 2 | 1/2 = 50%" in text and "| other | 1 | 0/1 = 0% | 0 | 1 |" in text
    assert "1 more pass as they are" in text and "5 of 5 ran while an eval queue was running" in text
    assert "Median seconds per review: 2.0" in text and "Fixes kept, per round: seat 2." in text
    assert "- supported (1): contact N mmN = N%" in text


def boxes_apart() -> dict:
    # two 60 x 60 boxes 4 mm apart along X, the device floating well above them
    return {
        "strategy": "two boxes",
        "params": [{"name": "h", "min": 9, "max": 11, "default": 10, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 100], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "a", "size": [60, 60, "$h"], "at": [-32, 0, "$h / 2"], "centered": True},
            {"op": "box", "id": "b", "size": [60, 60, "$h"], "at": [32, 0, "$h / 2"], "centered": True},
            {"op": "union", "id": "both", "a": "a", "b": "b"},
        ],
        "output": "both",
    }


def test_r1v3_turns_a_device_to_the_asked_tilt(pool):
    half_ramp = json.loads((ROOT / "tests" / "data" / "pose_half_ramp.json").read_text(encoding="utf-8"))
    sheet = {**SHEET, "orientation": {"tilt_deg": 70, "face_up": "+Z"}, "must_be_stable": False}
    without = batch.review_one(item(half_ramp, sheet), pool, k=8, bridge=True)
    assert without["first_failure_before"] == "orientation" and without["result"] == "no_gain"
    row = batch.review_one(item(half_ramp, sheet), pool, k=8, pose=True)
    assert row["fixes"] == "pose+seat+bridge+sweep" and row["result"] in ("improved", "passes")
    assert row["rounds"][0]["kept"] == "pose" and "turn about X from 0 to -20 deg" in row["rounds"][0]["pose_note"]
    assert row["first_failure_after"] != "orientation"


def test_r1v2_bridges_then_seats_a_design_in_two_pieces(pool):
    without = batch.review_one(item(boxes_apart()), pool, k=8)
    assert without["first_failure_before"] == "valid_solid" and without["result"] == "no_gain"
    row = batch.review_one(item(boxes_apart()), pool, k=8, bridge=True)
    assert row["fixes"] == "seat+bridge+sweep" and row["result"] == "passes"
    assert [r["kept"] for r in row["rounds"]] == ["bridge", "seat"]
    assert row["rounds"][0]["bridge_note"].startswith("2 pieces; the closest two are 4.0 mm apart")


def test_summarize_puts_r1_and_r1v2_side_by_side():
    def row(first: str, result: str) -> dict:
        return {"input_id": first, "task": "t", "placeholder_twin": False, "result": result, "first_failure_before": first,
                "first_failure_after": "passed" if result == "passes" else first, "reason_after": "", "rounds": [],
                "chain": "c", "seconds": 1.0, "started_at": "2026-10-11T02:30:00", "commit": "abc", "pool_workers": 4}

    old = [row("valid_solid", "no_gain"), row("supported", "passes")]
    new = [row("valid_solid", "passes"), row("supported", "passes")]
    text = batch.summarize(old, rows_v2=new)
    assert "Fixed to a full pass: R1 (seat + sweep) 1/2 = 50%" in text and "R1v2 (seat + bridge + sweep) 2/2 = 100%" in text
    assert "| valid_solid | 1 | 0/1 = 0% | 1/1 = 100% |" in text
    assert "## R1: seat + sweep" in text and "## R1v2: seat + bridge + sweep" in text


def test_summarize_puts_every_set_side_by_side_with_sources_qwen_calls_and_dirty_commits():
    def row(first: str, result: str, kept: list[str], commit: str = "abc", fixes: str | None = None, qwen: int = 0) -> dict:
        r = {"input_id": first + result + commit, "task": "t", "placeholder_twin": False, "result": result,
             "first_failure_before": first, "first_failure_after": "passed" if result == "passes" else first,
             "reason_after": "", "rounds": [{"kept": k} for k in kept], "chain": "c", "seconds": 1.0,
             "started_at": "2026-10-11T03:00:00", "commit": commit, "pool_workers": 4, "qwen_calls": qwen}
        return {**r, "fixes": fixes} if fixes else r

    r1 = [row("orientation", "no_gain", []), row("supported", "passes", ["seat"])]
    v2 = [row("orientation", "no_gain", [], "def-dirty", "seat+bridge+sweep"), row("supported", "passes", ["seat"], "def-dirty", "seat+bridge+sweep")]
    v3 = [row("orientation", "improved", ["pose"], "ghi", "pose+seat+bridge+sweep"), row("supported", "passes", ["seat"], "ghi", "pose+seat+bridge+sweep")]
    qwen = [row("orientation", "passes", ["pose", "qwen"], "ghi-dirty", "pose+seat+bridge+sweep", qwen=3)]
    text = batch.summarize(r1, qwen, rows_v2=v2, rows_v3=v3)
    assert "| first failing check | designs | R1 fixed | R1v2 fixed | R1v3 fixed | R1 + Qwen fixed |" in text
    assert "| orientation | 1 | 0/1 = 0% | 0/1 = 0% | 0/1 = 0% | 1/1 = 100% |" in text
    assert "| set | designs | pose | qwen | seat | Qwen calls |" in text and "| R1 + Qwen | 1 | 1 | 1 | 0 | 3 |" in text
    assert "R1v2 (def-dirty) and R1 + Qwen (ghi-dirty): those rows ran with local edits" in text
    assert "Reviewed 1 of the 1 designs the exact fixes left failing:" in text and "1 of the 1 passes ended on a fix Qwen made" in text
    # every design reviewed: nothing says the batch stopped; with one left out, it does
    assert "stopped before the rest" not in text
    v3_more = [*v3, row("retained", "no_gain", [], "ghi", "pose+seat+bridge+sweep")]
    partial = batch.summarize(r1, qwen, rows_v2=v2, rows_v3=v3_more)
    assert "Reviewed 1 of the 2 designs the exact fixes left failing (the batch stopped before the rest):" in partial
    assert "## R1v3: pose + seat + bridge + sweep" in text and "## R1 + Qwen: pose + seat + bridge + sweep + Qwen" in text
    assert "None ran while an eval queue was running" in text
