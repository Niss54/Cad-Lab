# CAD Collaboration & Revision Sharing — Research & PRD

**Author:** niss  
**Repository:** `https://github.com/Niss54/Cad-Lab`  
**Status:** Core implemented in `collab/`, `api/collab.py`, and `ui/src/collab/`

---

## 1. Research Inspiration & Why Traditional File Sharing Fails

| System | Key Lesson Adopted | Limitation We Avoid |
|---|---|---|
| **Onshape** | Append-only immutable revisions (`microversions`), frozen named `versions`, lightweight pointer `branches`, semantic merge & conflict detection. | Requires multi-tenant cloud; Cad-Lab runs local-first on SQLite + disk blobs. |
| **OpenUSD** | Non-destructive layered review opinions — feedback, markups, and approvals live on separate overlay layers so model updates never wipe comments. | Avoids heavy USD runtime dependency for core revision & review workflows. |
| **Git + Content-Addressed Storage (CAS)** | Store heavy CAD binaries (STL/STEP/3MF/DXF/DWG) once keyed by SHA-256 (`blobs/<xx>/<sha256>`). Identical parts deduplicate automatically. | Never runs naive line-by-line diffs on JSON/binary CAD models. |
| **PDM / Vault Checkout** | Advisory TTL checkout leases prevent two engineers from overwriting non-mergeable binary CAD files (`.dwg`, `.sldprt`), while TTL prevents stale deadlocks. | Parametric `DesignTemplate` designs support branching & 3-way semantic merge instead of rigid locking. |

---

## 2. Core Problems Solved

1. **`Final_v3_REAL.step` chaos** → Immutable revision DAG + frozen named milestones (`create_version`).
2. **Duplicate heavy binaries** → Content-addressed SHA-256 blob store (`put_blob` deduplicates across revisions & branches).
3. **Silent overwrites** → Optimistic concurrency check (`expected_parent_id`) + advisory TTL checkout locks (`acquire_lock` / `release_lock`).
4. **Blind diffs** → `semantic_diff()` classifies `no_change`, `dimensional_change`, `topological_change`, `artifact_only`, or `mixed_change` with exact parameter numeric deltas & op-level diffs.
5. **Broken parallel edits** → `three_way_merge()` auto-merges disjoint `params` / `ops` edits and explicitly surfaces conflicts with `base` / `ours` / `theirs` values.
6. **Lost review feedback** → Non-destructive overlay `comments` table with `layer`, `target_ref`, 3D `anchor_xyz`, and `open` / `resolved` status + immutable `approvals` audit trail.
7. **Broken offline handoffs** → Portable `.cadbundle.zip` (`export_bundle` / `import_bundle`) verifying zip limits and **every blob's SHA-256** before import.

---

## 3. Architecture

```mermaid
flowchart LR
    UI["ui/src/collab/CollabTab.tsx"] --> API["api/collab.py (/collab/*)"]
    CLI["collab/cli.py (python -m collab)"] --> STORE["collab/store.py\nSQLite + SHA-256 CAS Blobs"]
    API --> STORE
    API --> DIFF["collab/diff_merge.py\nSemantic Diff & 3-Way Merge"]
    API --> BUNDLE["collab/bundle.py\nSHA-256 Verified Share Bundles (.zip)"]
    STORE --> DB[("collab.db")]
    STORE --> BLOBS[("blobs/xx/<sha256>")]
```

---

## 4. Module Boundaries

- `collab/store.py`: `CollabStore` (projects, branches, immutable revisions, frozen versions, layered comments, immutable approvals audit trail, TTL checkout locks, SHA-256 blob CAS).
- `collab/diff_merge.py`: `semantic_diff()`, `three_way_merge()`, `SemanticDiff`, `MergeConflict`, `MergeResult`.
- `collab/bundle.py`: `export_bundle()`, `import_bundle()` with zip-size/entry caps and full SHA-256 integrity verification.
- `collab/cli.py` + `collab/__main__.py`: CLI commands (`create-project`, `commit`, `branch`, `diff`, `export`, `import`, `log`).
- `api/collab.py`: REST API mounted under `/collab` in `api/main.py`.
- `ui/src/collab/`: `collabApi.ts` and `CollabTab.tsx` mounted as the **Collab** tab in `ui/src/App.tsx`.

---

## 5. Honest Scope & Next Steps

- Real-time multi-cursor co-editing (CRDT/OT over WebSocket) and S3/remote sync server replication are future layers on top of this immutable CAS foundation.
- Binary CAD files (`.dwg`, `.step`, `.stl`) use checkout locks + SHA-256 diffs; automatic 3-way geometric merging applies to structured parametric `DesignTemplate` models.
- All bundle imports verify exact SHA-256 hashes before persisting blobs.
