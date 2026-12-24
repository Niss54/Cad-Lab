"""CAD Collaboration & Revision Control engine for Cad-Lab.

Inspired by:
- Onshape's immutable microversion/version/branch/merge history graph
- OpenUSD's non-destructive layered review opinions
- Git's content-addressed SHA-256 blob storage (deduplicating heavy CAD binaries)
- Semantic parametric CAD diff & 3-way merge (never blind binary or text-line diffs)
- Advisory checkout leases with TTL expiry for non-mergeable binary CAD files
"""

from collab.bundle import export_bundle, import_bundle
from collab.diff_merge import (
    MergeConflict,
    MergeResult,
    SemanticDiff,
    semantic_diff,
    three_way_merge,
)
from collab.store import CollabConflictError, CollabStore, LockError

__all__ = [
    "CollabConflictError",
    "CollabStore",
    "LockError",
    "MergeConflict",
    "MergeResult",
    "SemanticDiff",
    "export_bundle",
    "import_bundle",
    "semantic_diff",
    "three_way_merge",
]
