"""The run's sentences, from its events only: a port of ui/src/voice/narrate.ts's Narrator (same words, same numbers)."""
# no LLM writes these; the phone agent reads them out through GET /voice/tools/run_status

import re

from api.voice import say_duration, say_number, whole

# the loop's hard checks in order (search/fitness.py HARD_CHECKS), and how to say each
CHECKS = ["valid_solid", "bed_fit", "collision", "clearance", "supported", "orientation", "retained", "ports_open",
          "stable", "printable"]
CHECK_WORDS = {
    "valid_solid": "the solid-shape check",
    "bed_fit": "the print bed size",
    "collision": "the collision check",
    "clearance": "the clearance check",
    "supported": "the support check",
    "orientation": "the angle check",
    "retained": "the retention check",
    "ports_open": "the open-port check",
    "stable": "the stability check",
    "printable": "the printability check",
}
QWEN_DID = {
    "set_param": "set a new value",
    "set_range": "set a new range",
    "add_param": "added a parameter",
    "replace_op": "rebuilt a step",
    "insert_ops": "added steps",
    "remove_op": "removed a step",
    "set_pose": "moved the device",
}
# a telemetry tick can land between two designers starting; two in a row can't
START_SETTLE_TICKS = 2


def say_decimal(v: float) -> str:
    # sayNumber in narrate.ts: whole numbers from 100 up, one decimal below, thousands separated
    if abs(v) >= 100:
        return f"{whole(v):,}"
    s = f"{whole(v * 10) / 10:.1f}"
    return s[:-2] if s.endswith(".0") else s


def check_words(check: str) -> str:
    return CHECK_WORDS.get(check, f"the {check.replace('_', ' ')} check")


def article(part: str) -> str:
    return f"{'an' if re.match(r'^[aeiou]', part, re.I) else 'a'} {part}"


def _state_check(state: str) -> str:
    return "passed" if state == "passes" else state.split(":")[0].strip()


def _check_index(check: str) -> int:
    return len(CHECKS) if check == "passed" else (CHECKS.index(check) if check in CHECKS else -1)


def _qwen_did(action: str) -> str:
    return QWEN_DID.get(action, f"made a {action.replace('_', ' ')} change")


def _fix_words(t: dict) -> str:
    source, summary = t.get("source"), t.get("summary") or ""
    if source == "seat":
        m = re.search(r"move it (up|down) ([\d.]+) mm", summary)
        return f"moved the device {m[1]} {say_decimal(float(m[2]))} millimeters" if m else "moved the device onto the part"
    if source == "pose":
        m = re.search(r"asked ([\d.]+)", summary)
        return f"turned the device to the {say_decimal(float(m[1]))} degrees asked" if m else "turned the device"
    if source == "bridge":
        return "joined its separate pieces with a bridge"
    if source == "sweep":
        m = re.search(r", (\w+) tracks .* search (above|below) its range", summary)
        if m:
            return f"searched {'larger' if m[2] == 'above' else 'smaller'} values of {m[1].replace('_', ' ')}"
        return "searched a new range"
    return f"kept Qwen's fix, which {_qwen_did(t.get('action') or '')}"


def _outcome_words(t: dict, part: str) -> str:
    if t.get("after") == "passes":
        return "It now passes every check."
    before, after = _state_check(t.get("before") or ""), _state_check(t.get("after") or "")
    if not t.get("after") or before == "" or after == "":
        return ""
    if before != after:
        if t.get("source") == "seat" and before == "collision" and _check_index(after) > _check_index("supported"):
            return f"It now rests on the {part}."
        if _check_index(after) > _check_index(before):
            return f"It now gets past {check_words(before)}; next is {check_words(after)}."
        return ""

    def overlap(s: str):
        m = re.search(r"collision ([\d,.]+) mm3", s)
        return m[1] if m else None

    was, now = overlap(t.get("before") or ""), overlap(t.get("after") or "")
    if was and now and was != now:
        return f"The overlap went from {was} to {now} cubic millimeters."
    return ""


def fix_sentence(designer: int, t: dict, part: str) -> str:
    return f"Designer {designer}: {_fix_words(t)}. {_outcome_words(t, part)}".strip()


def _grams(report: dict) -> int | None:
    g = report.get("grams_est")
    return None if g is None else whole(g)


class Narrator:
    """Sentences for a run's events, in the order they happen; device_name turns a twin id into the name to say."""

    def __init__(self, device_name=lambda twin_id: twin_id):
        self.device_name = device_name
        self.part = "part"
        self.device = ""
        self.designers = 0
        self.since_start = 0
        self.started = False
        self.passed: dict[str, int | None] = {}

    def push(self, e: dict) -> list[str]:
        out: list[str] = []
        kind = e.get("type")
        if kind == "spec_ready":
            sheet = e.get("sheet") or {}
            # what the request asked for in its own few words ("toy robot figure"); older runs only have the type
            self.part = sheet.get("part") or sheet.get("part_type") or "part"
            # a part that fits no device ("none") has nothing to name
            device = sheet.get("device_id") or ""
            self.device = self.device_name(device) if device and device != "none" else ""
            return out
        if kind == "designer_started":
            self.designers += 1
            self.since_start = 0
            return out
        if not self.started and self.designers > 0:
            if kind != "telemetry":
                settled = True
            else:
                self.since_start += 1
                settled = self.since_start >= START_SETTLE_TICKS
            if settled:
                self.started = True
                out.append(self.start_text())
        if kind == "candidate_passed":
            g = _grams(e.get("report") or {})
            first = not self.passed
            self.passed[e["design_id"]] = g
            uses = "" if g is None else f" It uses {g} grams of plastic."
            if first:
                out.append(f"Designer {e['designer_id']} found {article(self.part)} that passes every check after "
                           f"{say_duration(e['t'])}.{uses}")
            else:
                out.append(f"Designer {e['designer_id']} passed too, after {say_duration(e['t'])}.{uses}")
        elif kind == "iteration_done":
            for t in e.get("tries") or []:
                if t.get("outcome") == "kept":
                    out.append(fix_sentence(e["designer_id"], t, self.part))
        elif kind == "run_done":
            out.append(self.done_text(e.get("winners") or [], e["t"]))
        return out

    def start_text(self) -> str:
        n = self.designers
        who = "One designer is" if n == 1 else f"{say_number(n).capitalize()} designers are"
        what = f"{article(self.part)} for the {self.device}" if self.device else article(self.part)
        return f"{who} working on {what}."

    def done_text(self, winners: list[str], t: float) -> str:
        n = self.designers
        parts = [f"Done in {say_duration(t)}."]
        if not winners:
            parts.append("The designer didn't pass." if n == 1 else f"None of the {n} designers passed.")
        else:
            parts.append(f"{len(winners)} of {n} designer{'' if n == 1 else 's'} passed.")
        weights = [self.passed[w] for w in winners if self.passed.get(w) is not None]
        if weights:
            parts.append(f"{'The lightest' if len(winners) > 1 else 'The'} {self.part} uses {min(weights)} grams.")
        return " ".join(parts)


def narrate(events: list[dict], device_name=lambda twin_id: twin_id) -> list[str]:
    """Every sentence the events give, in order."""
    n = Narrator(device_name)
    out = [s for e in events for s in n.push(e)]
    # a run's saved history has no telemetry ticks, which settle the designer count in the UI: once designers have
    # started and nothing else has happened yet, the count is complete
    if not n.started and n.designers:
        out.append(n.start_text())
    return out
