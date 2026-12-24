"""Portable, SHA-256-verified CAD Share Bundles (.zip) for offline & cross-team handoffs."""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from collab.store import CollabStore

MAX_BUNDLE_ENTRIES = 2000
MAX_BUNDLE_UNZIPPED_BYTES = 500 * 1024 * 1024


def export_bundle(
    store: CollabStore,
    project_id: str,
    revision_id: str,
    out_path: str | Path,
) -> dict[str, Any]:
    """Export an immutable revision, its review comments, approvals, and deduplicated blobs to a .zip bundle."""
    rev = store.get_revision(revision_id, include_template=False)
    if rev["project_id"] != project_id:
        raise ValueError(f"Revision {revision_id!r} does not belong to project {project_id!r}")

    comments = [c for c in store.list_comments(project_id) if c.get("revision_id") in (revision_id, None)]
    approvals = store.list_approvals(project_id, revision_id=revision_id)

    blob_hashes: set[str] = set()
    if rev.get("template_sha256"):
        blob_hashes.add(rev["template_sha256"])
    for meta in (rev.get("artifacts") or {}).values():
        sha = meta.get("sha256")
        if isinstance(sha, str) and len(sha) == 64:
            blob_hashes.add(sha)

    manifest = {
        "schema": "cad-lab.share-bundle.v1",
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "project_id": project_id,
        "revision": rev,
        "comments": comments,
        "approvals": approvals,
        "blobs": sorted(blob_hashes),
    }

    dest = Path(out_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
        for sha in sorted(blob_hashes):
            data = store.get_blob(sha)
            z.writestr(f"blobs/{sha}", data)

    return {
        "bundle_path": str(dest),
        "revision_id": revision_id,
        "blobs_packed": len(blob_hashes),
        "comments_packed": len(comments),
        "bundle_size_bytes": dest.stat().st_size,
    }


def import_bundle(
    store: CollabStore,
    bundle_path: str | Path,
    target_project_name: str | None = None,
    imported_by: str = "niss",
    target_branch: str = "main",
) -> dict[str, Any]:
    """Verify zip limits and every blob SHA-256 before importing a share bundle into `store`."""
    src = Path(bundle_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Bundle not found: {src}")

    with zipfile.ZipFile(src, "r") as z:
        infos = z.infolist()
        if len(infos) > MAX_BUNDLE_ENTRIES:
            raise ValueError(f"Bundle has too many entries ({len(infos)} > {MAX_BUNDLE_ENTRIES})")
        total_bytes = sum(i.file_size for i in infos)
        if total_bytes > MAX_BUNDLE_UNZIPPED_BYTES:
            raise ValueError(f"Bundle exceeds max uncompressed size ({total_bytes:,} bytes)")

        manifest = json.loads(z.read("manifest.json").decode("utf-8"))
        if manifest.get("schema") != "cad-lab.share-bundle.v1":
            raise ValueError(f"Unsupported bundle schema: {manifest.get('schema')!r}")

        verified_blobs: dict[str, bytes] = {}
        for sha in manifest.get("blobs", []):
            raw = z.read(f"blobs/{sha}")
            actual = hashlib.sha256(raw).hexdigest()
            if actual != sha:
                raise ValueError(f"Bundle integrity error for blob {sha}: actual SHA-256 is {actual}")
            verified_blobs[sha] = raw

    # Insert verified blobs first
    for raw in verified_blobs.values():
        store.put_blob(raw)

    rev_meta = manifest["revision"]
    proj = store.create_project(
        name=target_project_name or f"Imported {rev_meta['id']}",
        author=imported_by,
        description=f"Imported from share bundle {src.name}",
    )
    tpl = None
    tpl_sha = rev_meta.get("template_sha256")
    if tpl_sha and tpl_sha in verified_blobs:
        tpl = json.loads(verified_blobs[tpl_sha].decode("utf-8"))

    new_rev = store.commit_revision(
        project_id=proj["id"],
        branch=target_branch,
        author=rev_meta.get("author", imported_by),
        message=f"[imported] {rev_meta.get('message', '')}".strip(),
        template=tpl,
        artifacts=rev_meta.get("artifacts") or {},
        metrics=rev_meta.get("metrics") or {},
    )

    for c in manifest.get("comments", []):
        store.add_comment(
            project_id=proj["id"],
            author=c.get("author", "reviewer"),
            body=c.get("body", ""),
            revision_id=new_rev["id"],
            layer=c.get("layer", "review_default"),
            target_ref=c.get("target_ref"),
            anchor_xyz=c.get("anchor_xyz"),
        )

    return {
        "project": proj,
        "revision": new_rev,
        "blobs_verified": len(verified_blobs),
        "comments_imported": len(manifest.get("comments", [])),
    }
