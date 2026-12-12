"""Print reports for passed designs and reviews: the placed STL (and 3MF), checked for printing, cached on disk."""

import json
import logging
import threading
from pathlib import Path

from api import review, store
from checks.print_ready import PrintReport, check_placed, load, place, twin_newer, write_placed
from twins.models import LIBRARY, ConstraintSheet, DeviceTwin
from twins.tmp import find_twin

log = logging.getLogger(__name__)
# one report at a time, so two requests for the same design don't write its files at once
_lock = threading.Lock()


class NotFound(Exception):
    """No STL to check; the message says why."""


def _twin(twin_id: str | None) -> DeviceTwin | None:
    # a library twin, or one typed in for the design's run; None for a part with no device
    return find_twin(twin_id)


def _folder(stl: Path) -> Path:
    # next to the STL when it's in ARTIFACT_DIR; replay assets in fixtures/ are in git, so theirs go to artifacts/print/
    artifacts = store.artifact_dir().resolve()
    return stl.parent if stl.resolve().is_relative_to(artifacts) else artifacts / "print"


def _twin_mtime(twin: DeviceTwin | None) -> float:
    path = LIBRARY / f"{twin.id}.json" if twin is not None else None
    return path.stat().st_mtime if path is not None and path.is_file() else 0.0


def _report(
    key: str,
    stl: Path,
    sheet: ConstraintSheet | None,
    sheet_from: str | None,
    twin: DeviceTwin | None,
    grams_est: float | None,
    overhang_frac_check: float | None,
) -> tuple[PrintReport, Path]:
    folder = _folder(stl)
    cached = folder / f"{key}_print.json"
    # a new STL or a changed twin file makes the cached report stale
    newest = max(stl.stat().st_mtime, _twin_mtime(twin))
    with _lock:
        if cached.is_file() and cached.stat().st_mtime >= newest and (folder / f"{key}_print.stl").is_file():
            try:
                return PrintReport.model_validate_json(cached.read_text(encoding="utf-8")), folder
            except ValueError:
                log.warning("cached print report %s is unreadable; making it again", cached)
        mesh, moved = place(load(stl))
        rep = check_placed(
            mesh, moved, sheet, name=f"{key}_print.stl", design_id=key, sheet_from=sheet_from, grams_est=grams_est,
            overhang_frac_check=overhang_frac_check, twin=twin,
        )
        _, three_mf, note = write_placed(mesh, folder, f"{key}_print")
        rep.three_mf, rep.three_mf_note = three_mf is not None, note
        rep.twin_newer_than_design = twin_newer(stl, twin)
        cached.write_text(rep.model_dump_json(indent=1), encoding="utf-8")
        return rep, folder


def design_report(design_id: str) -> tuple[PrintReport, Path]:
    """The design's print report and the folder its placed files are in."""
    stl = store.find_stl(design_id)
    if stl is None:
        raise NotFound("no STL for this design: only passed designs have meshes")
    record = store.design_record(design_id) or {}
    sheet = ConstraintSheet.model_validate(record["sheet"]) if record.get("sheet") else None
    report = record.get("report") or {}
    return _report(
        design_id, stl, sheet, f"run {record['run_id']}" if sheet is not None else None,
        _twin(record.get("device_id") or (sheet.device_id if sheet is not None else None)),
        report.get("grams_est"), report.get("overhang_frac"),
    )


def review_report(review_id: str) -> tuple[PrintReport, Path]:
    stl = review.file_path(review_id, ".stl")
    if stl is None or not stl.is_file():
        raise NotFound("no STL for this review: only a review that found a better design has one")
    saved_path = review.file_path(review_id, ".json")
    saved = json.loads(saved_path.read_text(encoding="utf-8")) if saved_path.is_file() else {}
    sheet = ConstraintSheet.model_validate(saved["sheet"]) if saved.get("sheet") else None
    # the STL is the end of the chain, so its checker estimate is the final measure's grams
    final = saved.get("final") or {}
    return _report(
        review_id, stl, sheet, f"review {review_id}" if sheet is not None else None, _twin(saved.get("twin_id")),
        final.get("grams"), None,
    )

