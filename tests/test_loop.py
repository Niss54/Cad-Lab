import asyncio
import inspect
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents import load_prompt
from api.events import RunDoneEvent
from checks.pool import make_pool
from checks.report import CheckReport
from grammar.compile import compile_template
from grammar.patch import RecommendationSet
from grammar.schema import DesignTemplate
from llm.client import LLMError
from search import loop as loop_module
from search.fitness import HARD_CHECKS
from search.hints import HINTS
from search.loop import (
    NO_SET_PARAM,
    _better,
    explain_pieces,
    run_design,
    template_writer,
)
from twins.models import ConstraintSheet, load_twin

ROOT = Path(__file__).resolve().parents[1]
GX10 = load_twin("gx10")
# the twin file has no mass yet; stability needs one
HEAVY_GX10 = GX10.model_copy(update={"mass_g": 1200.0})
# the T's plate overhangs; these tests are about the loop, not printability
SHEET = ConstraintSheet(
    part_type="stand", device_id="gx10", orientation={"tilt_deg": None, "face_up": "+Z"}, open_ports=[],
    must_be_stable=True, objective="min_material", notes="", max_overhang_frac=1.0,
)


def tee(lo: float = 30, hi: float = 100, default: float = 80, plate_z: float = 32.5) -> dict:
    # the device sits on a T (20 mm column, 60 x 150 plate) slid sideways by $shift; it only stays
    # standing while |shift| < 8.47 mm, so with shift in [30, 100] nothing passes until a patch moves it
    return {
        "strategy": "tee",
        "params": [{"name": "shift", "min": lo, "max": hi, "default": default, "unit": "mm"}],
        "device_pose": {"at": ["$shift", 0, 35], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "column", "size": [20, 20, 31], "at": [0, 0, 15.5], "centered": True},
            {"op": "box", "id": "plate", "size": [60, 150, 5], "at": [0, 0, plate_z], "centered": True},
            {"op": "union", "id": "tee", "a": "column", "b": "plate"},
        ],
        "output": "tee",
    }


def recs(*changes: dict) -> dict:
    return {
        "summary": "move the device over the column",
        "recommendations": [
            {"kind": "fix", "issue": "center of mass 25 mm outside the floor contact", "evidence": "check:stable",
             "change": c, "expected": "it stands", "confidence": 0.5}
            for c in changes
        ],
    }


# what the fake ideas call answers, as many as it is asked for
IDEAS = [f"tee shape {c}: a tee built its own way, number {c}" for c in "abcdefghijklmnop"]
NO_GAIN = {"action": "set_param", "name": "shift", "value": 95}
BAD = {"action": "set_param", "name": "nope", "value": 1}
FIX = {"action": "set_range", "name": "shift", "min": -5, "max": 5}


