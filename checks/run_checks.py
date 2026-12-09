"""run_checks: compile one param sample and run the §8 checks against the twin."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

import cadquery as cq

from checks.geometry import (
    FACE_NAMES,
    REST_MIN_HEIGHT_MM,
    REST_MIN_MM2,
    RETAIN_MIN_FRAC,
    SUPPORT_MIN_FRAC,
    TILT_TOL_DEG,
    TOUCH_MM3,
    bbox_mm,
    bed_fit_reason,
    blocked_ports,
    clearance_mm,
    collision_side,
    compile_part,
    face_contacts,
    size_reason,
    overlap,
    place,
    support_contact,
    tessellate,
    tilt_deg,
)
from checks.printability import overhang_fraction
from checks.report import CheckReport
from checks.sizes import match_sizes, sizes_reason
from checks.stability import PLA_G_PER_CM3, check_stability
from grammar.compile import resolve_params
from grammar.schema import DesignTemplate
from twins.models import ConstraintSheet, DeviceTwin


class _Clock:
    def __init__(self) -> None:
        self.times: dict[str, float] = {}
        self.current = "setup"

    @contextmanager
    def __call__(self, name: str) -> Iterator[None]:
        self.current = name
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.times[name] = time.perf_counter() - t0


# keep this a plain top-level function so ProcessPoolExecutor can pickle it
def run_checks(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin | None,
    sheet: ConstraintSheet,
) -> CheckReport:
    # twin is None for a part that fits no device (sheet.device_id "none"): the device checks are skipped
    return run_checks_timed(template, params, twin, sheet)[0]


def run_checks_timed(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin | None,
    sheet: ConstraintSheet,
) -> tuple[CheckReport, dict[str, float]]:
    """run_checks plus seconds spent in each check."""
    clock = _Clock()
    report = _empty_report(template, params)
    try:
        report.passed = _run(template, params, twin, sheet, report, clock)
    except Exception as e:
        # a check crashed (bad pose expression, OpenCascade error...): report it, never raise
        report.passed = False
        report.reasons.append(f"{clock.current} check failed: {type(e).__name__}: {e}")
    return report, clock.times


def _empty_report(template: DesignTemplate, params: dict[str, float]) -> CheckReport:
    # record the full param set the part was built with (defaults filled in) when we can
    try:
        values = resolve_params(template, params)
    except (ValueError, AttributeError, TypeError):
        values = params
    try:
        return CheckReport(params=values, valid_solid=False, passed=False)
    except ValueError:
        return CheckReport(params={}, valid_solid=False, passed=False)


def _fail(report: CheckReport, reason: str) -> bool:
    report.reasons.append(reason)
    return False


def _run(
    template: DesignTemplate,
    params: dict[str, float],
    twin: DeviceTwin | None,
    sheet: ConstraintSheet,
    r: CheckReport,
    clock: _Clock,
) -> bool:
    # each hard check stops the run on failure; checks that never run stay None
    with clock("compile"):
        part, error = compile_part(template, params, twin, sheet)
    if part is None:
        return _fail(r, error)
    r.valid_solid = True
    r.bbox_mm = bbox_mm(part)
    r.volume_mm3 = float(part.Volume())

    with clock("bed_fit"):
        reason = bed_fit_reason(r.bbox_mm, sheet.bed_mm)
    r.bed_ok = reason is None
    if reason:
        return _fail(r, reason)

    if sheet.sizes:
        # matches your sizes: every size the request gives, on the matching feature or the outer box
        with clock("sizes"):
            r.sizes_match = match_sizes(part, sheet.sizes, twin)
        if not r.sizes_ok():
            return _fail(r, sizes_reason(r.sizes_match))

    if twin is None:
        # a part that fits no device: collision to ports_open don't apply, so their fields stay None.
        # When the request names the part's outer sizes, the part has to have them
        if sheet.part_size_mm:
            reason = size_reason(r.bbox_mm, sheet.part_size_mm)
            r.size_ok = reason is None
            if reason:
                return _fail(r, reason)
        return _part_checks(part, None, None, sheet, r, clock)

    with clock("place_twin"):
        placed = place(template, params, twin, sheet.clearance_mm)

    with clock("collision"):
        vol, inter = overlap(part, placed.body)
        side = collision_side(placed.body, inter) if vol > TOUCH_MM3 else ""
    r.collision_mm3 = vol
    if vol > TOUCH_MM3:
        return _fail(r, f"collision {vol:.0f} mm3 {side} (limit {TOUCH_MM3:g} mm3)")

    if sheet.part_type in ("enclosure", "clip"):
        with clock("clearance"):
            gap = clearance_mm(part, placed)
        r.min_clearance_mm = gap
        if gap < sheet.clearance_mm - 1e-6:
            return _fail(r, f"clearance {gap:.2f} mm, need at least {sheet.clearance_mm:g} mm")

    if sheet.part_type in ("stand", "mount"):
        # a pose that turns the twin's support face away from down rests the device on another face
        if placed.support_note:
            r.reasons.append(placed.support_note)
        with clock("supported"):
            area, face_area = support_contact(part, placed.support)
        frac = area / face_area if face_area > 0 else 0.0
        r.supported = frac >= SUPPORT_MIN_FRAC
        if not r.supported:
            return _fail(
                r,
                f"not supported: contact {area:.0f} mm2 = {frac:.1%} of the {placed.support_face} face "
                f"(need {SUPPORT_MIN_FRAC:.0%})",
            )

    # the angle comes before retained: which faces point down (and need holding) depends on it
    wanted = sheet.orientation.tilt_deg
    if wanted is not None:
        with clock("orientation"):
            r.tilt_deg = tilt_deg(placed)
        if abs(r.tilt_deg - wanted) > TILT_TOL_DEG:
            return _fail(r, f"tilt {r.tilt_deg:.1f} deg, wanted {wanted:g} +/- {TILT_TOL_DEG:g}")

    if sheet.part_type in ("stand", "mount"):
        # resting on its support face isn't enough: a leaning device also needs its back held
        with clock("retained"):
            contacts = face_contacts(part, placed)
        misses = []
        for c in contacts:
            name = f"{FACE_NAMES[c.face]} ({c.face}) face"
            if c.face == placed.support_face:
                frac = c.area_mm2 / c.face_area_mm2 if c.face_area_mm2 > 0 else 0.0
                if frac < RETAIN_MIN_FRAC:
                    misses.append(f"{name} not supported ({frac:.1%} contact, need {RETAIN_MIN_FRAC:.0%})")
            elif c.area_mm2 < REST_MIN_MM2 or c.top_mm < REST_MIN_HEIGHT_MM:
                misses.append(
                    f"{name}: {c.area_mm2:.0f} mm2 contact, top of contact {c.top_mm:.0f} mm up; "
                    f"need {REST_MIN_MM2:.0f} mm2 and {REST_MIN_HEIGHT_MM:.0f} mm"
                )
        r.retained = not misses
        if misses:
            r.reasons += misses
            return False

    with clock("ports_open"):
        blocked, missing = blocked_ports(part, placed.keepouts, sheet.open_ports)
    r.ports_blocked = [pid for pid, _ in blocked]
    r.reasons += [f"port {pid} is not on the {twin.id} twin, skipped" for pid in missing]
    if blocked:
        for pid, vol in blocked:
            r.reasons.append(f"blocks {pid} ({vol:.0f} mm3)")
        return False

    return _part_checks(part, placed.body, twin.mass_g, sheet, r, clock)


def _part_checks(
    part: cq.Shape,
    device_body: cq.Shape | None,
    device_mass_g: float | None,
    sheet: ConstraintSheet,
    r: CheckReport,
    clock: _Clock,
) -> bool:
    """The checks on the part alone; device_body is None when no device stands on it."""
    # stability and printability share one mesh of the part
    with clock("mesh"):
        points, tris = tessellate(part)

    if sheet.must_be_stable:
        with clock("stable"):
            st = check_stability(part, points, tris, device_body, device_mass_g)
        r.stable = st.stable
        r.reasons += st.notes
        if not st.stable:
            return _fail(r, st.reason)

    with clock("printable"):
        frac = overhang_fraction(points, tris)
    r.overhang_frac = frac
    if frac > sheet.max_overhang_frac:
        return _fail(
            r,
            f"overhang {frac:.1%} of the surface faces down more than 45 degrees "
            f"(limit {sheet.max_overhang_frac:.0%})",
        )

    with clock("material"):
        # solid part, infill not modeled
        r.grams_est = r.volume_mm3 / 1000 * PLA_G_PER_CM3
        r.score = -r.grams_est if sheet.objective == "min_material" else r.volume_mm3
    return True
