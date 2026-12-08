"""Deterministic tidy-ups for LLM-written DesignTemplates, run before pydantic validation."""

import copy
import re

# op fields that name an earlier op (same as grammar/patch.py)
_REFS = ("target", "a", "b")
# op fields that are names, not expressions
_NAMES = ("op", "id", *_REFS)
# a whole $ or @ reference: the device axes first, so "@dev.x" is never read as "@dev"
_SIGIL = re.compile(r"([@$])(dev\.[xyz]\b|[A-Za-z_][A-Za-z0-9_]*)")
# the longest id grammar/schema.py's Id pattern allows
_MAX_ID = 24
# a $param use, matched exactly as grammar/patch.py's _check matches it
_PARAM_USE = re.compile(r"\$([a-z_]+)")


class TemplateError(ValueError):
    """No tidy-up can make this template buildable; chat_json hands the reason back to the model for its retry."""


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _free_id(base: str, taken: set[str]) -> str:
    n = 2
    while True:
        suffix = f"_{n}"
        cand = base[: _MAX_ID - len(suffix)] + suffix
        if cand not in taken:
            return cand
        n += 1


def _rename_duplicates(d: dict, fixes: list[str]) -> None:
    # a reused id is read like a reassigned variable: later references mean the newest op with that name
    ops = [op for op in d.get("ops") or [] if isinstance(op, dict)]
    taken = {op["id"] for op in ops if isinstance(op.get("id"), str)}
    latest: dict[str, str] = {}
    for op in ops:
        # refs are resolved before this op's own rename, so "cut base (a=base)" still cuts the old base
        for key in _REFS:
            ref = op.get(key)
            if isinstance(ref, str) and ref in latest:
                op[key] = latest[ref]
        oid = op.get("id")
        if not isinstance(oid, str):
            continue
        if oid in latest:
            new = _free_id(oid, taken)
            taken.add(new)
            op["id"] = new
            fixes.append(f"op id '{oid}' was used twice; the later one is now '{new}' and later references follow it")
        latest[oid] = op["id"]
    out = d.get("output")
    if isinstance(out, str) and latest.get(out, out) != out:
        d["output"] = latest[out]
        fixes.append(f"output '{out}' now points to '{latest[out]}', the last op named '{out}'")


def _fix_output(d: dict, fixes: list[str]) -> None:
    ids = [op.get("id") for op in d.get("ops") or [] if isinstance(op, dict)]
    if ids and d.get("output") not in ids:
        fixes.append(f"output {d.get('output')!r} is not an op id; set it to the last op '{ids[-1]}'")
        d["output"] = ids[-1]


def _longest_rising(seq: list[int]) -> set[int]:
    # the most ops that can stay put: the longest run of original positions that is still in order
    best, before = [1] * len(seq), [-1] * len(seq)
    for i, x in enumerate(seq):
        for j in range(i):
            if seq[j] < x and best[j] + 1 > best[i]:
                best[i], before[i] = best[j] + 1, j
    kept: set[int] = set()
    i = max(range(len(seq)), key=lambda k: best[k], default=-1)
    while i >= 0:
        kept.add(seq[i])
        i = before[i]
    return kept


def _fix_order(d: dict, fixes: list[str]) -> None:
    # an op used above the line that makes it, like a variable used before it is set
    ops = d.get("ops")
    if not isinstance(ops, list) or not all(isinstance(op, dict) and isinstance(op.get("id"), str) for op in ops):
        return
    ids = [op["id"] for op in ops]
    index = {oid: i for i, oid in enumerate(ids)}
    if len(index) != len(ids):
        return
    needs: list[set[int]] = []
    for i, op in enumerate(ops):
        for key in _REFS:
            ref = op.get(key)
            if isinstance(ref, str) and ref not in index:
                # no order can help; left alone, the loop's first patch on this template would crash its lineage
                raise TemplateError(f"op {i} '{op['id']}' {key} refers to '{ref}', which no op has")
        refs = [op[key] for key in _REFS if key in op]
        if not all(isinstance(ref, str) for ref in refs):
            return
        needs.append({index[ref] for ref in refs})
    if all(j < i for i, used in enumerate(needs) for j in used):
        return

    order: list[int] = []
    made: set[int] = set()
    while len(order) < len(ops):
        # always the earliest op whose inputs are all made, so ops only move when they have to
        ready = next((i for i in range(len(ops)) if i not in made and needs[i] <= made), None)
        if ready is None:
            # ops that need each other in a circle (and any op built on them): no order can build them
            stuck = ", ".join(f"'{ids[i]}'" for i in range(len(ops)) if i not in made)
            raise TemplateError(f"ops {stuck} use each other in a circle, so no order of the ops can build them")
        order.append(ready)
        made.add(ready)
    d["ops"] = [ops[i] for i in order]
    stayed = _longest_rising(order)
    for new, old in enumerate(order):
        if old not in stayed:
            fixes.append(f"ops were out of order: '{ids[old]}' moved from op {old} to op {new}")


