import asyncio
import re

import pytest

pytest.importorskip("cadquery")

from agents.designer import NO_TWIN  # noqa: E402
from agents.spec_agent import GeneralSpec  # noqa: E402
from checks.pool import make_pool  # noqa: E402
from grammar.patch import RecommendationSet  # noqa: E402
from llm.client import LLMError  # noqa: E402
from search.free_part import generate_free_part  # noqa: E402
from search.loop import run_design  # noqa: E402
from twins.models import NO_DEVICE, ConstraintSheet, load_twin  # noqa: E402

SHEET = ConstraintSheet(
    part_type="object", device_id=NO_DEVICE, orientation={"tilt_deg": None, "face_up": "+Z"}, open_ports=[],
    must_be_stable=True, objective="min_material", notes="A drinking cup",
)
DEVICE_FIELDS = ("collision_mm3", "min_clearance_mm", "supported", "retained", "tilt_deg", "ports_blocked")


def cup(wall: float = 2.0) -> dict:
    # a cylinder with a smaller one cut out of its top: open upward, flat bottom, nothing overhangs
    return {
        "strategy": "straight cup",
        "params": [{"name": "r", "min": 25, "max": 40, "default": 32, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "cylinder", "id": "body", "radius": "$r", "height": 80, "axis": "Z", "at": [0, 0, 40]},
            {"op": "cylinder", "id": "hollow", "radius": f"$r - {wall}", "height": 80, "axis": "Z", "at": [0, 0, 43]},
            {"op": "cut", "id": "cup", "a": "body", "b": "hollow"},
        ],
        "output": "cup",
    }


def two_pieces() -> dict:
    # two posts that don't touch: not one solid until something joins them
    return {
        "strategy": "two posts",
        "params": [{"name": "h", "min": 20, "max": 40, "default": 30, "unit": "mm"}],
        "device_pose": {"at": [0, 0, 0], "rotate_deg": [0, 0, 0]},
        "ops": [
            {"op": "box", "id": "left", "size": [20, 20, "$h"], "at": [-20, 0, "$h / 2"], "centered": True},
            {"op": "box", "id": "right", "size": [20, 20, "$h"], "at": [20, 0, "$h / 2"], "centered": True},
            {"op": "union", "id": "both", "a": "left", "b": "right"},
        ],
        "output": "both",
    }


SPEC = {
    "part": "drinking cup", "purpose": "A drinking cup that stands on a table", "clear": True, "device_kind": "none",
    "device_id": None, "device_name": None, "device_width": None, "device_height": None, "device_thickness": None,
    "sizes": [], "missing_info": [], "part_type": "object", "tilt_deg": None, "face_up": "+Z", "open_ports": [],
    "must_be_stable": True, "objective": "min_material", "bed": None, "notes": "",
}
# what the fake ideas call answers, as many as it is asked for
IDEAS = [f"cup shape {c}: a cup built its own way, number {c}" for c in "abcdefghijklmnop"]


class FakeChat:
    """Stands in for llm.client.chat_json: one scripted reply per model type, every call remembered."""

    def __init__(self, template: dict, spec: dict | Exception = SPEC) -> None:
        self.replies = {"DesignTemplate": template, "GeneralSpec": spec,
                        "RecommendationSet": LLMError("no recommender in this test", {}), "IdeaSet": IDEAS}
        self.calls: list[dict] = []

    async def __call__(self, messages, model_cls, schema=None, temperature=0.7, max_tokens=2048, images=None, fixup=None):
        name = "RecommendationSet" if issubclass(model_cls, RecommendationSet) else model_cls.__name__
        self.calls.append({"model": name, "messages": messages})
        reply = self.replies[name]
        if name == "IdeaSet" and isinstance(reply, list):
            k = int(re.search(r"Write exactly (\d+) ideas", messages[-1]["content"]).group(1))
            reply = {"ideas": reply[:k]}
        if isinstance(reply, Exception):
            raise reply
        data = fixup(reply)[0] if fixup is not None else reply
        info = {"tokens_in": 100, "tokens_out": 50, "seconds": 0.1, "retries": 0, "fixed": [], "valid_raw": True}
        return model_cls.model_validate(data), info

    def users(self, model: str) -> list[str]:
        return [c["messages"][-1]["content"] for c in self.calls if c["model"] == model]


@pytest.fixture(scope="module")
def pool():
    p = make_pool(2)
    yield p
    p.shutdown(wait=True)


def run(fake: FakeChat, pool, tmp_path, twin=None, **kw):
    events: list = []
    kw = {"n": 2, "max_iters": 2, "k": 8, "use_render": True, "sheet": SHEET, **kw}
    result = asyncio.run(
        run_design("a cup, 80 mm tall", twin, emit=events.append, chat=fake, pool=pool, artifact_dir=tmp_path, **kw)
    )
    return result, events


