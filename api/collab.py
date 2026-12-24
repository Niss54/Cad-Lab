"""CAD Collaboration & Revision Control API routes (`/collab/*`).

Connects Caliper's UI and CLI to the content-addressed SQLite store (`collab/`).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from collab.bundle import export_bundle, import_bundle
from collab.diff_merge import semantic_diff, three_way_merge
from collab.store import CollabConflictError, CollabStore, LockError, ReviewStatus

router = APIRouter(prefix="/collab", tags=["collab"])

ROOT = Path(__file__).resolve().parents[1]


def _store() -> CollabStore:
    configured = os.getenv("COLLAB_STORE_DIR", "artifacts/collab")
    p = Path(configured)
    return CollabStore(p if p.is_absolute() else ROOT / p)


class CreateProjectBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    author: str = Field(default="niss", min_length=1, max_length=80)
    description: str = Field(default="", max_length=1000)


class CreateBranchBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    author: str = Field(default="niss", min_length=1, max_length=80)
    from_branch: str = "main"
    from_revision_id: str | None = None


class CommitRevisionBody(BaseModel):
    branch: str = "main"
    author: str = Field(default="niss", min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=500)
    template: dict[str, Any] | None = None
    expected_parent_id: str | None = None


class CreateVersionBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    revision_id: str
    author: str = Field(default="niss", min_length=1, max_length=80)
    note: str = ""


class MergeBody(BaseModel):
    base_rev_id: str
    ours_rev_id: str
    theirs_rev_id: str
    target_branch: str = "main"
    author: str = "niss"
    message: str = "Merge branch changes"
    resolutions: dict[str, Literal["ours", "theirs"]] = Field(default_factory=dict)
    commit: bool = False


class CommentBody(BaseModel):
    author: str = Field(default="niss", min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=2000)
    revision_id: str | None = None
    layer: str = "review_default"
    target_ref: str | None = None
    anchor_xyz: list[float] | None = None


class ResolveCommentBody(BaseModel):
    resolved_by: str = "niss"
    status: Literal["open", "resolved"] = "resolved"


class ReviewStatusBody(BaseModel):
    revision_id: str
    status: ReviewStatus
    author: str = "niss"
    note: str = ""


class LockBody(BaseModel):
    resource_key: str = Field(min_length=1, max_length=200)
    holder: str = Field(min_length=1, max_length=80)
    ttl_seconds: int = Field(default=1800, ge=30, le=86400)
    reason: str = ""


@router.get("/projects")
async def list_projects() -> dict[str, Any]:
    return {"projects": _store().list_projects()}


@router.post("/projects")
async def create_project(body: CreateProjectBody) -> dict[str, Any]:
    return _store().create_project(body.name, body.author, body.description)


@router.get("/projects/{project_id}/branches")
async def list_branches(project_id: str) -> dict[str, Any]:
    return {"branches": _store().list_branches(project_id)}


@router.post("/projects/{project_id}/branches")
async def create_branch(project_id: str, body: CreateBranchBody) -> dict[str, Any]:
    try:
        return _store().create_branch(
            project_id,
            body.name,
            body.author,
            from_revision_id=body.from_revision_id,
            from_branch=body.from_branch,
        )
    except CollabConflictError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/projects/{project_id}/revisions")
async def list_revisions(project_id: str, branch: str | None = None) -> dict[str, Any]:
    return {"revisions": _store().list_revisions(project_id, branch=branch)}


@router.post("/projects/{project_id}/revisions")
async def commit_revision(project_id: str, body: CommitRevisionBody) -> dict[str, Any]:
    try:
        return _store().commit_revision(
            project_id=project_id,
            branch=body.branch,
            author=body.author,
            message=body.message,
            template=body.template,
            expected_parent_id=body.expected_parent_id,
        )
    except CollabConflictError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/projects/{project_id}/versions")
async def list_versions(project_id: str) -> dict[str, Any]:
    return {"versions": _store().list_versions(project_id)}


@router.post("/projects/{project_id}/versions")
async def create_version(project_id: str, body: CreateVersionBody) -> dict[str, Any]:
    try:
        return _store().create_version(project_id, body.name, body.revision_id, body.author, body.note)
    except CollabConflictError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/diff")
async def diff_revisions(rev_a: str, rev_b: str) -> dict[str, Any]:
    st = _store()
    try:
        ra = st.get_revision(rev_a)
        rb = st.get_revision(rev_b)
    except KeyError as e:
        raise HTTPException(404, str(e))
    return semantic_diff(ra, rb).to_dict()


@router.post("/merge")
async def merge_revisions(body: MergeBody) -> dict[str, Any]:
    st = _store()
    try:
        base = st.get_revision(body.base_rev_id)
        ours = st.get_revision(body.ours_rev_id)
        theirs = st.get_revision(body.theirs_rev_id)
    except KeyError as e:
        raise HTTPException(404, str(e))

    res = three_way_merge(
        base.get("template") or {},
        ours.get("template") or {},
        theirs.get("template") or {},
        resolutions=body.resolutions,
    )
    out = res.to_dict()
    if body.commit and res.clean and res.merged_template is not None:
        merged_rev = st.commit_revision(
            project_id=ours["project_id"],
            branch=body.target_branch,
            author=body.author,
            message=body.message,
            template=res.merged_template,
            kind="merge",
            merge_parent_id=theirs["id"],
        )
        out["merged_revision"] = merged_rev
    return out


@router.get("/projects/{project_id}/comments")
async def list_comments(project_id: str, layer: str | None = None) -> dict[str, Any]:
    return {"comments": _store().list_comments(project_id, layer=layer)}


@router.post("/projects/{project_id}/comments")
async def add_comment(project_id: str, body: CommentBody) -> dict[str, Any]:
    return _store().add_comment(
        project_id=project_id,
        author=body.author,
        body=body.body,
        revision_id=body.revision_id,
        layer=body.layer,
        target_ref=body.target_ref,
        anchor_xyz=body.anchor_xyz,
    )


@router.patch("/comments/{comment_id}")
async def resolve_comment(comment_id: str, body: ResolveCommentBody) -> dict[str, Any]:
    try:
        return _store().resolve_comment(comment_id, body.resolved_by, body.status)
    except KeyError as e:
        raise HTTPException(404, str(e))


@router.get("/projects/{project_id}/approvals")
async def list_approvals(project_id: str, revision_id: str | None = None) -> dict[str, Any]:
    return {"approvals": _store().list_approvals(project_id, revision_id=revision_id)}


@router.post("/projects/{project_id}/status")
async def set_review_status(project_id: str, body: ReviewStatusBody) -> dict[str, Any]:
    try:
        return _store().set_review_status(project_id, body.revision_id, body.status, body.author, body.note)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/projects/{project_id}/locks")
async def list_locks(project_id: str) -> dict[str, Any]:
    return {"locks": _store().list_locks(project_id)}


@router.post("/projects/{project_id}/lock")
async def acquire_lock(project_id: str, body: LockBody) -> dict[str, Any]:
    try:
        return _store().acquire_lock(project_id, body.resource_key, body.holder, body.ttl_seconds, body.reason)
    except LockError as e:
        raise HTTPException(409, str(e))


@router.delete("/projects/{project_id}/lock")
async def release_lock(project_id: str, resource_key: str, holder: str, force: bool = False) -> dict[str, Any]:
    try:
        released = _store().release_lock(project_id, resource_key, holder, force=force)
        return {"released": released}
    except LockError as e:
        raise HTTPException(409, str(e))


@router.get("/projects/{project_id}/revisions/{revision_id}/bundle")
async def download_bundle(project_id: str, revision_id: str):
    st = _store()
    tmp = Path(tempfile.mkdtemp(prefix="caliper_bundle_")) / f"{revision_id}.zip"
    try:
        export_bundle(st, project_id, revision_id, tmp)
    except (KeyError, ValueError) as e:
        raise HTTPException(404, str(e))
    return FileResponse(tmp, filename=f"{revision_id}.cadbundle.zip", media_type="application/zip")


@router.post("/import-bundle")
async def upload_bundle(file: UploadFile = File(...), author: str = "niss") -> dict[str, Any]:
    data = await file.read(100 * 1024 * 1024 + 1)
    if len(data) > 100 * 1024 * 1024:
        raise HTTPException(413, "Bundle exceeds 100 MB cap.")
    with tempfile.TemporaryDirectory(prefix="caliper_imp_") as tmp:
        path = Path(tmp) / "bundle.zip"
        path.write_bytes(data)
        try:
            return import_bundle(_store(), path, imported_by=author)
        except Exception as e:
            raise HTTPException(422, f"Invalid bundle: {type(e).__name__}: {e}")