def _fix_params(d: dict, fixes: list[str]) -> None:
    for p in d.get("params") or []:
        if not isinstance(p, dict) or not (_num(p.get("min")) and _num(p.get("max"))):
            continue
        name = p.get("name", "?")
        lo, hi = p["min"], p["max"]
        if lo > hi:
            fixes.append(f"param {name}: min {lo:g} was above max {hi:g}; swapped")
            lo, hi = hi, lo
            p["min"], p["max"] = lo, hi
        default = p.get("default")
        if _num(default) and not lo <= default <= hi:
            p["default"] = min(max(default, lo), hi)
            fixes.append(f"param {name}: default {default:g} clamped into [{lo:g}, {hi:g}], now {p['default']:g}")


def _swap_sigils(node, names: set[str], where: str, fixes: list[str]):
    # lists and dicts are changed in place; a string comes back rewritten
    if isinstance(node, list):
        node[:] = [_swap_sigils(v, names, where, fixes) for v in node]
    elif isinstance(node, dict):
        for key, v in node.items():
            node[key] = _swap_sigils(v, names, where, fixes)
    if not isinstance(node, str):
        return node
    swapped: dict[str, str] = {}

    def swap(m: re.Match) -> str:
        sigil, name = m.groups()
        if sigil == "@":
            # @dev.x and @clear are real; any other @name that is a param was meant as $name
            wrong = name != "clear" and not name.startswith("dev.") and name in names
        else:
            # the device sizes and the clearance are never params (unless one is really called clear)
            wrong = name.startswith("dev.") or (name == "clear" and "clear" not in names)
        if not wrong:
            return m.group(0)
        swapped[m.group(0)] = ("$" if sigil == "@" else "@") + name
        return swapped[m.group(0)]

    text = _SIGIL.sub(swap, node)
    for old, new in swapped.items():
        why = "it is a param" if new[0] == "$" else "it is not a param"
        fixes.append(f"{where}: {old} is now {new} ({why})")
    return text


def _fix_refs(d: dict, fixes: list[str], only_ops: set[str] | None = None, pose_too: bool = False) -> None:
    """Rewrite $/@ mix-ups in the template's expressions; only_ops limits it to those ops (and the pose, with pose_too)."""
    params = [p for p in d.get("params") or [] if isinstance(p, dict)]
    names = {p["name"] for p in params if isinstance(p.get("name"), str)}
    if only_ops is None:
        for p in params:
            _swap_sigils(p, names, f"param {p.get('name', '?')}", fixes)
    if only_ops is None or pose_too:
        pose = d.get("device_pose")
        if isinstance(pose, dict):
            for key, v in pose.items():
                pose[key] = _swap_sigils(v, names, f"device_pose {key}", fixes)
    for i, op in enumerate(d.get("ops") or []):
        if not isinstance(op, dict) or (only_ops is not None and op.get("id") not in only_ops):
            continue
        for key, v in op.items():
            if key not in _NAMES:
                op[key] = _swap_sigils(v, names, f"op {i} '{op.get('id', '?')}' {key}", fixes)


