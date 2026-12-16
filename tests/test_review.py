import asyncio
import importlib.util
import inspect
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from agents import recommender
from checks.pool import make_pool
from grammar.patch import PatchOp, RecommendationSet, recommendation_set_json_schema
from grammar.schema import DesignTemplate
from llm.client import LLMError
from search import review as review_module
from search.diagnose import collision_report
from search.fitness import HARD_CHECKS
from search.review import (
    COVERED,
    REVIEW_ACTIONS,
    STRUCTURAL_ACTIONS,
    ReviewedFix,
    ReviewResult,
    describe_change,
    review_design,
)
from twins.models import ConstraintSheet, load_twin

ROOT = Path(__file__).resolve().parents[1]
N = len(HARD_CHECKS)
# the twin file has no mass yet; stability needs one
HEAVY_GX10 = load_twin("gx10").model_copy(update={"mass_g": 1200.0})
# the T's plate overhangs; these tests are about proving fixes, not printability
SHEET = ConstraintSheet(
    part_type="stand", device_id="gx10", orientation={"tilt_deg": None, "face_up": "+Z"}, open_ports=[],
    must_be_stable=True, objective="min_material", notes="", max_overhang_frac=1.0,
)


def tee(lo: float = 30, hi: float = 100, default: float = 80, plate_z: float = 32.5) -> DesignTemplate:
    # the device sits on a T (20 mm column, 60 x 150 plate) slid sideways by $shift; it only stays
    # standing while |shift| < 8.47 mm, so with shift in [30, 100] it fails stable
    return DesignTemplate.model_validate({
        "strategy": "tee",
        "params": [{"name": "shift", "min": lo, "max": hi, "default": default, "unit": "mm"}],
        "device_pose": {"at": ["$shift", 0, 35], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "column", "size": [20, 20, 31], "at": [0, 0, 15.5], "centered": True},
            {"op": "box", "id": "plate", "size": [60, 150, 5], "at": [0, 0, plate_z], "centered": True},
            {"op": "union", "id": "tee", "a": "column", "b": "plate"},
        ],
        "output": "tee",
    })


def plate_at(z: float) -> dict:
    return {"action": "replace_op", "id": "plate",
            "op": {"op": "box", "id": "plate", "size": [60, 150, 5], "at": [0, 0, z], "centered": True}}


def column(side: float) -> dict:
    return {"action": "replace_op", "id": "column",
            "op": {"op": "box", "id": "column", "size": [side, side, 31], "at": [0, 0, 15.5], "centered": True}}


GOOD = {"action": "set_range", "name": "shift", "min": -5, "max": 5}
CLOSER = {"action": "set_range", "name": "shift", "min": 12, "max": 20}
# searches a worse region, so the sweep finds nothing better
NO_GAIN = {"action": "set_range", "name": "shift", "min": 50, "max": 100}
WONT_APPLY = {"action": "remove_op", "id": "nope"}
WONT_BUILD = plate_at(40)
IN_RANGE = {"action": "set_param", "name": "shift", "value": 50}


def recs(*changes: dict, summary: str = "move the device over the column") -> dict:
    return {
        "summary": summary,
        "recommendations": [
            {"kind": "fix", "issue": f"fix {i}", "evidence": "check:stable", "change": c,
             "expected": "it stands", "confidence": 0.5}
            for i, c in enumerate(changes)
        ],
    }


