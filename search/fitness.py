"""Ranking key for samples: more hard checks passed, then a smaller miss, then the objective."""

import math
import re
from dataclasses import dataclass

from checks.report import CheckReport, sizes_miss

# the hard checks, in the order run_checks runs them
HARD_CHECKS = (
    "valid_solid", "bed_fit", "sizes", "collision", "clearance", "supported", "orientation", "retained", "ports_open",
    "stable", "printable",
)
# reasons that are notes, not failures
_NOTE = re.compile(r"^device mass unknown|^port \S+ is not on the \S+ twin|^support face: ")
_EXCEPTION = re.compile(r"^(could not start: |[A-Za-z_.]*(Error|Exception|ProcessPool)\b)")
# the steps run_checks takes after the device checks; a crash in one of them right after bed_fit can
# only be a part with no device, since with a device collision has a value by then
_AFTER_DEVICE = re.compile(r"^(mesh|stable|printable|material) check failed: ")


@dataclass(frozen=True)
class FirstFailure:
    # hard checks passed before it (checks that don't apply count as passed; len(HARD_CHECKS) = passed all)
    index: int
    # a HARD_CHECKS name, or "passed", "timeout", "error"
    check: str
    # how big the miss was, in the check's own units; 0 if passed, inf when there's no number
    violation: float
    reason: str


def _num(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def _violation(check: str, r: CheckReport, text: str) -> float:
    if check == "bed_fit":
        over = [float(v) for v in re.findall(r"over by ([\d.]+) mm", text)]
        return sum(over) if over else math.inf
    if check == "collision":
        return r.collision_mm3
    if check == "clearance":
        need = _num(r"need at least ([\d.]+) mm", text)
        return max(0.0, need - r.min_clearance_mm) if need is not None else math.inf
    if check == "supported":
        got, need = _num(r"= ([\d.]+)% of", text), _num(r"\(need ([\d.]+)%\)", text)
        return max(0.0, need - got) if got is not None and need is not None else math.inf
    if check == "retained":
        # how far short of each requirement, in percent of it, summed: a support face's area share,
        # and a rest's contact area and height
        pairs = [(float(got), float(need)) for got, need in re.findall(r"\(([\d.]+)% contact, need ([\d.]+)%\)", text)]
        rest = r"([\d.]+) mm2 contact, top of contact ([\d.]+) mm up; need ([\d.]+) mm2 and ([\d.]+) mm"
        for area, top, need_area, need_top in re.findall(rest, text):
            pairs += [(float(area), float(need_area)), (float(top), float(need_top))]
        return sum(100 * max(0.0, 1 - got / need) for got, need in pairs if need > 0) if pairs else math.inf
    if check == "orientation":
        # degrees past the allowed band around the requested tilt
        wanted, tol = _num(r"wanted ([\d.]+) ", text), _num(r"\+/- ([\d.]+)", text)
        return max(0.0, abs(r.tilt_deg - wanted) - tol) if wanted is not None and tol is not None else math.inf
    if check == "ports_open":
        blocked = [float(v) for v in re.findall(r"blocks \S+ \(([\d.]+) mm3\)", text)]
        return sum(blocked) if blocked else math.inf
    if check == "stable":
        # how far the center of mass is from the "2 mm inside the floor contact" line
        need = _num(r"\(need ([\d.]+) mm inside\)", text)
        outside, inside = _num(r"is ([\d.]+) mm outside", text), _num(r"only ([\d.]+) mm inside", text)
        if need is None or (outside is None and inside is None):
            return math.inf
        return need + outside if outside is not None else need - inside
    if check == "size":
        off = _num(r"\(off by ([\d.]+) mm\)", text)
        return off if off is not None else math.inf
    if check == "sizes":
        return sizes_miss(r.sizes_match or [])
    if check == "printable":
        limit = _num(r"\(limit ([\d.]+)%\)", text)
        return r.overhang_frac - limit / 100 if limit is not None else math.inf
    return math.inf


def first_failure(r: CheckReport) -> FirstFailure:
    if r.passed:
        return FirstFailure(len(HARD_CHECKS), "passed", 0.0, "")
    fails = [x for x in r.reasons if not _NOTE.search(x)]
    text = "; ".join(fails)
    if not r.valid_solid:
        if text.startswith("timeout after"):
            return FirstFailure(0, "timeout", math.inf, text)
        if " check failed: " in text or _EXCEPTION.search(text):
            return FirstFailure(0, "error", math.inf, text)
        return FirstFailure(0, "valid_solid", math.inf, text)

    if r.size_ok is False:
        # a part with no device that isn't the size asked for: it built and fits the bed, so two checks passed
        return FirstFailure(HARD_CHECKS.index("sizes"), "size", _violation("size", r, text), text)
    if r.sizes_ok() is False:
        # matches your sizes: it built and fits the bed, then a size the request gives is off
        return FirstFailure(HARD_CHECKS.index("sizes"), "sizes", _violation("sizes", r, text), text)

    # run_checks stops at the first failure, so it's the last check that has a value; the device checks
    # of a part with no device never have one, so they're skipped over like any check that doesn't apply
    ran = [
        r.bed_ok, r.sizes_match, r.collision_mm3, r.min_clearance_mm, r.supported, r.tilt_deg, r.retained,
        r.ports_blocked, r.stable, r.overhang_frac,
    ]
    last = max((i + 1 for i, v in enumerate(ran) if v is not None), default=0)
    if last == HARD_CHECKS.index("bed_fit") and r.bed_ok and not text.startswith("sizes check failed"):
        # no size was asked for, so the sizes step counts as passed, like any check that doesn't apply
        last = HARD_CHECKS.index("sizes")
    if " check failed: " in text or last == 0:
        if last <= HARD_CHECKS.index("sizes") and _AFTER_DEVICE.search(text):
            # no device: collision to ports_open don't apply and count as passed
            last = HARD_CHECKS.index("ports_open")
        # the check after the last one that ran crashed
        return FirstFailure(last + 1, "error", math.inf, text)
    check = HARD_CHECKS[last]
    return FirstFailure(last, check, _violation(check, r, text), text)


def fitness(report: CheckReport) -> tuple[int, float, float]:
    """Sort key, higher is better: (hard checks passed in order, -violation, score or 0)."""
    ff = first_failure(report)
    return ff.index, -ff.violation, report.score or 0.0