def test_a_part_with_no_device_runs_passes_and_gets_its_files(pool, tmp_path):
    fake = FakeChat(cup())
    result, events = run(fake, pool, tmp_path, hints=["straight cup: a plain cylinder", "tapered cup"], tell_request=True)
    assert len(result.winners) == 2 and result.sheet.device_id == NO_DEVICE
    assert [lin.hint for lin in result.lineages] == ["straight cup: a plain cylinder", "tapered cup"]
    # no sheet call: the general spec already wrote it
    assert [c["model"] for c in fake.calls] == ["DesignTemplate", "DesignTemplate"]
    user = fake.users("DesignTemplate")[0]
    assert f"Device twin:\n{NO_TWIN}" in user
    assert "The request, in the person's own words:\na cup, 80 mm tall" in user
    assert user.endswith("Strategy hint: straight cup: a plain cylinder")
    passed = next(e for e in events if getattr(e, "type", None) == "candidate_passed")
    report = passed.report
    assert report.passed and report.valid_solid and report.grams_est > 0
    # the device checks did not run: they are not applicable, which is not the same as passing
    assert all(getattr(report, name) is None for name in DEVICE_FIELDS)
    win = result.winners[0]
    assert (tmp_path / f"{win}.stl").stat().st_size > 0 and (tmp_path / f"{win}.png").stat().st_size > 0


def test_no_device_needs_its_sheet(pool, tmp_path):
    with pytest.raises(ValueError, match="needs its constraint sheet"):
        run(FakeChat(cup()), pool, tmp_path, sheet=None)


def test_separate_pieces_are_bridged_with_no_device_in_the_way(pool, tmp_path):
    result, _ = run(FakeChat(two_pieces()), pool, tmp_path, n=1, max_iters=3, use_render=False)
    lin = result.lineages[0]
    assert lin.iterations[0].first_failure == "valid_solid"
    kept = [t for it in lin.iterations[1:] for t in it.tries if t.outcome == "kept"]
    assert kept and kept[0].kind == "bridge"
    assert lin.status == "passed"


def test_a_run_with_no_hints_gets_qwens_ideas_for_its_own_request(pool, tmp_path):
    # no fixed list of stand shapes: one ideas call, about this request, gives each designer its idea
    gx10 = load_twin("gx10")
    sheet = SHEET.model_copy(update={"device_id": "gx10", "part_type": "stand"})
    fake = FakeChat(cup())
    result, _ = run(fake, pool, tmp_path, twin=gx10, sheet=sheet, n=2, max_iters=1, use_render=False)
    assert [lin.hint for lin in result.lineages] == IDEAS[:2]
    asked = fake.users("IdeaSet")
    assert len(asked) == 1 and asked[0].startswith("Request: a cup, 80 mm tall") and "Write exactly 2 ideas." in asked[0]
    user = fake.users("DesignTemplate")[0]
    assert user == (
        f"Constraint sheet:\n{sheet.model_dump_json()}\n\nDevice twin:\n{gx10.model_dump_json()}\n\n"
        f"Strategy hint: {IDEAS[0]}"
    )


def test_the_designers_get_plain_ways_to_build_it_when_the_ideas_call_fails(pool, tmp_path):
    fake = FakeChat(cup())
    fake.replies["IdeaSet"] = LLMError("no ideas", {})
    result, _ = run(fake, pool, tmp_path, n=2, max_iters=1, use_render=False)
    hints = [lin.hint for lin in result.lineages]
    assert len(set(hints)) == 2 and all("A drinking cup" in h or "the part" in h for h in hints)
    assert not any(w in " ".join(hints).lower() for w in ("stand", "cradle", "screen", "device"))


def test_generate_free_part_returns_the_best_template_and_its_own_report(pool, tmp_path):
    fake = FakeChat(cup())
    template, report = asyncio.run(generate_free_part(
        "a cup, 80 mm tall", n=2, max_iters=2, k=8, chat=fake, pool=pool, artifact_dir=str(tmp_path),
    ))
    assert template is not None and report is not None and report.passed
    assert all(getattr(report, name) is None for name in DEVICE_FIELDS)
    # the template's defaults are the sample the report is about
    assert report.params == {} or all(
        abs(report.params[p.name] - p.default) < 1e-9 for p in template.params if p.name in report.params
    )
    spec_call = fake.users("GeneralSpec")[0]
    assert "- (none)" in spec_call and spec_call.endswith("Request: a cup, 80 mm tall")
    assert fake.users("DesignTemplate")[0].count("The request, in the person's own words:") == 1


def test_generate_free_part_never_asks_and_never_picks_a_device(pool, tmp_path):
    # the spec wants a phone's sizes: the free-part path makes a part anyway, with no device
    asks = {**SPEC, "device_kind": "new", "device_name": "phone", "missing_info": ["the phone's size"]}
    GeneralSpec.model_validate(asks)
    template, report = asyncio.run(generate_free_part(
        "a stand for my phone", n=1, max_iters=1, k=8, chat=FakeChat(cup(), asks), pool=pool, artifact_dir=str(tmp_path),
    ))
    assert template is not None and report.passed and report.collision_mm3 is None


def test_generate_free_part_still_works_when_the_spec_call_fails(pool, tmp_path):
    fake = FakeChat(cup(), LLMError("no answer", {}))
    template, report = asyncio.run(generate_free_part(
        "a cup", n=1, max_iters=1, k=8, chat=fake, pool=pool, artifact_dir=str(tmp_path),
    ))
    assert template is not None and report.valid_solid


def test_generate_free_part_with_no_template_at_all(pool, tmp_path):
    fake = FakeChat(cup())
    fake.replies["DesignTemplate"] = LLMError("nothing valid", {})
    assert asyncio.run(generate_free_part(
        "a cup", n=1, max_iters=1, k=8, chat=fake, pool=pool, artifact_dir=str(tmp_path),
    )) == (None, None)
