"""CheckReport: the result of checking one param sample (frozen, see CALIPER_02 §7.3)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_serializer


# a size the request gives matches within 2 mm, or 3% of it for a big one (checks/sizes.py)
SIZE_TOL_MM = 2.0
SIZE_TOL_FRAC = 0.03


def size_tolerance(mm: float) -> float:
    return max(SIZE_TOL_MM, SIZE_TOL_FRAC * mm)


class SizeMatch(BaseModel):
    """One size the request gives, measured on the built part (checks/sizes.py)."""

    model_config = ConfigDict(extra="forbid")

    what: str
    kind: str
    asked_mm: float
    # the closest matching feature's size; None when the part has no feature of that kind at all
    got_mm: float | None
    # which feature it was measured on, e.g. "outer size Z", "round hole", "gap between two walls"
    feature: str
    ok: bool


class CheckReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # run_checks doesn't know these; the sweep fills them in
    design_id: str = ""
    sample_id: str = ""
    params: dict[str, float]
    valid_solid: bool
    # None below means the check didn't run (checks stop at the first hard failure)
    bbox_mm: Annotated[list[float], Field(min_length=3, max_length=3)] | None = None
    bed_ok: bool | None = None
    # a part that fits no device, when the request names its outer sizes: it has them (approved additive change)
    size_ok: bool | None = None
    # "matches your sizes": every size the request gives, each within 2 mm or 3% on the matching feature or the
    # bounding box (additive change, request-fidelity); left out when the request gives no size
    sizes_match: list[SizeMatch] | None = None
    collision_mm3: float | None = None
    min_clearance_mm: float | None = None
    ports_blocked: list[str] | None = None
    supported: bool | None = None
    # stands and mounts: every device face that points down rests on the part (approved additive change)
    retained: bool | None = None
    # the device's angle to the desk: 90 = standing straight up (only when the sheet asks for a tilt)
    tilt_deg: float | None = None
    stable: bool | None = None
    overhang_frac: float | None = None
    volume_mm3: float | None = None
    grams_est: float | None = None
    passed: bool
    reasons: list[str] = []
    score: float | None = None

    @model_serializer(mode="wrap")
    def _no_size_check_no_key(self, handler):
        # a report with no size check is written exactly as it was before the fields existed
        data = handler(self)
        for key in ("size_ok", "sizes_match"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    def sizes_ok(self) -> bool | None:
        """True when every size the request gives matches, None when none was given or the check didn't run."""
        return None if self.sizes_match is None else all(m.ok for m in self.sizes_match)


def sizes_miss(matches: list[SizeMatch]) -> float:
    """How far off the sizes are in all, in mm past each one's tolerance (a missing feature counts its whole size)."""
    return sum(
        m.asked_mm if m.got_mm is None else max(0.0, abs(m.got_mm - m.asked_mm) - size_tolerance(m.asked_mm))
        for m in matches if not m.ok
    )