class FakeChat:
    """Stands in for llm.client.chat_json: scripted replies by type (the last one repeats), fixup applied the
    same way, every call remembered."""

    def __init__(self, templates: list, rec_sets: list, sheet=SHEET) -> None:
        self.replies = {"ConstraintSheet": [sheet], "DesignTemplate": templates, "RecommendationSet": rec_sets,
                        "IdeaSet": [IDEAS]}
        self.calls: list[dict] = []

    async def __call__(self, messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
        # the loop's no-set_param ask uses a RecommendationSet subclass; it answers from the same script
        name = "RecommendationSet" if issubclass(model_cls, RecommendationSet) else model_cls.__name__
        self.calls.append({"model": name, "cls": model_cls, "schema": schema, "messages": messages, "images": images,
                           "fixup": fixup})
        queue = self.replies[name]
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if name == "IdeaSet" and isinstance(reply, list):
            # exactly as many as were asked for
            k = int(re.search(r"Write exactly (\d+) ideas", messages[-1]["content"]).group(1))
            reply = {"ideas": reply[:k]}
        if isinstance(reply, Exception):
            raise reply
        data = reply.model_dump(mode="json") if hasattr(reply, "model_dump") else reply
        info = {"tokens_in": 100, "tokens_out": 50, "seconds": 0.1, "retries": 0, "fixed": [], "valid_raw": True}
        try:
            model_cls.model_validate(data)
        except ValueError:
            info["valid_raw"] = False
        if fixup is not None:
            data, info["fixed"] = fixup(data)
        return model_cls.model_validate(data), info

    def users(self, model: str) -> list[str]:
        return [c["messages"][-1]["content"] for c in self.calls if c["model"] == model]


@pytest.fixture(scope="module")
def pool():
    p = make_pool(2)
    yield p
    p.shutdown(wait=True)


# the loop before the seat, the sweep's fixes, no set_param and the collision report: most tests here are about
# the loop's own steps with Qwen's patches, and those have their own tests below
OLD_LOOP = {"no_set_param": False, "sweep_fixes": False, "seat_fix": False, "collision_report": False,
            "bridge_fix": False, "escalate": False, "pose_fix": False}


def run(fake: FakeChat, pool, tmp_path, **kw):
    events: list = []
    kw = {"n": 1, "max_iters": 3, "k": 8, "use_render": False, **OLD_LOOP, **kw}
    result = asyncio.run(
        run_design("a stand for the gx10", HEAVY_GX10, emit=events.append, chat=fake, pool=pool, artifact_dir=tmp_path, **kw)
    )
    return result, events


def kinds(events: list) -> list[str]:
    return [e["type"] if isinstance(e, dict) else e.type for e in events]


def test_keeps_a_patch_that_improves_and_rejects_or_skips_the_rest(pool, tmp_path):
    fake = FakeChat([tee()], [recs(NO_GAIN, BAD, FIX)])
    result, _ = run(fake, pool, tmp_path, use_render=True)
    lin = result.lineages[0]
    assert lin.status == "passed" and lin.winner == f"{result.run_id}-d00i1" and result.winners == [lin.winner]

    first, second = lin.iterations
    assert first.n_passed == 0 and first.first_failure == "stable"
    tries = second.tries
    assert [t.outcome for t in tries] == ["no_gain", "bad_patch", "kept"]
    # the default moved but the sweep's other samples are the same ones, so nothing got better
    assert tries[0].fitness == first.fitness
    assert "unknown param 'nope'" in tries[1].detail and tries[1].fitness is None
    assert tries[2].fitness[0] == len(HARD_CHECKS) and second.fitness > first.fitness and second.kept
    assert all(-5 <= v <= 5 for v in second.params.values())

    # the winner's STL and picture, and the picture the recommender was shown
    assert (tmp_path / f"{lin.winner}.stl").stat().st_size > 0 and (tmp_path / f"{lin.winner}.png").exists()
    critic = [c for c in fake.calls if c["model"] == "RecommendationSet"]
    shown = tmp_path / f"{result.run_id}-d00i0.png"
    assert shown.exists() and critic[0]["images"] == [shown.read_bytes()]


def test_the_recommender_gets_the_exact_ids_and_param_ranges(pool, tmp_path):
    fake = FakeChat([tee()], [recs(FIX)])
    run(fake, pool, tmp_path)
    user = fake.users("RecommendationSet")[0]
    assert "Op ids, in order: 0: column (box), 1: plate (box), 2: tee (union). Output: tee." in user
    assert "Params: shift [30, 100] default" in user


def test_a_design_that_doesnt_build_gets_its_compile_error_repaired(pool, tmp_path):
    # the plate floats 4 mm above the column, so the union is two solids
    fake = FakeChat([tee(-5, 5, 0, plate_z=37.5)], [recs({
        "action": "replace_op", "id": "plate",
        "op": {"op": "box", "id": "plate", "size": [60, 150, 5], "at": [0, 0, 32.5], "centered": True},
    })])
    result, events = run(fake, pool, tmp_path, use_render=True)
    lin = result.lineages[0]
    assert lin.iterations[0].first_failure == "valid_solid" and "got 2 solids" in lin.iterations[0].reason
    assert "compile_failed" in kinds(events)
    # the exact message and the op ids went to the recommender, and no picture of a part that doesn't exist
    user = fake.users("RecommendationSet")[0]
    assert "Fix this first: op 2 union: output 'tee' must be exactly one solid, got 2 solids" in user
    assert "overlaps the piece it joins by at least 2 mm" in user and "0: column (box)" in user
    # which pieces, where, and how far apart: the column tops out at z 31, the plate starts at z 35
    assert "op 2 union 'tee' joins 'column' (x -10.0..10.0, y -10.0..10.0, z 0.0..31.0) and 'plate'" in user
    assert "which are 4.0 mm apart" in user
    assert [c["images"] for c in fake.calls if c["model"] == "RecommendationSet"] == [None]
    # fixed by a repair, not on the first template
    assert lin.status == "passed" and lin.winner.endswith("i1") and lin.iterations[1].tries[0].outcome == "kept"


def test_explains_a_cut_that_splits_the_part():
    split = DesignTemplate.model_validate({
        "strategy": "split", "params": [{"name": "w", "min": 1, "max": 2, "default": 1, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 100], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "base", "size": [100, 20, 10], "at": [0, 0, 5], "centered": True},
            {"op": "box", "id": "slot", "size": [10, 30, 30], "at": [0, 0, 5], "centered": True},
            {"op": "cut", "id": "split", "a": "base", "b": "slot"},
        ],
        "output": "split",
    })
    assert explain_pieces(split, GX10, 0.3) == (
        "op 2 cut 'split' splits 'base' into 2 pieces; make the cutter 'slot' smaller or move it so a bridge of at "
        "least 2 mm stays.")
    assert explain_pieces(DesignTemplate.model_validate(tee()), GX10, 0.3) == ""


