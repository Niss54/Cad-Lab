"""WebSocket events on /ws/runs/{id} (frozen, see CALIPER_02 §11)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from checks.report import CheckReport
from grammar.patch import RecommendationSet
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet


class _Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    run_id: str
    # seconds since the run started
    t: float


class SpecReadyEvent(_Event):
    type: Literal["spec_ready"] = "spec_ready"
    sheet: ConstraintSheet


class DesignerStartedEvent(_Event):
    type: Literal["designer_started"] = "designer_started"
    designer_id: int
    hint: str


class TemplateReadyEvent(_Event):
    type: Literal["template_ready"] = "template_ready"
    designer_id: int
    template: DesignTemplate


class CompileFailedEvent(_Event):
    type: Literal["compile_failed"] = "compile_failed"
    designer_id: int
    error: str


class SweepProgressEvent(_Event):
    type: Literal["sweep_progress"] = "sweep_progress"
    designer_id: int
    evaluated: int
    passed: int
    total: int


class CandidatePassedEvent(_Event):
    type: Literal["candidate_passed"] = "candidate_passed"
    designer_id: int
    design_id: str
    report: CheckReport
    stl_url: str


class RepairStartedEvent(_Event):
    type: Literal["repair_started"] = "repair_started"
    designer_id: int
    summary: str
    # 1 for the first repair of this designer's lineage, then 2
    attempt: int


class DesignerDeadEvent(_Event):
    type: Literal["designer_dead"] = "designer_dead"
    designer_id: int
    reason: str


class RunDoneEvent(_Event):
    type: Literal["run_done"] = "run_done"
    # design ids, in the order they passed
    winners: list[str]


# the two CALIPER_08 events, exactly as search/loop.py emits them (approved frozen change)
class RecommendationsReadyEvent(_Event):
    type: Literal["recommendations_ready"] = "recommendations_ready"
    designer_id: int
    # 1 for the designer's first fix, then 2, ...
    iteration: int
    recs: RecommendationSet


class TryInfo(BaseModel):
    """One fix the loop tried in an iteration, for the UI's Suggestions list."""

    # who proposed it: an exact fix, or one of Qwen's patches
    source: Literal["pose", "seat", "bridge", "sweep", "qwen"]
    action: str
    # what it changes or why, in plain words
    summary: str
    outcome: Literal["kept", "no_gain", "bad_patch"]
    # the design's state before and after the try ("" when it wasn't swept)
    before: str = ""
    after: str = ""


class IterationDoneEvent(_Event):
    type: Literal["iteration_done"] = "iteration_done"
    designer_id: int
    iteration: int
    # the lineage's best report after this iteration
    report: CheckReport
    # the renders the recommender looked at
    png_urls: list[str]
    # whether one of the recommended patches was kept
    kept: bool
    # every fix tried in this iteration, in the order tried; older recordings don't have it
    tries: list[TryInfo] = []


class TelemetryEvent(_Event):
    type: Literal["telemetry"] = "telemetry"
    # percentages are 0-100, like nvidia-smi and psutil report them
    # None when nvidia-smi gave no reading
    gpu_util: float | None
    tok_per_s: float
    cpu_cores: list[float]
    checks_per_s: float
    mem_used_gb: float


Event = Annotated[
    SpecReadyEvent
    | DesignerStartedEvent
    | TemplateReadyEvent
    | CompileFailedEvent
    | SweepProgressEvent
    | CandidatePassedEvent
    | RepairStartedEvent
    | DesignerDeadEvent
    | RunDoneEvent
    | RecommendationsReadyEvent
    | IterationDoneEvent
    | TelemetryEvent,
    Field(discriminator="type"),
]

_EVENT = TypeAdapter(Event)


def parse_event(text: str | bytes) -> Event:
    """Parse one JSON event, e.g. one line of a .jsonl run."""
    return _EVENT.validate_json(text)
