---
name: cad-collab-versioning
description: Manage immutable CAD revisions, SHA-256 deduplicated blobs, lightweight branches, semantic diffs, 3-way merges, and verified share bundles.
---

# Cad-Lab Skill: Collaboration & Versioning

## Workflow
1. Commit immutable revisions via `cad_collab_create_revision` (or `python -m collab commit`).
2. Never pass around `Final_v3_REAL.step` — freeze named versions (`python -m collab`) and share SHA-256-verified `.cadbundle.zip` archives.
3. Use advisory TTL checkout locks for non-mergeable binary files (`.dwg`, `.sldprt`), and semantic 3-way merge for parametric `DesignTemplate` designs.