def test_fewer_separate_pieces_counts_as_progress():
    def result(fitness, reason):
        report = CheckReport(params={}, valid_solid=False, passed=False, reasons=[reason])
        return SimpleNamespace(best_fitness=fitness, best_report=report)

    broken = (0, float("-inf"), 0.0)
    three = result(broken, "op 7 fillet: output 'final' must be exactly one solid, got 3 solids")
    two = result(broken, "op 7 fillet: output 'final' must be exactly one solid, got 2 solids")
    other = result(broken, "op 2 box: unknown param $x")
    assert _better(two, three) and not _better(three, two) and not _better(two, two)
    assert not _better(other, three) and not _better(three, other)
    # once it builds, the real fitness decides as usual
    assert _better(result((1, -20.0, 0.0), "bbox too big"), three)


def test_designer_replies_go_through_tidy_template(pool, tmp_path):
    # the output names no op; tidy_template points it at the last op before validation
    messy = {**tee(-5, 5, 0), "output": "the_stand"}
    fake = FakeChat([messy], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path)
    designer_call = next(c for c in fake.calls if c["model"] == "DesignTemplate")
    assert designer_call["fixup"].__name__ == "tidy_template"
    assert result.lineages[0].status == "passed"
    calls = [c for c in result.usage.calls if c.agent == "designer"]
    assert len(calls) == 1 and calls[0].valid_raw is False and "not an op id" in calls[0].fixed[0]
    summary = result.usage.summary()
    assert summary["designer_tidied"] == 1 and summary["designer_valid_raw"] == 0 and summary["by_agent"]["spec"] == 1


def test_saves_every_template_it_checks_only_when_asked(pool, tmp_path):
    saved = tmp_path / "saved"
    result, _ = run(FakeChat([tee()], [recs(NO_GAIN, BAD, FIX)]), pool, tmp_path / "art", on_template=template_writer(saved))
    files = sorted(p.name for p in (saved / result.run_id).iterdir())
    # the designer's template, then each patch that applied; the one that didn't apply has nothing to save
    assert files == ["d00_i0_designer.json", "d00_i1_try0_set_param.json", "d00_i1_try2_set_range.json"]
    designer = DesignTemplate.model_validate_json((saved / result.run_id / "d00_i0_designer.json").read_text())
    assert designer == DesignTemplate.model_validate(tee())
    fixed = DesignTemplate.model_validate_json((saved / result.run_id / "d00_i1_try2_set_range.json").read_text())
    assert (fixed.params[0].min, fixed.params[0].max) == (-5, 5)
    # off by default
    run(FakeChat([tee()], [recs(FIX)]), pool, tmp_path / "art2")
    assert not (tmp_path / "art2" / "loop_stats").exists() and len(list(saved.iterdir())) == 1


