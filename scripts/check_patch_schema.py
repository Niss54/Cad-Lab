"""Ask Qwen (llama-server :8001) for a RecommendationSet on the CP1 winner and check every patch applies."""
# usage, on the GX10 with llama-server already up (bash scripts/start_qwen.sh):
#   python scripts/check_patch_schema.py

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SYSTEM = """You review 3D-printable parametric designs.
A design is a DesignTemplate: params (name, min, max, default, unit) and ops built in order. Values are numbers or
expressions using $param, @dev.x / @dev.y / @dev.z (the device's size in mm) and @clear (the fit clearance).
The device sits at device_pose (rotated about world X, then Y, then Z, then moved to `at`).

Reply with a RecommendationSet: a one-line summary and exactly 3 recommendations, best first.
Each recommendation's `change` is ONE patch that code applies to the template:
- set_param {name, value}: change a param's default; stay inside its [min, max]
- set_range {name, min, max}: change a param's range
- add_param {param: {name, min, max, default, unit}}
- replace_op {id, op}: replace the op with that id; the new op keeps the same id
- insert_ops {after_id, ops}: insert new ops after an existing op; inserting after the output op makes the
  last new op the output
- remove_op {id}: only an op that no other op uses
- set_pose {device_pose}
Use only param names and op ids that exist. An op's target / a / b must name an earlier op.
`issue` must quote numbers from the check report. `evidence` is check:<check name>, render:<front|side|top|iso>
or spec. `kind` is fix (something fails), improve (it passes but could be better) or add_feature."""


def main() -> int:
    # heavy imports live here: spawned workers re-run this file's top level before the thread caps
    from checks.pool import N_WORKERS, make_pool
    from checks.run_checks import run_checks
    from grammar.patch import PatchError, RecommendationSet, apply_patch, recommendation_set_json_schema
    from grammar.schema import DesignTemplate
    from search.sweep import sweep
    from twins.models import ConstraintSheet, load_twin

    ap = argparse.ArgumentParser(description="Check Qwen's recommendations against the patch contract.")
    ap.add_argument("--template", default="grammar/examples/zenscreen_cradle_handwritten.json")
    ap.add_argument("--task", default="eval/fit_tasks/01_zenscreen_stand.json")
    ap.add_argument("--url", default="http://127.0.0.1:8001")
    ap.add_argument("--k", type=int, default=256)
    args = ap.parse_args()

    schema = recommendation_set_json_schema()
    print(f"RecommendationSet schema: {len(json.dumps(schema).encode('utf-8'))} bytes")

    # never start or restart llama-server from here; just check it's answering
    try:
        urllib.request.urlopen(f"{args.url}/health", timeout=5).read()
    except (urllib.error.URLError, OSError) as e:
        print(f"llama-server is not answering at {args.url} ({e}); start it with: bash scripts/start_qwen.sh")
        return 1

    template = DesignTemplate.model_validate_json((ROOT / args.template).read_text(encoding="utf-8"))
    task = json.loads((ROOT / args.task).read_text(encoding="utf-8"))
    twin = load_twin(task["device_id"])
    sheet = ConstraintSheet.model_validate(task["sheet"])

    # the CP1 winner: same template, task, k and seed as run_sweep.py
    pool = make_pool(N_WORKERS)
    try:
        result = sweep(template, twin, sheet, pool, k=args.k)
        pool = result.pool
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    current = template
    for name, value in result.best_params.items():
        current = apply_patch(current, {"action": "set_param", "name": name, "value": value})
    report = run_checks(current, {}, twin, sheet)
    tilt = f", tilt {report.tilt_deg:.1f} deg" if report.tilt_deg is not None else ""
    print(f"design: CP1 {'winner' if report.passed else 'closest sample'}, {report.grams_est or 0:.1f} g{tilt}")

    user = (
        f"Request: {task['request']}\n"
        f"Constraint sheet: {sheet.model_dump_json()}\n"
        f"Device: {twin.id}, {' x '.join(f'{v:g}' for v in twin.bbox_mm())} mm, ports "
        f"{[p.model_dump() for p in twin.ports]}\n"
        f"Current design (the best sample of a parameter sweep):\n{current.model_dump_json()}\n"
        f"Check report for it:\n{report.model_dump_json(exclude={'design_id', 'sample_id'})}\n"
        "Give 3 recommendations that would make this design better, as patches."
    )
    body = {
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "RecommendationSet", "schema": schema}},
        "chat_template_kwargs": {"enable_thinking": False},
        "temperature": 0.4,
        "max_tokens": 4000,
    }
    req = urllib.request.Request(
        f"{args.url}/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=600) as r:
        reply = json.loads(r.read())
    secs = time.perf_counter() - t0
    timings = reply.get("timings", {})
    content = reply["choices"][0]["message"]["content"]
    print(f"Qwen replied in {secs:.1f} s: {timings.get('prompt_n')} prompt tokens, "
          f"{timings.get('predicted_n')} generated at {timings.get('predicted_per_second', 0):.0f} tok/s")

    try:
        recs = RecommendationSet.model_validate_json(content)
    except ValueError as e:
        print(f"parses as RecommendationSet: NO\n{e}\n--- reply ---\n{content[:2000]}")
        return 1
    print(f"parses as RecommendationSet: yes, {len(recs.recommendations)} recommendations")
    print(f"summary: {recs.summary}\n")

    applied = 0
    for i, rec in enumerate(recs.recommendations, 1):
        print(f"{i}. [{rec.kind}, {rec.evidence}, confidence {rec.confidence:.2f}] {rec.issue}")
        print(f"   change: {rec.change.model_dump_json()}")
        print(f"   expected: {rec.expected}")
        try:
            patched = apply_patch(current, rec.change)
        except PatchError as e:
            print(f"   applies: NO - {e}\n")
            continue
        applied += 1
        after = run_checks(patched, {}, twin, sheet)
        verdict = f"passes, {after.grams_est:.1f} g" if after.passed else f"fails: {'; '.join(after.reasons)}"
        notes = f" (notes: {'; '.join(patched.notes)})" if patched.notes else ""
        print(f"   applies: yes{notes}; patched design {verdict}\n")

    print(f"{applied}/{len(recs.recommendations)} patches apply")
    return 0 if applied >= 2 else 1


if __name__ == "__main__":
    sys.exit(main())