def _top_level_parts(text: str) -> list[str]:
    """The comma-separated parts of an expression, leaving commas inside min( , ) and max( , ) alone."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts]


def _value(part: str):
    try:
        return float(part)
    except ValueError:
        return part


def _unpack(values: list, where: str, fixes: list[str]) -> None:
    # Qwen sometimes writes the rest of a vector inside one expression ("$w / 2, 0, $h"): each value goes to its own
    # place from there on; when they don't fit, the first one stays and the rest are dropped
    i = 0
    while i < len(values):
        v = values[i]
        parts = _top_level_parts(v) if isinstance(v, str) else [v]
        if len(parts) > 1 and all(parts):
            old = list(values)
            if i + len(parts) <= len(values):
                values[i:i + len(parts)] = [_value(p) for p in parts]
            else:
                values[i] = _value(parts[0])
            fixes.append(f"{where}: {v!r} held {len(parts)} values in one expression; now {values} (was {old})")
            i += len(parts)
            continue
        i += 1


def _split_packed(d: dict, fixes: list[str]) -> None:
    def walk(node, where: str) -> None:
        if isinstance(node, list):
            if all(not isinstance(v, (list, dict)) for v in node):
                _unpack(node, where, fixes)
            else:
                for v in node:
                    walk(v, where)
        elif isinstance(node, dict):
            for key, v in node.items():
                if key not in _NAMES:
                    walk(v, f"{where} {key}")

    pose = d.get("device_pose")
    if isinstance(pose, dict):
        walk(pose, "device_pose")
    for i, op in enumerate(d.get("ops") or []):
        if isinstance(op, dict):
            walk(op, f"op {i} '{op.get('id', '?')}'")


# ops that change the shape they name and give back a new one, with the field that names it
_CHANGES = {"hole": "target", "hole_pattern": "target", "cut": "a", "fillet": "target", "chamfer": "target",
            "shell": "target"}


def _chain_changes(d: dict, fixes: list[str]) -> None:
    # Qwen often cuts each hole from the original body ("tb1", "tb2" and "tb3" all with target "block"): every op
    # makes a new shape, so all but the last hole are lost. A change nothing uses is chained into the next change
    # of the same shape, so every one of them reaches the part
    ops = [op for op in d.get("ops") or [] if isinstance(op, dict)]

    def used(op_id: str, after: int) -> bool:
        return d.get("output") == op_id or any(o.get(k) == op_id for o in ops[after + 1:] for k in _REFS)

    latest: dict[str, tuple[int, str]] = {}
    for i, op in enumerate(ops):
        key = _CHANGES.get(op.get("op"))
        base = op.get(key) if key else None
        if not isinstance(base, str) or not isinstance(op.get("id"), str):
            continue
        prev = latest.get(base)
        if prev is not None and not used(prev[1], prev[0]):
            op[key] = prev[1]
            fixes.append(f"op {i} '{op['id']}' {key} was '{base}', but the earlier change '{prev[1]}' of '{base}' was "
                         f"never used; it now builds on '{prev[1]}' so both reach the part")
        latest[base] = (i, op["id"])


def tidy_template(d: dict) -> tuple[dict, list[str]]:
    """Return a tidied copy of a template dict and the list of fixes applied; the input is never changed."""
    if not isinstance(d, dict):
        return d, []
    d = copy.deepcopy(d)
    fixes: list[str] = []
    _rename_duplicates(d, fixes)
    # the output fallback (the last op) is read before any op moves
    _fix_output(d, fixes)
    _fix_order(d, fixes)
    _chain_changes(d, fixes)
    _fix_params(d, fixes)
    _split_packed(d, fixes)
    _fix_refs(d, fixes)
    _check_params_used(d)
    return d, fixes


def _strings(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return []


def _check_params_used(d: dict) -> None:
    # a $name that isn't a param: apply_patch refuses the template, so the loop's first patch would crash its lineage
    params = [p for p in d.get("params") or [] if isinstance(p, dict)]
    names = {p["name"] for p in params if isinstance(p.get("name"), str)}
    used = {m for s in _strings([d.get("ops") or [], d.get("device_pose") or {}]) for m in _PARAM_USE.findall(s)}
    unknown = sorted(used - names)
    if unknown:
        raise TemplateError(f"expressions use unknown params {['$' + n for n in unknown]}")