def test_events_come_in_order_and_end_with_run_done(pool, tmp_path):
    result, events = run(FakeChat([tee()], [recs(NO_GAIN, FIX)]), pool, tmp_path)
    order = kinds(events)
    assert order[0] == "spec_ready" and order[-1] == "run_done"
    expected = ["designer_started", "template_ready", "sweep_progress", "repair_started", "recommendations_ready",
                "iteration_done", "candidate_passed", "run_done"]
    assert [order.index(k) for k in expected] == sorted(order.index(k) for k in expected)
    assert isinstance(events[-1], RunDoneEvent) and events[-1].winners == result.winners
    passed = next(e for e in events if not isinstance(e, dict) and e.type == "candidate_passed")
    assert passed.stl_url == f"/designs/{passed.design_id}/stl" and passed.report.passed
    done = next(e for e in events if isinstance(e, dict) and e["type"] == "iteration_done")
    assert done["kept"] is True and done["iteration"] == 1 and done["report"]["passed"]
    assert all(e.run_id == result.run_id for e in events if not isinstance(e, dict))


def test_stops_after_two_iterations_without_gain(pool, tmp_path):
    fake = FakeChat([tee()], [recs(NO_GAIN, {"action": "set_param", "name": "shift", "value": 90})])
    result, events = run(fake, pool, tmp_path, max_iters=4)
    lin = result.lineages[0]
    assert lin.status == "dead" and lin.reason.startswith("2 iterations without gain")
    # i0 from the designer, then two repair iterations; the 4th iteration never starts
    assert [it.iteration for it in lin.iterations] == [0, 1, 2]
    assert all(t.outcome == "no_gain" for it in lin.iterations[1:] for t in it.tries)
    assert len(fake.users("RecommendationSet")) == 2
    assert kinds(events)[-2:] == ["designer_dead", "run_done"] and result.winners == []


def test_live_runs_get_the_new_repair_steps_by_default():
    params = inspect.signature(run_design).parameters
    assert all(params[f].default is True for f in OLD_LOOP)


def test_the_seat_and_the_sweep_fix_a_run_before_qwen_is_asked(pool, tmp_path):
    # the device floats 3 mm over the T's plate (fails supported) and hangs off it (then fails stable)
    fake = FakeChat([tee(plate_z=29.5)], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path, max_iters=3, no_set_param=True, sweep_fixes=True, seat_fix=True,
                    collision_report=True)
    lin = result.lineages[0]
    first, second, third = lin.iterations
    assert first.first_failure == "supported"
    # iteration 1: the seat lowers it onto the plate; iteration 2: the sweep's own range moves it over the column
    assert [(t.kind, t.action, t.outcome) for t in second.tries] == [("seat", "set_pose", "kept")]
    assert second.first_failure == "stable" and "floats 3.00 mm above the part" in second.tries[0].issue
    assert [(t.kind, t.action, t.outcome) for t in third.tries] == [("sweep", "set_range", "kept")]
    assert lin.status == "passed" and fake.users("RecommendationSet") == []


def test_the_pose_fix_turns_the_device_before_qwen_is_asked(pool, tmp_path):
    # the device stands upright on the flat half (supported) when 70 deg is asked; the ramp half waits at 70
    half_ramp = json.loads((ROOT / "tests" / "data" / "pose_half_ramp.json").read_text(encoding="utf-8"))
    sheet = SHEET.model_copy(update={"orientation": SHEET.orientation.model_copy(update={"tilt_deg": 70.0})})
    fake = FakeChat([half_ramp], [recs(FIX)], sheet=sheet)
    result, _ = run(fake, pool, tmp_path, max_iters=2, pose_fix=True, seat_fix=True)
    first, second = result.lineages[0].iterations
    assert first.first_failure == "orientation"
    assert [(t.kind, t.action, t.outcome) for t in second.tries] == [("pose", "set_pose", "kept")]
    assert "turn about X from 0 to -20 deg" in second.tries[0].issue
    assert second.first_failure != "orientation" and fake.users("RecommendationSet") == []


