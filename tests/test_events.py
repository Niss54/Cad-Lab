from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from api.events import CandidatePassedEvent, Event, RunDoneEvent, parse_event

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_events.jsonl"
TYPES = {
    "spec_ready", "designer_started", "template_ready", "compile_failed", "sweep_progress",
    "candidate_passed", "repair_started", "designer_dead", "run_done", "telemetry",
    "recommendations_ready", "iteration_done",
}
# the sample run predates CALIPER_08's two events
FIXTURE_TYPES = TYPES - {"recommendations_ready", "iteration_done"}


@pytest.fixture(scope="module")
def events():
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    return [parse_event(line) for line in lines]


def test_event_union_has_twelve_types():
    members = get_args(get_args(Event)[0])
    assert {m.model_fields["type"].default for m in members} == TYPES


def test_fixture_parses_and_round_trips(events):
    assert len(events) > 100
    for e in events:
        assert parse_event(e.model_dump_json()) == e


def test_fixture_is_one_run_sorted_by_t(events):
    assert len({e.run_id for e in events}) == 1
    ts = [e.t for e in events]
    assert ts == sorted(ts)


def test_fixture_covers_every_type_and_16_designers(events):
    assert {e.type for e in events} == FIXTURE_TYPES
    started = [e.designer_id for e in events if e.type == "designer_started"]
    assert sorted(started) == list(range(16))
    assert sorted({e.designer_id for e in events if hasattr(e, "designer_id")}) == list(range(16))


def test_fixture_candidates_and_run_done(events):
    passed = [e for e in events if isinstance(e, CandidatePassedEvent)]
    assert passed
    for e in passed:
        assert e.report.passed and e.report.design_id == e.design_id
        assert e.stl_url == f"/designs/{e.design_id}/stl"
    done = [e for e in events if isinstance(e, RunDoneEvent)]
    assert len(done) == 1 and events[-1] is done[0]
    assert done[0].winners == [e.design_id for e in passed]


def test_rejects_unknown_type():
    with pytest.raises(ValidationError):
        parse_event('{"type": "designer_exploded", "run_id": "r", "t": 1.0}')


def test_recordings_from_before_tries_still_load_and_new_ones_carry_them():
    import json

    # the committed replay loads whether or not it was recorded with tries in iteration_done
    lines = (FIXTURE.parent / "demo_run.jsonl").read_text(encoding="utf-8").splitlines()
    events = [parse_event(line) for line in lines if line.strip()]
    done = [e for e in events if e.type == "iteration_done"]
    assert any(e.type == "run_done" for e in events) and all(isinstance(e.tries, list) for e in done)
    assert all(t.source in ("pose", "seat", "bridge", "sweep", "qwen") for e in done for t in e.tries)
    if done:
        # an event from before the field has no tries and still parses; a new one carries them
        old = json.loads(done[0].model_dump_json())
        old.pop("tries")
        assert parse_event(json.dumps(old)).tries == []
        new = {**old, "tries": [{"source": "pose", "action": "set_pose", "summary": "turn about X", "outcome": "kept",
                                 "before": "orientation: tilt 90", "after": "passes"}]}
        assert parse_event(json.dumps(new)).tries[0].source == "pose"
