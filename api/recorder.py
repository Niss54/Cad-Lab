"""Writes what a run produced to SQLite so GET /runs/{id} has it (live runs and replays alike)."""

import json

from api import store
from api.events import (
    CandidatePassedEvent,
    DesignerStartedEvent,
    IterationDoneEvent,
    SpecReadyEvent,
    TemplateReadyEvent,
)


class Recorder:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.hints: dict[int, str] = {}
        self.templates: dict[int, str] = {}

    def see(self, event) -> None:
        if isinstance(event, SpecReadyEvent):
            store.set_constraint(self.run_id, event.sheet.model_dump_json())
        elif isinstance(event, DesignerStartedEvent):
            self.hints[event.designer_id] = event.hint
        elif isinstance(event, TemplateReadyEvent):
            # the latest template from a designer is the one that went on to pass
            self.templates[event.designer_id] = event.template.model_dump_json()
        elif isinstance(event, IterationDoneEvent):
            # a designer's best design after each iteration, passed or not, so its files can be downloaded;
            # a kept fix sends its template_ready just before this, so the latest template is the one checked.
            # Its id is the loop's own name for that iteration (search/loop.py design_id), which the UI rebuilds
            report = event.report
            design_id = f"{self.run_id}-d{event.designer_id:02d}i{event.iteration}"
            sample_id = report.sample_id or f"{design_id}-best"
            store.save_design(
                design_id,
                self.run_id,
                # only candidate_passed marks a design passed, so a winner is never counted twice
                status="checked",
                hint=self.hints.get(event.designer_id),
                template_json=self.templates.get(event.designer_id),
            )
            store.save_sample(sample_id, design_id, json.dumps(report.params))
            stl = store.find_stl(design_id)
            store.save_report(sample_id, report.passed, report.score, report.model_dump_json(), str(stl) if stl else None)
        elif isinstance(event, CandidatePassedEvent):
            report = event.report
            stl = store.find_stl(event.design_id)
            store.save_design(
                event.design_id,
                self.run_id,
                status="passed",
                hint=self.hints.get(event.designer_id),
                template_json=self.templates.get(event.designer_id),
            )
            store.save_sample(report.sample_id, event.design_id, json.dumps(report.params))
            store.save_report(
                report.sample_id, report.passed, report.score, report.model_dump_json(), str(stl) if stl else None
            )