class SlowChat(FakeChat):
    """A FakeChat whose designers answer one after another, `gap` seconds apart, and remembers when each did."""

    def __init__(self, templates: list, rec_sets: list, gap: float = 0.4, **kw) -> None:
        super().__init__(templates, rec_sets, **kw)
        self.gap, self.asked, self.answered = gap, 0, []

    async def __call__(self, messages, model_cls, **kw):
        if model_cls.__name__ != "DesignTemplate":
            return await super().__call__(messages, model_cls, **kw)
        i, self.asked = self.asked, self.asked + 1
        await asyncio.sleep(self.gap * i)
        reply = await super().__call__(messages, model_cls, **kw)
        self.answered.append(time.monotonic())
        return reply


class RecordingPool:
    """Stands in for the checker pool: hands every job on to a real one and remembers when it was handed in."""

    def __init__(self, pool) -> None:
        self.pool, self.submitted = pool, []

    def submit(self, fn, *args, **kw):
        self.submitted.append(time.monotonic())
        return self.pool.submit(fn, *args, **kw)

    def __getattr__(self, name):
        return getattr(self.pool, name)


def test_overlap_on_starts_a_sweep_before_the_last_template_arrives(pool, tmp_path):
    fake, recording = SlowChat([tee()], [recs(FIX)]), RecordingPool(pool)
    result, _ = run(fake, recording, tmp_path, n=3, max_iters=1)
    assert len(fake.answered) == 3 and len(result.lineages) == 3
    # designer 0's sweep is under way while designers 1 and 2 are still writing
    assert min(recording.submitted) < max(fake.answered)


def test_overlap_off_starts_no_sweep_before_the_last_template_arrives(pool, tmp_path):
    fake, recording = SlowChat([tee()], [recs(FIX)]), RecordingPool(pool)
    result, events = run(fake, recording, tmp_path, n=3, max_iters=1, overlap=False)
    assert len(fake.answered) == 3 and recording.submitted
    # GPU first, then CPU: nothing reaches the pool until every designer has answered
    assert min(recording.submitted) >= max(fake.answered)
    # the same designs get the same verdicts either way
    again, _ = run(FakeChat([tee()], [recs(FIX)]), pool, tmp_path, n=3, max_iters=1)
    assert [lin.status for lin in result.lineages] == [lin.status for lin in again.lineages]
    assert [lin.iterations[0].first_failure for lin in result.lineages] == [lin.iterations[0].first_failure for lin in again.lineages]
    assert kinds(events)[-1] == "run_done"


def test_overlap_off_still_repairs_and_never_mixes_the_two_sides(pool, tmp_path):
    # two designers, each needing a repair: Qwen calls and pool work keep taking turns to the end
    fake, recording = SlowChat([tee()], [recs(NO_GAIN, BAD, FIX)], gap=0.2), RecordingPool(pool)
    result, _ = run(fake, recording, tmp_path, n=2, max_iters=3, overlap=False, use_render=True)
    assert [lin.status for lin in result.lineages] == ["passed", "passed"]
    assert min(recording.submitted) >= max(fake.answered)


def _iteration_done(events: list) -> list[dict]:
    return [e for e in events if isinstance(e, dict) and e["type"] == "iteration_done"]


def test_iteration_done_carries_the_exact_fixes_it_tried(pool, tmp_path):
    fake = FakeChat([tee(plate_z=29.5)], [recs(FIX)])
    _, events = run(fake, pool, tmp_path, max_iters=3, no_set_param=True, sweep_fixes=True, seat_fix=True,
                    collision_report=True)
    first, second = _iteration_done(events)
    assert [(t["source"], t["action"], t["outcome"]) for t in first["tries"]] == [("seat", "set_pose", "kept")]
    assert first["tries"][0]["before"].startswith("supported") and first["tries"][0]["after"].startswith("stable")
    assert "floats 3.00 mm above the part" in first["tries"][0]["summary"]
    assert [(t["source"], t["action"], t["outcome"]) for t in second["tries"]] == [("sweep", "set_range", "kept")]
    assert second["tries"][0]["after"] == "passes"


def test_iteration_done_carries_qwens_tries_with_their_outcomes(pool, tmp_path):
    fake = FakeChat([tee()], [recs(NO_GAIN, BAD, FIX)])
    _, events = run(fake, pool, tmp_path, use_render=True)
    (done,) = _iteration_done(events)
    assert [(t["source"], t["outcome"]) for t in done["tries"]] == [("qwen", "no_gain"), ("qwen", "bad_patch"), ("qwen", "kept")]
    # a patch that doesn't apply was never swept, so it has no state after it
    assert done["tries"][1]["after"] == "" and done["tries"][2]["after"] == "passes"


