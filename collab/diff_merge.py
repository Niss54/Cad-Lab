"""Semantic CAD Diff & 3-Way Parametric Merge Engine.

Compares revisions by engineering intent rather than raw bytes or text lines:
- Parameter changes (added, removed, modified defaults/bounds/units with numeric delta)
- Operation graph changes (added, removed, modified op definitions, reordering)
- Pose / output target changes
- Content-addressed CAD artifact changes (SHA-256 + byte delta)
- 3-way merge that auto-merges disjoint changes and explicitly surfaces conflicts
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ChangeClass = Literal["no_change", "dimensional_change", "topological_change", "artifact_only", "mixed_change"]


@dataclass
class SemanticDiff:
    rev_a: str
    rev_b: str
    classification: ChangeClass
    params: dict[str, Any]
    ops: dict[str, Any]
    device_pose_changed: bool
    output_changed: bool
    artifacts: dict[str, Any]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _index_by(items: list[dict[str, Any]] | None, key: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for it in items or []:
        k = it.get(key)
        if isinstance(k, str):
            out[k] = it
    return out


def _diff_params(tpl_a: dict[str, Any] | None, tpl_b: dict[str, Any] | None) -> dict[str, Any]:
    pa = _index_by((tpl_a or {}).get("params"), "name")
    pb = _index_by((tpl_b or {}).get("params"), "name")
    added = sorted(set(pb) - set(pa))
    removed = sorted(set(pa) - set(pb))
    modified: list[dict[str, Any]] = []
    for name in sorted(set(pa) & set(pb)):
        a, b = pa[name], pb[name]
        if a != b:
            deltas: dict[str, Any] = {}
            for fld in ("default", "min", "max", "unit"):
                if a.get(fld) != b.get(fld):
                    entry: dict[str, Any] = {"from": a.get(fld), "to": b.get(fld)}
                    if isinstance(a.get(fld), (int, float)) and isinstance(b.get(fld), (int, float)):
                        entry["delta"] = round(float(b[fld]) - float(a[fld]), 6)
                    deltas[fld] = entry
            modified.append({"name": name, "changes": deltas})
    return {"added": added, "removed": removed, "modified": modified}


def _diff_ops(tpl_a: dict[str, Any] | None, tpl_b: dict[str, Any] | None) -> dict[str, Any]:
    list_a = (tpl_a or {}).get("ops") or []
    list_b = (tpl_b or {}).get("ops") or []
    oa = _index_by(list_a, "id")
    ob = _index_by(list_b, "id")
    added = sorted(set(ob) - set(oa))
    removed = sorted(set(oa) - set(ob))
    modified: list[dict[str, Any]] = []
    for oid in sorted(set(oa) & set(ob)):
        a, b = oa[oid], ob[oid]
        if a != b:
            keys = sorted(set(a) | set(b))
            fld_diff = {k: {"from": a.get(k), "to": b.get(k)} for k in keys if a.get(k) != b.get(k)}
            modified.append({"id": oid, "op": b.get("op"), "changes": fld_diff})
    order_a = [x.get("id") for x in list_a if x.get("id") in ob]
    order_b = [x.get("id") for x in list_b if x.get("id") in oa]
    return {"added": added, "removed": removed, "modified": modified, "reordered": order_a != order_b}


def _diff_artifacts(art_a: dict[str, dict[str, Any]], art_b: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ka, kb = set(art_a), set(art_b)
    added = sorted(kb - ka)
    removed = sorted(ka - kb)
    modified: list[dict[str, Any]] = []
    unchanged: list[str] = []
    for k in sorted(ka & kb):
        if art_a[k].get("sha256") != art_b[k].get("sha256"):
            sa = int(art_a[k].get("size_bytes") or 0)
            sb = int(art_b[k].get("size_bytes") or 0)
            modified.append({
                "role": k,
                "from_sha256": art_a[k].get("sha256"),
                "to_sha256": art_b[k].get("sha256"),
                "size_delta_bytes": sb - sa,
            })
        else:
            unchanged.append(k)
    return {"added": added, "removed": removed, "modified": modified, "unchanged": unchanged}


def semantic_diff(rev_a: dict[str, Any], rev_b: dict[str, Any]) -> SemanticDiff:
    """Compute engineering-meaningful diff between two revisions from CollabStore.get_revision()."""
    tpl_a = rev_a.get("template")
    tpl_b = rev_b.get("template")
    p_diff = _diff_params(tpl_a, tpl_b)
    o_diff = _diff_ops(tpl_a, tpl_b)
    pose_chg = (tpl_a or {}).get("device_pose") != (tpl_b or {}).get("device_pose")
    out_chg = (tpl_a or {}).get("output") != (tpl_b or {}).get("output")
    a_diff = _diff_artifacts(rev_a.get("artifacts") or {}, rev_b.get("artifacts") or {})

    has_topo = bool(o_diff["added"] or o_diff["removed"] or o_diff["modified"] or o_diff["reordered"] or out_chg)
    has_dim = bool(p_diff["added"] or p_diff["removed"] or p_diff["modified"] or pose_chg)
    has_art = bool(a_diff["added"] or a_diff["removed"] or a_diff["modified"])

    if not (has_topo or has_dim or has_art):
        cls: ChangeClass = "no_change"
    elif has_topo and has_dim:
        cls = "mixed_change"
    elif has_topo:
        cls = "topological_change"
    elif has_dim:
        cls = "dimensional_change"
    else:
        cls = "artifact_only"

    parts: list[str] = []
    if p_diff["modified"] or p_diff["added"] or p_diff["removed"]:
        parts.append(f"params +{len(p_diff['added'])}/-{len(p_diff['removed'])}/~{len(p_diff['modified'])}")
    if o_diff["modified"] or o_diff["added"] or o_diff["removed"]:
        parts.append(f"ops +{len(o_diff['added'])}/-{len(o_diff['removed'])}/~{len(o_diff['modified'])}")
    if pose_chg:
        parts.append("device_pose changed")
    if out_chg:
        parts.append("output changed")
    if has_art:
        parts.append(f"artifacts +{len(a_diff['added'])}/-{len(a_diff['removed'])}/~{len(a_diff['modified'])}")
    summary = f"{cls}: " + (", ".join(parts) if parts else "no changes")

    return SemanticDiff(
        rev_a=rev_a.get("id", "a"),
        rev_b=rev_b.get("id", "b"),
        classification=cls,
        params=p_diff,
        ops=o_diff,
        device_pose_changed=pose_chg,
        output_changed=out_chg,
        artifacts=a_diff,
        summary=summary,
    )


@dataclass
class MergeConflict:
    key: str
    section: Literal["param", "op", "device_pose", "output"]
    base: Any
    ours: Any
    theirs: Any
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MergeResult:
    clean: bool
    merged_template: dict[str, Any] | None
    conflicts: list[MergeConflict] = field(default_factory=list)
    auto_merged_items: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "clean": self.clean,
            "merged_template": self.merged_template,
            "conflicts": [c.to_dict() for c in self.conflicts],
            "auto_merged_items": self.auto_merged_items,
        }


def _merge_keyed_list(
    section: Literal["param", "op"],
    id_field: str,
    base_list: list[dict[str, Any]],
    ours_list: list[dict[str, Any]],
    theirs_list: list[dict[str, Any]],
    resolutions: dict[str, Literal["ours", "theirs"]],
    conflicts: list[MergeConflict],
    auto_merged: list[str],
) -> list[dict[str, Any]]:
    b_map = _index_by(base_list, id_field)
    o_map = _index_by(ours_list, id_field)
    t_map = _index_by(theirs_list, id_field)

    # Preserve base order, then ours additions, then theirs additions
    ordered_keys: list[str] = []
    for lst in (base_list, ours_list, theirs_list):
        for item in lst:
            k = item.get(id_field)
            if isinstance(k, str) and k not in ordered_keys:
                ordered_keys.append(k)

    merged: list[dict[str, Any]] = []
    for k in ordered_keys:
        b = b_map.get(k)
        o = o_map.get(k)
        t = t_map.get(k)
        ckey = f"{section}:{k}"

        if o == t:
            if o is not None:
                merged.append(copy.deepcopy(o))
        elif o == b:
            if t is not None:
                merged.append(copy.deepcopy(t))
                auto_merged.append(f"{ckey} (from theirs)")
            else:
                auto_merged.append(f"{ckey} (removed in theirs)")
        elif t == b:
            if o is not None:
                merged.append(copy.deepcopy(o))
                auto_merged.append(f"{ckey} (from ours)")
            else:
                auto_merged.append(f"{ckey} (removed in ours)")
        else:
            # Both diverged from base -> conflict unless explicitly resolved
            choice = resolutions.get(ckey)
            if choice == "ours":
                if o is not None:
                    merged.append(copy.deepcopy(o))
                auto_merged.append(f"{ckey} (resolved -> ours)")
            elif choice == "theirs":
                if t is not None:
                    merged.append(copy.deepcopy(t))
                auto_merged.append(f"{ckey} (resolved -> theirs)")
            else:
                conflicts.append(
                    MergeConflict(
                        key=ckey,
                        section=section,
                        base=copy.deepcopy(b),
                        ours=copy.deepcopy(o),
                        theirs=copy.deepcopy(t),
                        reason=f"Both branches modified or deleted {ckey} differently.",
                    )
                )
    return merged


def three_way_merge(
    base_tpl: dict[str, Any],
    ours_tpl: dict[str, Any],
    theirs_tpl: dict[str, Any],
    resolutions: dict[str, Literal["ours", "theirs"]] | None = None,
) -> MergeResult:
    """Perform a 3-way semantic merge on parametric DesignTemplate dicts."""
    res = resolutions or {}
    conflicts: list[MergeConflict] = []
    auto_merged: list[str] = []

    merged: dict[str, Any] = copy.deepcopy(ours_tpl)
    merged["params"] = _merge_keyed_list(
        "param",
        "name",
        base_tpl.get("params") or [],
        ours_tpl.get("params") or [],
        theirs_tpl.get("params") or [],
        res,
        conflicts,
        auto_merged,
    )
    merged["ops"] = _merge_keyed_list(
        "op",
        "id",
        base_tpl.get("ops") or [],
        ours_tpl.get("ops") or [],
        theirs_tpl.get("ops") or [],
        res,
        conflicts,
        auto_merged,
    )

    for fld in ("device_pose", "output"):
        bv, ov, tv = base_tpl.get(fld), ours_tpl.get(fld), theirs_tpl.get(fld)
        if ov == tv:
            merged[fld] = copy.deepcopy(ov)
        elif ov == bv:
            merged[fld] = copy.deepcopy(tv)
            auto_merged.append(f"{fld} (from theirs)")
        elif tv == bv:
            merged[fld] = copy.deepcopy(ov)
            auto_merged.append(f"{fld} (from ours)")
        elif res.get(fld) == "ours":
            merged[fld] = copy.deepcopy(ov)
            auto_merged.append(f"{fld} (resolved -> ours)")
        elif res.get(fld) == "theirs":
            merged[fld] = copy.deepcopy(tv)
            auto_merged.append(f"{fld} (resolved -> theirs)")
        else:
            conflicts.append(
                MergeConflict(
                    key=fld,
                    section=fld,  # type: ignore[arg-type]
                    base=copy.deepcopy(bv),
                    ours=copy.deepcopy(ov),
                    theirs=copy.deepcopy(tv),
                    reason=f"Both branches modified {fld} differently.",
                )
            )

    clean = len(conflicts) == 0
    return MergeResult(
        clean=clean,
        merged_template=merged if clean else None,
        conflicts=conflicts,
        auto_merged_items=auto_merged,
    )