class FakeChat:
    """Behaves like llm.client.chat_json: validates against the model it's given, retries once on a validation
    error, then fails. Replies come from a script (the last one repeats); every call is remembered."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.refusals: list[str] = []

    def _next(self):
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    async def __call__(self, messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
        self.calls.append({"messages": messages, "images": images, "schema": schema, "model": model_cls})
        info = {"tokens_in": 100, "tokens_out": 50, "seconds": 0.1, "retries": 0, "fixed": [], "valid_raw": True}
        for attempt in range(2):
            reply = self._next()
            if isinstance(reply, Exception):
                raise reply
            try:
                return model_cls.model_validate(reply), {**info, "retries": attempt}
            except ValidationError as e:
                self.refusals.append(str(e))
        raise LLMError("RecommendationSet: reply was invalid twice", {**info, "retries": 1, "valid_raw": False})

    def user(self, n: int) -> str:
        return self.calls[n]["messages"][-1]["content"]

    def actions(self, n: int) -> set[str]:
        change = self.calls[n]["schema"]["properties"]["recommendations"]["items"]["properties"]["change"]
        return {branch["properties"]["action"]["const"] for branch in change["anyOf"]}


@pytest.fixture(scope="module")
def pool():
    p = make_pool(2)
    yield p
    p.shutdown(wait=True)


def review(template, fake, pool, tmp_path, **kw) -> ReviewResult:
    # most tests are about Qwen's fixes, so the sweep's own ones stay off unless a test turns them on
    kw.setdefault("sweep_fixes", False)
    kw.setdefault("bridge_fix", False)
    kw.setdefault("pose_fix", False)
    return asyncio.run(review_design(template, HEAVY_GX10, SHEET, k=8, pool=pool, chat=fake, artifact_dir=tmp_path, **kw))


def blocks(turn_z: float = 0) -> DesignTemplate:
    # the device sits at the origin; a 180 x 40 x 10 base runs through its bottom and a 30 x 20 x 45 block
    # through its right side, so the overlaps are known: base 150*40*5 = 30,000 mm3, block 20*20*45 = 18,000,
    # 46,000 in all (they share 20*20*5 = 2,000 inside the device)
    return DesignTemplate.model_validate({
        "strategy": "blocks",
        "params": [{"name": "block_w", "min": 28, "max": 32, "default": 30, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, turn_z]},
        "ops": [
            {"op": "box", "id": "base", "size": [180, 40, 10], "at": [0, 0, 0], "centered": True},
            {"op": "box", "id": "block", "size": ["$block_w", 20, 45], "at": [70, 0, 22.5], "centered": True},
            {"op": "union", "id": "both", "a": "base", "b": "block"},
        ],
        "output": "both",
    })


def test_each_fix_gets_the_verdict_its_proof_earned_sorted_best_first(pool, tmp_path):
    # the recommender's own order is deliberately scrambled
    fake = FakeChat(recs(NO_GAIN, WONT_APPLY, GOOD, WONT_BUILD, CLOSER))
    result = review(tee(), fake, pool, tmp_path, rounds=1)

    base = result.baseline
    assert base.first_failure == "stable" and base.unit == "mm short" and base.violation > 15
    assert base.checks_passed == HARD_CHECKS.index("stable") and base.checks_total == N
    assert result.qwen_calls == 1 and result.seconds > 0 and result.error is None and result.wasted_fixes == 0

    verdicts = [(f.issue, f.verdict) for f in result.fixes]
    assert verdicts == [("fix 2", "proven_fix"), ("fix 4", "improves"), ("fix 0", "no_gain"),
                        ("fix 3", "bad_patch"), ("fix 1", "bad_patch")]
    good, closer, worse, broken, unknown = result.fixes

    # real before -> after numbers
    assert good.after.first_failure == "passed" and good.after.checks_passed == N
    assert good.before_after.startswith(f"stable {base.violation:.3g} mm short -> passes (")
    assert good.before_after.endswith(f"checks passed {base.checks_passed}/{N} -> {N}/{N}")
    assert closer.after.first_failure == "stable" and closer.after.violation < base.violation
    assert closer.before_after.startswith(f"stable {base.violation:.3g} -> {closer.after.violation:.3g} mm short")
    assert worse.after.violation > base.violation and not worse.skipped
    assert broken.after.first_failure == "valid_solid" and "got 2 solids" in broken.error
    assert broken.before_after.startswith("stable") and "doesn't build (2 pieces)" in broken.before_after
    assert unknown.after is None and unknown.before_after == "doesn't apply" and "unknown op id 'nope'" in unknown.error

    # with one round the chain is one step: the proven fix's design
    assert good.template is not None and closer.template is not None and worse.template is None
    assert result.best_template == good.template and result.stopped == "passes"
    assert -5 <= result.best_template.params[0].default <= 5
    # the critic was shown the baseline's picture
    assert fake.calls[0]["images"] and len(fake.calls[0]["images"][0]) > 1000
    ReviewResult.model_validate_json(result.model_dump_json())


def test_the_review_schema_leaves_out_set_param(pool, tmp_path):
    fake = FakeChat(recs(GOOD))
    result = review(tee(), fake, pool, tmp_path)
    assert fake.actions(0) == set(REVIEW_ACTIONS) and "set_param" not in fake.actions(0)
    assert issubclass(fake.calls[0]["model"], RecommendationSet)
    assert "Only these patch actions are allowed in this request: set_range, add_param" in fake.user(0)
    assert result.rounds[0].allowed_actions == list(REVIEW_ACTIONS) and result.wasted_fixes == 0


def test_a_set_param_reply_is_rejected_and_asked_again(pool, tmp_path):
    fake = FakeChat(recs(IN_RANGE), recs(GOOD))
    result = review(tee(), fake, pool, tmp_path)
    (rnd,) = result.rounds
    assert rnd.rejected_replies == 1 and rnd.qwen_calls == 2 and result.qwen_calls == 2
    assert "only these patch actions are allowed here: set_range, add_param, replace_op, insert_ops, remove_op, " \
           "set_pose; got set_param" in fake.refusals[0]
    assert [f.verdict for f in rnd.fixes] == ["proven_fix"] and result.stopped == "passes" and result.wasted_fixes == 0

    # twice in a row: the round is marked failed, as with any reply that's invalid twice
    result = review(tee(), FakeChat(recs(IN_RANGE)), pool, tmp_path)
    assert result.stopped == "recommender failed" and result.rounds[0].error.startswith("recommender failed")
    assert result.qwen_calls == 2


def test_a_round_with_no_gain_escalates_to_one_structural_round(pool, tmp_path):
    # round 1 can't improve; the structural round widens the column; round 3 moves the device over it
    fake = FakeChat(recs(NO_GAIN, summary="the T's foot is narrower than the device's lean"), recs(column(40)), recs(GOOD))
    result = review(tee(), fake, pool, tmp_path, rounds=3)
    r1, r2, r3 = result.rounds
    assert (r1.structural, r2.structural, r3.structural) == (False, True, False)
    assert r1.applied is None and r2.applied.verdict == "improves" and r3.applied.verdict == "proven_fix"
    # the structural round's schema has only ops changes, and it was told what round 1's review said
    assert fake.actions(1) == set(STRUCTURAL_ACTIONS) and fake.actions(2) == set(REVIEW_ACTIONS)
    assert "Its review said: the T's foot is narrower than the device's lean" in fake.user(1)
    assert r2.allowed_actions == list(STRUCTURAL_ACTIONS)
    assert result.stopped == "passes" and result.qwen_calls == 3
    assert result.chain.endswith("round 1: no gain, round 2 (structural): improves (qwen), round 3: proven_fix (qwen)")


def test_a_structural_round_with_no_gain_stops_the_review(pool, tmp_path):
    same_plate = plate_at(32.5)
    fake = FakeChat(recs(NO_GAIN), recs(same_plate))
    result = review(tee(), fake, pool, tmp_path, rounds=3)
    assert [r.structural for r in result.rounds] == [False, True]
    assert result.stopped == "no fix improved, structural round included" and result.best_template is None
    assert result.chain == (f"stable {result.baseline.violation:.3g} mm short; checks passed "
                            f"{result.baseline.checks_passed}/{N}; round 1: no gain, round 2 (structural): no gain")


def test_the_loops_recommender_call_is_unchanged():
    seen = {}

    async def chat(messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
        seen.update(model=model_cls, schema=schema)
        return model_cls.model_validate(recs(IN_RANGE)), {"retries": 0}

    template = tee()
    from checks.report import CheckReport
    report = CheckReport(params={"shift": 30}, valid_solid=True, passed=False, reasons=["unstable"])
    out = asyncio.run(recommender.recommend(template, report, SHEET, HEAVY_GX10, chat=chat))
    # no allowed_actions: the plain RecommendationSet, and chat_json's own full schema
    assert seen == {"model": RecommendationSet, "schema": None} and out.recommendations[0].change.action == "set_param"
    full = recommendation_set_json_schema()["properties"]["recommendations"]["items"]["properties"]["change"]
    assert {b["properties"]["action"]["const"] for b in full["anyOf"]} == {
        "set_param", "set_range", "add_param", "replace_op", "insert_ops", "remove_op", "set_pose"}


def test_two_rounds_chain_an_improvement_into_a_proven_fix(pool, tmp_path):
    fake = FakeChat(recs(CLOSER, NO_GAIN), recs(GOOD))
    result = review(tee(), fake, pool, tmp_path, rounds=3)
    first, second = result.rounds
    assert first.applied.verdict == "improves" and second.applied.verdict == "proven_fix"
    assert result.stopped == "passes" and result.qwen_calls == 2 and len(fake.calls) == 2
    # round 2 starts where round 1's proven step ended, with the narrowed range
    assert second.baseline == first.applied.after
    assert "Params: shift [12, 20]" in fake.user(1)
    assert result.final.first_failure == "passed" and result.best_template == second.applied.template
    b, mid, end = result.baseline, first.applied.after, result.final
    assert result.chain == (
        f"stable {b.violation:.3g} mm short -> stable {mid.violation:.3g} mm short -> passes ({end.grams:.1f} g); "
        f"checks passed {b.checks_passed}/{N} -> {mid.checks_passed}/{N} -> {N}/{N}; "
        f"round 1: improves (qwen), round 2: proven_fix (qwen)"
    )
    # round 1 is still the top-level fixes and summary
    assert result.fixes == first.fixes and result.baseline == first.baseline


def test_the_in_range_skip_still_works_as_a_safety_net(pool, tmp_path, monkeypatch):
    # only reachable if set_param were allowed again; then it's skipped, replaced once, and counted as wasted
    monkeypatch.setattr(review_module, "REVIEW_ACTIONS", (*REVIEW_ACTIONS, "set_param"))
    fake = FakeChat(recs(IN_RANGE), recs(GOOD))
    result = review(tee(), fake, pool, tmp_path, rounds=1)
    (rnd,) = result.rounds
    assert [f.verdict for f in rnd.fixes] == ["proven_fix", "no_gain"]
    skipped = rnd.fixes[1]
    assert skipped.skipped and skipped.after is None and result.wasted_fixes == 1
    assert skipped.before_after == f"{COVERED} (shift 50 is inside [30, 100])"
    assert rnd.qwen_calls == 2 and len(fake.calls) == 2
    assert "can't help, because the sweep already tried values all across those ranges: shift 50 is inside [30, 100]" in fake.user(1)


def test_notes_show_in_the_printed_line(pool, tmp_path):
    adapter = TypeAdapter(PatchOp)
    low = adapter.validate_python({"action": "set_param", "name": "base_d", "value": 12})
    assert describe_change(low, ["set_param: base_d=12 is outside [50, 140], clamped to 50"]) == \
        "set_param base_d = 12 (clamped to min 50)"
    high = adapter.validate_python({"action": "set_param", "name": "shift", "value": 150})
    assert describe_change(high, ["set_param: shift=150 is outside [30, 100], clamped to 100"]) == \
        "set_param shift = 150 (clamped to max 100)"
    seat = adapter.validate_python({"action": "set_pose", "device_pose": {
        "at": [0.0, 0.0, "$base_h + $wall_t + 70.89"], "rotate_deg": [0.0, 90.0, 0.0]}})
    assert describe_change(seat) == "set_pose at [0, 0, $base_h + $wall_t + 70.89] rotate_deg [0, 90, 0]"

    # end to end: narrowing shift to [12, 20] moves its default into the range, and the printed line says so
    result = review(tee(), FakeChat(recs(CLOSER)), pool, tmp_path, rounds=1)
    (fix,) = result.fixes
    assert fix.notes and "moved into the new range, now 20" in fix.notes[0]
    spec = importlib.util.spec_from_file_location("review_design_script", ROOT / "scripts" / "review_design.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert "set_range shift [12, 20] (default moved to 20)" in script.fix_line(fix)


def test_the_time_limit_stops_the_chain_after_round_one(pool, tmp_path):
    result = review(tee(), FakeChat(recs(CLOSER)), pool, tmp_path, rounds=3, time_limit_s=0)
    assert len(result.rounds) == 1 and result.stopped == "time limit"
    # round 1's improvement is still the end of the chain
    assert result.best_template == result.rounds[0].applied.template


def test_a_design_that_doesnt_build_gets_its_pieces_explained_and_proven(pool, tmp_path):
    fake = FakeChat(recs(plate_at(32.5)))
    result = review(tee(-5, 5, 0, plate_z=37.5), fake, pool, tmp_path)
    assert result.baseline.first_failure == "valid_solid" and result.baseline.pieces == 2
    user = fake.user(0)
    assert "Fix this first: op 2 union: output 'tee' must be exactly one solid, got 2 solids" in user
    assert "which are 4.0 mm apart" in user
    # nothing to draw for a design that doesn't build
    assert fake.calls[0]["images"] is None
    (fix,) = result.fixes
    assert fix.verdict == "proven_fix" and result.stopped == "passes" and len(result.rounds) == 1
    assert fix.before_after == f"doesn't build (2 pieces) -> passes ({fix.after.grams:.1f} g); checks passed 0/{N} -> {N}/{N}"


def test_a_passing_design_only_improves_with_less_material(pool, tmp_path):
    passing = tee(-5, 5, 0)
    # a slimmer column still holds it up with less PLA; a thicker plate passes too, but that isn't better
    thicker = {"action": "replace_op", "id": "plate",
               "op": {"op": "box", "id": "plate", "size": [60, 150, 9], "at": [0, 0, 30.5], "centered": True}}
    result = review(passing, FakeChat(recs(thicker, column(16))), pool, tmp_path, rounds=1, use_render=False)
    assert result.baseline.first_failure == "passed"
    assert [f.verdict for f in result.fixes] == ["improves", "no_gain"]
    assert result.fixes[0].after.grams < result.baseline.grams < result.fixes[1].after.grams


def test_a_failing_recommender_still_returns_the_baseline(pool, tmp_path):
    info = {"tokens_in": 10, "tokens_out": 5, "seconds": 1.0, "retries": 1, "fixed": [], "valid_raw": False}
    result = review(tee(), FakeChat(LLMError("invalid twice", info)), pool, tmp_path, use_render=False)
    assert result.fixes == [] and result.best_template is None and result.stopped == "recommender failed"
    assert result.error.startswith("recommender failed: invalid twice")
    # the first call and its retry
    assert result.qwen_calls == 2 and result.baseline.first_failure == "stable"


def test_the_collision_report_names_each_piece_its_overlap_and_the_nearest_device_face():
    assert collision_report(blocks(), HEAVY_GX10, 0.5) == (
        "collision 46,000 mm3 in all; "
        "op 'base' overlaps the device by 30,000 mm3 at x -75..75, y -20..20, z 0..5 mm, nearest its -Z face (bottom), "
        "across its full x; "
        "op 'block' overlaps the device by 18,000 mm3 at x 55..75, y -10..10, z 0..45 mm, nearest its +X face (right)"
    )
    # the same part with the device turned 90 deg about Z: the block now hits the device's front, in its own frame
    turned = collision_report(blocks(90), HEAVY_GX10, 0.5)
    assert "op 'base' overlaps the device by 30,000 mm3 at x -20..20, y -75..75, z 0..5 mm, nearest its -Z face " \
           "(bottom), across its full y" in turned
    assert "op 'block' overlaps the device by 18,000 mm3 at x -10..10, y -75..-55, z 0..45 mm, nearest its -Y face (front)" in turned
    # no overlap, no report
    assert collision_report(tee(-5, 5, 0), HEAVY_GX10, 0.5) == ""


def test_a_slab_through_the_middle_is_not_given_a_face():
    # a 4 mm wall standing in the device's center plane, as tall and deep as the device
    wall = DesignTemplate.model_validate({
        "strategy": "wall", "params": [{"name": "t", "min": 3, "max": 5, "default": 4, "unit": "mm"}], "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
        "ops": [{"op": "box", "id": "wall", "size": ["$t", 160, 60], "at": [0, 0, 25], "centered": True}], "output": "wall",
    })
    assert collision_report(wall, HEAVY_GX10, 0.5) == (
        "collision 30,600 mm3 in all; op 'wall' overlaps the device by 30,600 mm3 at x -2..2, y -75..75, z 0..51 mm, "
        "through the device's middle, across its full y and z"
    )


def test_a_colliding_design_sends_the_collision_report_to_the_recommender(pool, tmp_path):
    fake = FakeChat(recs(WONT_APPLY))
    result = review(blocks(), fake, pool, tmp_path, rounds=1, use_render=False)
    first = result.rounds[0]
    assert result.baseline.first_failure == "collision"
    # the base is the same in every sample; the block shrinks to the sweep's best width
    assert first.collision_report.startswith("collision ")
    assert "op 'base' overlaps the device by 30,000 mm3 at x -75..75, y -20..20, z 0..5 mm, nearest its -Z face " \
           "(bottom), across its full x" in first.collision_report
    assert "op 'block' overlaps the device by" in first.collision_report
    assert ("Where it collides, measured by the checker (device frame: origin at the device's bottom-face center, "
            f"+Z up): {first.collision_report}") in fake.user(0)


def test_the_sweep_proposes_a_set_range_past_the_bound_that_tracks_the_miss(pool, tmp_path):
    # bigger shifts tip it over further, so the sweep's own samples say: look below 30 (and not below 0)
    fake = FakeChat(recs(NO_GAIN))
    result = review(tee(), fake, pool, tmp_path, rounds=1, sweep_fixes=True)
    (rnd,) = result.rounds
    assert rnd.collision_report is None
    sweep_fix = next(f for f in rnd.fixes if f.source == "sweep")
    qwen_fix = next(f for f in rnd.fixes if f.source == "qwen")
    assert sweep_fix.change.model_dump() == {"action": "set_range", "name": "shift", "min": 0.0, "max": 30.0}
    assert sweep_fix.verdict == "proven_fix" and sweep_fix.evidence == "check:stable"
    assert "shift tracks the stable miss" in sweep_fix.issue and qwen_fix.verdict == "no_gain"
    assert rnd.applied == sweep_fix and result.stopped == "passes"
    assert result.chain.endswith("round 1: proven_fix (sweep)")
    # sweep fixes cost no Qwen call
    assert result.qwen_calls == 1 and len(fake.calls) == 1
    spec = importlib.util.spec_from_file_location("review_design_script", ROOT / "scripts" / "review_design.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert "[proven_fix] (sweep) set_range shift [0, 30]" in script.fix_line(sweep_fix)
    assert "[no_gain] (qwen) set_range shift [50, 100]" in script.fix_line(qwen_fix)
    ReviewResult.model_validate_json(result.model_dump_json())


def test_a_sweep_fix_searches_above_the_range_when_bigger_values_do_better(pool, tmp_path):
    # the mirror image: shift in [-100, -30], so it looks above -30, and the range stays on its side of zero
    result = review(tee(-100, -30, -80), FakeChat(recs(WONT_APPLY)), pool, tmp_path, rounds=1, sweep_fixes=True)
    sweep_fix = next(f for f in result.fixes if f.source == "sweep")
    assert (sweep_fix.change.min, sweep_fix.change.max) == (-30, 0) and sweep_fix.verdict == "proven_fix"


def test_source_defaults_to_qwen_and_sweep_and_seat_fixes_are_on_by_default_in_review():
    assert ReviewedFix.model_fields["source"].default == "qwen"
    params = inspect.signature(review_design).parameters
    assert params["sweep_fixes"].default is True and params["seat_fix"].default is True


def test_a_floating_device_gets_a_seat_fix_proven_next_to_qwens(pool, tmp_path):
    # the T's plate is 3 mm lower, so the device floats over it and fails 'supported'
    fake = FakeChat(recs(WONT_APPLY))
    result = review(tee(plate_z=29.5), fake, pool, tmp_path, rounds=1, use_render=False)
    (rnd,) = result.rounds
    assert rnd.baseline.first_failure == "supported" and "floats 3.00 mm above the part" in rnd.seat_note
    seat = next(f for f in rnd.fixes if f.source == "seat")
    assert seat.change.action == "set_pose" and seat.change.device_pose.at[2] == 32.05
    assert seat.change.device_pose.at[0] == "$shift" and seat.change.device_pose.rotate_deg == [0, 0, 0]
    # seated, it stands on the plate and now fails only where the T tips over
    assert seat.verdict == "improves" and seat.after.first_failure == "stable" and rnd.applied == seat
    assert result.chain.endswith("round 1: improves (seat)") and result.qwen_calls == 1


def test_the_seat_and_sweep_fixes_are_still_proven_when_qwen_fails(pool, tmp_path):
    info = {"tokens_in": 10, "tokens_out": 5, "seconds": 1.0, "retries": 1, "fixed": [], "valid_raw": False}
    result = review(tee(plate_z=29.5), FakeChat(LLMError("invalid twice", info)), pool, tmp_path, rounds=1,
                    use_render=False)
    (rnd,) = result.rounds
    assert rnd.error.startswith("recommender failed") and rnd.applied.source == "seat"
    assert result.stopped == "rounds used up" and result.best_template is not None


def test_separate_pieces_get_a_bridge_proven_next_to_qwens(pool, tmp_path):
    # two 60 x 60 boxes 4 mm apart, the device floating above them
    apart = DesignTemplate.model_validate({
        "strategy": "two boxes",
        "params": [{"name": "h", "min": 9, "max": 11, "default": 10, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 100], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "a", "size": [60, 60, "$h"], "at": [-32, 0, "$h / 2"], "centered": True},
            {"op": "box", "id": "b", "size": [60, 60, "$h"], "at": [32, 0, "$h / 2"], "centered": True},
            {"op": "union", "id": "both", "a": "a", "b": "b"},
        ],
        "output": "both",
    })
    result = review(apart, FakeChat(recs(WONT_APPLY)), pool, tmp_path, rounds=1, bridge_fix=True, use_render=False)
    (rnd,) = result.rounds
    assert rnd.baseline.first_failure == "valid_solid" and rnd.bridge_note.startswith("2 pieces; the closest two")
    bridge = next(f for f in rnd.fixes if f.source == "bridge")
    assert bridge.change.action == "insert_ops" and bridge.verdict == "improves"
    # it builds now; what's left is the device floating above it
    assert bridge.after.first_failure == "supported" and rnd.applied == bridge
    assert result.chain.endswith("round 1: improves (bridge)")