def test_the_loop_tries_seat_then_sweep_then_qwen_without_set_param(pool, tmp_path, monkeypatch):
    # make the seat and the sweep's fix ones that can't help, so Qwen gets its turn after them
    from grammar.patch import Recommendation

    def useless(change: dict, evidence: str) -> Recommendation:
        return Recommendation.model_validate({"kind": "fix", "issue": "no help", "evidence": evidence, "change": change,
                                              "expected": "nothing", "confidence": 0.1})

    stay = {"action": "set_pose", "device_pose": {"at": ["$shift", 0, 35], "rotate_deg": [0, 0, 0]}}
    monkeypatch.setattr(loop_module, "seat_recommendation", lambda seat, check: useless(stay, f"check:{check}"))
    monkeypatch.setattr(loop_module, "range_recommendations",
                        lambda best, current: [useless({"action": "set_range", "name": "shift", "min": 90, "max": 100},
                                                       "check:supported")])
    fake = FakeChat([tee(plate_z=29.5)], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path, max_iters=2, no_set_param=True, sweep_fixes=True, seat_fix=True,
                    collision_report=True)
    tries = result.lineages[0].iterations[1].tries
    assert [(t.kind, t.action) for t in tries] == [("seat", "set_pose"), ("sweep", "set_range"), ("fix", "set_range")]
    assert [t.outcome for t in tries[:2]] == ["no_gain", "no_gain"]
    # Qwen was asked with the schema that has no set_param, and a class that refuses one
    (ask,) = [c for c in fake.calls if c["model"] == "RecommendationSet"]
    actions = {b["properties"]["action"]["const"]
               for b in ask["schema"]["properties"]["recommendations"]["items"]["properties"]["change"]["anyOf"]}
    assert actions == set(NO_SET_PARAM) and "set_param" not in actions
    assert ask["cls"] is not RecommendationSet and issubclass(ask["cls"], RecommendationSet)


def test_with_the_old_flags_qwen_gets_the_full_schema_and_no_seat_or_sweep(pool, tmp_path):
    fake = FakeChat([tee(plate_z=29.5)], [recs(NO_GAIN)])
    result, _ = run(fake, pool, tmp_path, max_iters=2)
    (ask,) = [c for c in fake.calls if c["model"] == "RecommendationSet"]
    assert ask["cls"] is RecommendationSet and ask["schema"] is None
    assert [t.kind for t in result.lineages[0].iterations[1].tries] == ["fix"]


def test_a_failing_designer_or_recommender_doesnt_crash_the_run(pool, tmp_path):
    info = {"tokens_in": 10, "tokens_out": 5, "seconds": 1.0, "retries": 1, "fixed": [], "valid_raw": False}
    result, events = run(FakeChat([LLMError("invalid twice", info)], [recs(FIX)]), pool, tmp_path)
    assert result.lineages[0].status == "dead" and "no valid template" in result.lineages[0].reason
    assert kinds(events)[-2:] == ["designer_dead", "run_done"]
    assert [c.ok for c in result.usage.calls if c.agent == "designer"] == [False]

    result, _ = run(FakeChat([tee()], [LLMError("recommender timed out", info)]), pool, tmp_path)
    lin = result.lineages[0]
    assert lin.status == "dead" and len(lin.iterations) == 3
    assert "recommender failed" in lin.iterations[1].tries[0].detail


def test_lineages_run_side_by_side_with_their_own_ideas(pool, tmp_path):
    fake = FakeChat([tee()], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path, n=3, max_iters=2)
    # one ideas call about this request, not the experiments' fixed list
    assert [lin.hint for lin in result.lineages] == IDEAS[:3]
    assert len(fake.users("IdeaSet")) == 1 and fake.users("IdeaSet")[0].startswith("Request: a stand for the gx10")
    assert len(result.winners) == 3 and len(set(result.winners)) == 3
    assert [lin.temperature for lin in result.lineages] == [0.6, 0.8, 1.0]
    # the designers' prompts differ only in the hint at the very end
    users = fake.users("DesignTemplate")
    prefix = users[0][: users[0].index("Strategy hint:")]
    assert all(u.startswith(prefix) for u in users) and len(set(users)) == 3


