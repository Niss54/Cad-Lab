"""Phase 3 Foundation: Salsa-style Incremental Rebuild DAG + Semantic Provenance TopoIds.

Avoids full linear feature-tree rebuilds by tracking:
- revision numbers (monotonic integer counter incremented on input changes)
- changed_at & verified_at per node (Red-Green verification)
- memo_hash (output SHA-256) for backdating: if an upstream node recomputes to the
  exact same output hash, downstream nodes keep their cached results untouched!
- TopoId: provenance-based identifier (op_id, role, parent_ids) so deleted or missing
  upstream features raise an explicit MissingTopoError instead of silently jumping
  to another face/edge index.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from typing import Any, Callable


class MissingTopoError(KeyError):
    """Raised when a semantic provenance TopoId no longer resolves to an upstream feature."""


@dataclass(frozen=True)
class TopoId:
    """Provenance-based topological identity instead of fragile list-index numbers."""

    op_id: str
    role: str
    parents: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        joined = ",".join(self.parents)
        return f"{self.op_id}:{self.role}<-({joined})"


@dataclass
class _Node:
    node_id: str
    kind: str
    deps: list[str]
    compute: Callable[[dict[str, Any]], Any]
    topo_id: TopoId
    hash_fn: Callable[[Any], str] | None = None
    value: Any = None
    memo_hash: str | None = None
    changed_at: int = 0
    verified_at: int = 0


@dataclass
class IncrementalReport:
    revision: int
    recomputed: list[str] = field(default_factory=list)
    cache_hits: list[str] = field(default_factory=list)
    backdated: list[str] = field(default_factory=list)
    missing_topo: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _hash_value(val: Any) -> str:
    payload = json.dumps(val, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class IncrementalDAG:
    """Pure memoized dependency graph with Salsa-style red-green verification and backdating."""

    def __init__(self) -> None:
        self.revision: int = 0
        self._nodes: dict[str, _Node] = {}
        self._inputs: dict[str, Any] = {}
        self._input_changed_at: dict[str, int] = {}

    def set_input(self, key: str, value: Any) -> bool:
        """Update an input parameter. Returns True if value actually changed."""
        if key in self._inputs and self._inputs[key] == value:
            return False
        self.revision += 1
        self._inputs[key] = value
        self._input_changed_at[key] = self.revision
        return True

    def add_node(
        self,
        node_id: str,
        kind: str,
        deps: list[str],
        compute: Callable[[dict[str, Any]], Any],
        topo_id: TopoId | None = None,
        hash_fn: Callable[[Any], str] | None = None,
    ) -> None:
        tid = topo_id or TopoId(op_id=node_id, role=kind, parents=tuple(deps))
        self._nodes[node_id] = _Node(
            node_id=node_id,
            kind=kind,
            deps=list(deps),
            compute=compute,
            topo_id=tid,
            hash_fn=hash_fn,
        )

    def remove_node(self, node_id: str) -> None:
        self._nodes.pop(node_id, None)

    def _eval_node(self, node_id: str, report: IncrementalReport) -> tuple[Any, int]:
        if node_id in self._inputs:
            return self._inputs[node_id], self._input_changed_at[node_id]

        if node_id not in self._nodes:
            report.missing_topo.append(node_id)
            raise MissingTopoError(f"ERR_MISSING_TOPO: dependency {node_id!r} no longer exists in DAG.")

        node = self._nodes[node_id]
        # Already verified at current revision (memoized within same walk)
        if node.verified_at == self.revision and node.memo_hash is not None:
            if node_id not in report.recomputed and node_id not in report.cache_hits:
                report.cache_hits.append(node_id)
            return node.value, node.changed_at

        dep_values: dict[str, Any] = {}
        max_dep_changed = 0
        for dep in node.deps:
            val, dep_chg = self._eval_node(dep, report)
            dep_values[dep] = val
            if dep_chg > max_dep_changed:
                max_dep_changed = dep_chg

        # Red-Green check: if none of the dependencies changed after node.verified_at, reuse cache!
        if node.memo_hash is not None and max_dep_changed <= node.verified_at:
            node.verified_at = self.revision
            report.cache_hits.append(node_id)
            return node.value, node.changed_at

        # Recompute node
        new_val = node.compute(dep_values)
        new_hash = node.hash_fn(new_val) if node.hash_fn is not None else _hash_value(new_val)
        old_hash = node.memo_hash
        node.value = new_val
        node.memo_hash = new_hash
        node.verified_at = self.revision
        report.recomputed.append(node_id)

        # Backdating: if output hash is unchanged, keep old changed_at so downstream skips recompute!
        if old_hash is not None and new_hash == old_hash:
            report.backdated.append(node_id)
        else:
            node.changed_at = self.revision

        return node.value, node.changed_at

    def evaluate_all(self) -> IncrementalReport:
        if self.revision == 0:
            self.revision = 1
        t0 = time.perf_counter_ns()
        report = IncrementalReport(revision=self.revision)
        for node_id in list(self._nodes.keys()):
            self._eval_node(node_id, report)
        report.elapsed_ms = round((time.perf_counter_ns() - t0) / 1e6, 4)
        return report

    def stats(self) -> dict[str, Any]:
        """Compute topological depth, max fan-out, and critical path across nodes."""
        children: dict[str, list[str]] = defaultdict(list)
        indeg: dict[str, int] = {nid: 0 for nid in self._nodes}
        for nid, node in self._nodes.items():
            for dep in node.deps:
                if dep in self._nodes:
                    children[dep].append(nid)
                    indeg[nid] += 1

        q = deque([nid for nid, d in indeg.items() if d == 0])
        depth_map: dict[str, int] = {nid: 1 for nid in q}
        parent_map: dict[str, str | None] = {nid: None for nid in q}
        order: list[str] = []

        while q:
            u = q.popleft()
            order.append(u)
            for v in children.get(u, []):
                if depth_map[u] + 1 > depth_map.get(v, 0):
                    depth_map[v] = depth_map[u] + 1
                    parent_map[v] = u
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)

        max_depth = max(depth_map.values(), default=0)
        end_node = max(depth_map, key=lambda k: depth_map[k], default=None)
        critical_path: list[str] = []
        while end_node is not None:
            critical_path.append(end_node)
            end_node = parent_map.get(end_node)
        critical_path.reverse()

        max_fanout = max((len(v) for v in children.values()), default=0)
        return {
            "nodes": len(self._nodes),
            "inputs": len(self._inputs),
            "depth": max_depth,
            "max_fanout": max_fanout,
            "critical_path": critical_path,
            "has_cycle": len(order) != len(self._nodes),
        }


def _extract_param_refs(obj: Any) -> set[str]:
    """Extract `$param` references from nested DesignTemplate op definitions."""
    refs: set[str] = set()
    if isinstance(obj, str):
        i = 0
        while i < len(obj):
            if obj[i] == "$":
                j = i + 1
                while j < len(obj) and (obj[j].isalnum() or obj[j] == "_"):
                    j += 1
                if j > i + 1:
                    refs.add(obj[i + 1 : j])
                i = j
            else:
                i += 1
    elif isinstance(obj, list):
        for item in obj:
            refs.update(_extract_param_refs(item))
    elif isinstance(obj, dict):
        for v in obj.values():
            refs.update(_extract_param_refs(v))
    return refs


def _extract_op_deps(op: dict[str, Any], known_ops: set[str], known_params: set[str]) -> list[str]:
    deps: list[str] = []
    for key in ("target", "a", "b"):
        ref = op.get(key)
        if isinstance(ref, str) and ref in known_ops:
            deps.append(ref)
    for pref in sorted(_extract_param_refs(op)):
        if pref in known_params:
            deps.append(f"param:{pref}")
    return deps


def build_template_dag(
    template: dict[str, Any],
    evaluator: Callable[[dict[str, Any], dict[str, Any]], Any] | None = None,
) -> IncrementalDAG:
    """Build an IncrementalDAG from a Caliper DesignTemplate JSON dict."""
    dag = IncrementalDAG()
    params = template.get("params", [])
    known_params: set[str] = set()
    for p in params:
        name = p.get("name")
        if name:
            known_params.add(name)
            dag.set_input(f"param:{name}", p.get("default"))

    ops = template.get("ops", [])
    known_ops = {op["id"] for op in ops if isinstance(op, dict) and "id" in op}

    for op in ops:
        oid = op["id"]
        kind = op.get("op", "op")
        deps = _extract_op_deps(op, known_ops, known_params)
        tid = TopoId(op_id=oid, role=kind, parents=tuple(deps))

        def _make_fn(op_def: dict[str, Any]):
            if evaluator is not None:
                return lambda dep_vals: evaluator(op_def, dep_vals)

            def _default_eval(dep_vals: dict[str, Any]) -> dict[str, Any]:
                # Deterministic structural fingerprint of the op + resolved inputs
                return {"op": op_def, "deps": dep_vals}

            return _default_eval

        dag.add_node(oid, kind, deps, _make_fn(op), topo_id=tid)

    return dag


def analyze_template_dag(template: dict[str, Any]) -> dict[str, Any]:
    """Return dependency graph stats (depth, fan-out, critical path) for a DesignTemplate."""
    dag = build_template_dag(template)
    return dag.stats()