def test_hints_given_are_used_as_they_are_with_no_ideas_call(pool, tmp_path):
    fake = FakeChat([tee()], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path, n=2, max_iters=1, hints=list(HINTS))
    assert [lin.hint for lin in result.lineages] == list(HINTS[:2]) and not fake.users("IdeaSet")


def test_more_designers_than_ideas_share_them():
    from agents.ideas import MAX_IDEAS, propose_ideas

    fake = FakeChat([tee()], [recs(FIX)])
    got = asyncio.run(propose_ideas("a stand for the gx10", SHEET, GX10, MAX_IDEAS + 3, chat=fake))
    assert len(got) == MAX_IDEAS + 3 and got[MAX_IDEAS:] == IDEAS[:3]
    assert f"Write exactly {MAX_IDEAS} ideas." in fake.users("IdeaSet")[0]


def test_an_idea_set_with_two_ideas_of_one_name_is_refused():
    from agents.ideas import idea_set

    with pytest.raises(ValueError, match="same name"):
        idea_set(2).model_validate({"ideas": ["cradle: a base with a channel", "Cradle: another base"]})
    with pytest.raises(ValueError):
        idea_set(3).model_validate({"ideas": IDEAS[:2]})


# prompts


def test_prompts_carry_the_rules_and_the_stand_examples_only_for_a_stand():
    from agents.designer import system_prompt

    angle = ("orientation tilt_deg in the report is the angle between the device and the desk: 90 = upright, 70 = "
             "leaning back 20 degrees. A template param like $tilt usually means lean back from vertical, so tilt_deg "
             "= 90 - lean. A sample passes when tilt_deg is within 3 degrees of the requested angle. To raise "
             "tilt_deg, LOWER the lean.")
    flat = lambda text: " ".join(text.split())  # noqa: E731
    generic, device, stand = load_prompt("designer"), load_prompt("designer_device"), load_prompt("designer_stand")
    critic = load_prompt("recommender")
    assert angle in flat(device) and angle in flat(critic) and "tilt_deg" not in generic
    assert "Never size the part from @dev.x alone." in flat(device)
    assert "Every piece must overlap the piece it joins by at least 2 mm, so union makes ONE solid." in flat(generic)
    assert ("The device must lean on the part: support its bottom edge AND its back (a back rest or slot wall "
            "touching the device's back face).") in flat(stand)
    assert "issue and expected are ONE short sentence each with numbers. No thinking out loud." in critic
    assert "only use these ids and names; never use an op type (like union) as an id" in critic.lower()
    assert "Prefer set_param / set_range fixes before structural ones" in critic
    assert "{{example" not in generic + device + stand and load_prompt("designer") is generic
    for name in ("zenscreen_cradle_handwritten", "zenscreen_wedge_slot"):
        example = json.loads((ROOT / "grammar" / "examples" / f"{name}.json").read_text(encoding="utf-8"))
        # the stand worked examples are only in the stand part
        assert json.dumps(example) in stand and json.dumps(example) not in generic + device
        t = DesignTemplate.model_validate(example)
        for twin in ("zenscreen", "gx10"):
            assert compile_template(t, {}, load_twin(twin), 0.3).solid is not None
    # what each run gets: the general part first, so every run's prompt starts the same
    assert system_prompt(SHEET, GX10).startswith(generic) and stand in system_prompt(SHEET, GX10)
    mount = SHEET.model_copy(update={"part_type": "mount"})
    assert device in system_prompt(mount, GX10) and stand not in system_prompt(mount, GX10)
    cup = SHEET.model_copy(update={"part_type": "object", "device_id": "none"})
    alone = system_prompt(cup, None)
    assert alone.startswith(generic) and device not in alone and stand not in alone
    assert not any(w in alone.lower() for w in ("zenscreen", "screen", "cradle", "@dev.x + 2*@clear"))
    assert "tilt_deg" in load_prompt("spec") and len(set(HINTS)) == 16


def test_one_lineages_internal_error_leaves_the_others_running(pool, tmp_path):
    # designer 1's call hits a bug (not an LLMError): only that lineage ends
    fake = FakeChat([tee(), RuntimeError("boom"), tee()], [recs(FIX)])
    result, events = run(fake, pool, tmp_path, n=3, max_iters=2)
    broken = result.lineages[1]
    assert broken.status == "dead" and broken.reason == "internal error: RuntimeError: boom"
    assert len(result.winners) == 2 and broken.designer_id not in {int(w.split("-d")[1][:2]) for w in result.winners}
    assert kinds(events)[-1] == "run_done"


def test_a_template_apply_patch_refuses_ends_its_lineage_not_the_run(pool, tmp_path, monkeypatch):
    # the overnight crash: _centered's set_param refused the designer's own template
    real = loop_module.apply_patch
    refused = "set_param: op 3 'part' a refers to 'union_base_back', which only comes later"

    def apply_patch(template, patch):
        if template.strategy == "refused":
            raise loop_module.PatchError(refused)
        return real(template, patch)

    monkeypatch.setattr(loop_module, "apply_patch", apply_patch)
    fake = FakeChat([tee(), {**tee(), "strategy": "refused"}, tee()], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path, n=3, max_iters=2)
    lin = result.lineages[1]
    assert lin.status == "dead" and lin.reason == f"no valid template: {refused}"
    # its first template was still checked and recorded
    assert len(lin.iterations) == 1 and lin.iterations[0].iteration == 0
    assert len(result.winners) == 2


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


def test_the_bridge_then_the_seat_repair_a_design_without_qwen(pool, tmp_path):
    fake = FakeChat([boxes_apart()], [recs(FIX)])
    result, _ = run(fake, pool, tmp_path, max_iters=3, bridge_fix=True, seat_fix=True)
    lin = result.lineages[0]
    first, second, third = lin.iterations
    assert first.first_failure == "valid_solid"
    # iteration 1 joins the two boxes; iteration 2 lowers the floating device onto them
    assert [(t.kind, t.action, t.outcome) for t in second.tries] == [("bridge", "insert_ops", "kept")]
    assert second.first_failure == "supported" and "4.0 mm apart" in second.tries[0].issue
    assert [(t.kind, t.action, t.outcome) for t in third.tries] == [("seat", "set_pose", "kept")]
    assert lin.status == "passed" and fake.users("RecommendationSet") == []


def test_a_no_gain_iteration_escalates_to_one_structural_iteration_then_stops(pool, tmp_path):
    from search.loop import STRUCTURAL_ACTIONS

    widen = {"action": "set_range", "name": "shift", "min": 50, "max": 100}
    same_plate = {"action": "replace_op", "id": "plate",
                  "op": {"op": "box", "id": "plate", "size": [60, 150, 5], "at": [0, 0, 32.5], "centered": True}}
    fake = FakeChat([tee()], [recs(widen), recs(same_plate)])
    result, _ = run(fake, pool, tmp_path, max_iters=4, escalate=True, no_set_param=True)
    lin = result.lineages[0]
    assert [it.structural for it in lin.iterations] == [False, False, True]
    assert lin.status == "dead" and lin.reason == "a structural iteration gained nothing either; still failing stable"
    first_ask, second_ask = [c for c in fake.calls if c["model"] == "RecommendationSet"]
    actions = {b["properties"]["action"]["const"]
               for b in second_ask["schema"]["properties"]["recommendations"]["items"]["properties"]["change"]["anyOf"]}
    assert actions == set(STRUCTURAL_ACTIONS) and "set_param" not in str(first_ask["schema"])
    told = second_ask["messages"][-1]["content"]
    assert "The last iteration found no fix that helped. Its review said: move the device over the column" in told
    assert "Fix the shape itself" in told


def test_without_escalation_two_no_gain_iterations_still_end_a_lineage(pool, tmp_path):
    widen = {"action": "set_range", "name": "shift", "min": 50, "max": 100}
    result, _ = run(FakeChat([tee()], [recs(widen)]), pool, tmp_path, max_iters=4, no_set_param=True)
    lin = result.lineages[0]
    assert lin.reason.startswith("2 iterations without gain") and not any(it.structural for it in lin.iterations)
