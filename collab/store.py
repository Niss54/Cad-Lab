"""Content-addressed SQLite revision store for CAD models, branches, versions, reviews & locks.

Core invariants:
1. Revisions are immutable once committed (append-only DAG, Onshape microversion style).
2. Binary CAD files (STL/STEP/3MF/OBJ/DXF/DWG) are stored once by SHA-256 (`blobs/<xx>/<sha256>`).
3. Branches are lightweight pointers — creating a branch never duplicates heavy CAD files.
4. Versions are frozen named milestones referencing an immutable revision.
5. Review comments & sign-offs live in non-destructive overlay layers (OpenUSD style).
6. Advisory locks carry a TTL so a disconnected teammate never deadlocks a team.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

ReviewStatus = Literal["draft", "in_review", "approved", "rejected", "released"]
ALLOWED_REVIEW_STATUSES = {"draft", "in_review", "approved", "rejected", "released"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS project (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT DEFAULT '',
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS blob (
  sha256 TEXT PRIMARY KEY,
  size_bytes INTEGER NOT NULL,
  storage_rel TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS revision (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(id),
  branch TEXT NOT NULL,
  parent_id TEXT REFERENCES revision(id),
  merge_parent_id TEXT REFERENCES revision(id),
  kind TEXT NOT NULL DEFAULT 'microversion',
  author TEXT NOT NULL,
  message TEXT NOT NULL,
  template_sha256 TEXT,
  artifacts_json TEXT NOT NULL DEFAULT '{}',
  metrics_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS branch (
  project_id TEXT NOT NULL REFERENCES project(id),
  name TEXT NOT NULL,
  head_revision_id TEXT REFERENCES revision(id),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, name)
);

CREATE TABLE IF NOT EXISTS version_tag (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(id),
  name TEXT NOT NULL,
  revision_id TEXT NOT NULL REFERENCES revision(id),
  author TEXT NOT NULL,
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  UNIQUE (project_id, name)
);

CREATE TABLE IF NOT EXISTS comment (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(id),
  revision_id TEXT REFERENCES revision(id),
  layer TEXT NOT NULL DEFAULT 'review_default',
  author TEXT NOT NULL,
  target_ref TEXT,
  anchor_xyz_json TEXT,
  body TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  created_at TEXT NOT NULL,
  resolved_at TEXT,
  resolved_by TEXT
);

CREATE TABLE IF NOT EXISTS approval (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(id),
  revision_id TEXT NOT NULL REFERENCES revision(id),
  status TEXT NOT NULL,
  author TEXT NOT NULL,
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lock_lease (
  project_id TEXT NOT NULL REFERENCES project(id),
  resource_key TEXT NOT NULL,
  holder TEXT NOT NULL,
  reason TEXT DEFAULT '',
  acquired_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  PRIMARY KEY (project_id, resource_key)
);

CREATE INDEX IF NOT EXISTS idx_rev_project_branch ON revision(project_id, branch);
CREATE INDEX IF NOT EXISTS idx_comment_project ON comment(project_id, layer);
CREATE INDEX IF NOT EXISTS idx_approval_rev ON approval(revision_id);
"""


class CollabConflictError(RuntimeError):
    """Raised on conflicting branch/version/merge operations."""


class LockError(RuntimeError):
    """Raised when a resource is locked by another teammate."""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


class CollabStore:
    """SQLite + content-addressed blob storage for team CAD collaboration."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.blobs_dir = self.root_dir / "blobs"
        self.db_path = self.root_dir / "collab.db"
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con:
            con.executescript(SCHEMA)
            con.commit()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    # --- Content-addressed blob storage ---

    def put_blob(self, data: bytes) -> dict[str, Any]:
        """Store bytes once keyed by SHA-256. Returns {sha256, size_bytes, deduplicated}."""
        sha = hashlib.sha256(data).hexdigest()
        rel = f"{sha[:2]}/{sha}"
        target = self.blobs_dir / rel
        deduplicated = target.is_file()
        if not deduplicated:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)
        with closing(self._connect()) as con:
            con.execute(
                "INSERT OR IGNORE INTO blob(sha256, size_bytes, storage_rel, created_at) VALUES(?,?,?,?)",
                (sha, len(data), rel, _now_iso()),
            )
            con.commit()
        return {"sha256": sha, "size_bytes": len(data), "deduplicated": deduplicated}

    def put_file(self, path: str | Path) -> dict[str, Any]:
        p = Path(path).resolve()
        data = p.read_bytes()
        info = self.put_blob(data)
        info["filename"] = p.name
        return info

    def get_blob(self, sha256: str) -> bytes:
        with closing(self._connect()) as con:
            row = con.execute("SELECT storage_rel FROM blob WHERE sha256 = ?", (sha256,)).fetchone()
        if not row:
            raise FileNotFoundError(f"Blob not found: {sha256}")
        p = self.blobs_dir / row["storage_rel"]
        data = p.read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        if actual != sha256:
            raise ValueError(f"Blob integrity failure: expected {sha256}, got {actual}")
        return data

    def blob_count(self) -> int:
        with closing(self._connect()) as con:
            row = con.execute("SELECT COUNT(*) AS n FROM blob").fetchone()
            return int(row["n"])

    # --- Projects & Branches ---

    def create_project(self, name: str, author: str, description: str = "", project_id: str | None = None) -> dict[str, Any]:
        pid = project_id or _new_id("proj")
        now = _now_iso()
        with closing(self._connect()) as con:
            con.execute(
                "INSERT INTO project(id, name, description, created_by, created_at) VALUES(?,?,?,?,?)",
                (pid, name, description, author, now),
            )
            con.execute(
                "INSERT INTO branch(project_id, name, head_revision_id, created_by, created_at) VALUES(?,?,?,?,?)",
                (pid, "main", None, author, now),
            )
            con.commit()
        return {"id": pid, "name": name, "description": description, "created_by": author, "created_at": now}

    def list_projects(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            rows = con.execute("SELECT * FROM project ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def create_branch(
        self,
        project_id: str,
        name: str,
        author: str,
        from_revision_id: str | None = None,
        from_branch: str = "main",
    ) -> dict[str, Any]:
        if not name or "/" in name and ".." in name:
            raise ValueError("Invalid branch name")
        with closing(self._connect()) as con:
            if from_revision_id is None:
                b = con.execute(
                    "SELECT head_revision_id FROM branch WHERE project_id = ? AND name = ?",
                    (project_id, from_branch),
                ).fetchone()
                if b is None:
                    raise ValueError(f"Source branch {from_branch!r} not found")
                from_revision_id = b["head_revision_id"]
            else:
                r = con.execute(
                    "SELECT id FROM revision WHERE id = ? AND project_id = ?",
                    (from_revision_id, project_id),
                ).fetchone()
                if r is None:
                    raise ValueError(f"Revision {from_revision_id!r} not found in project {project_id!r}")
            exists = con.execute(
                "SELECT 1 FROM branch WHERE project_id = ? AND name = ?",
                (project_id, name),
            ).fetchone()
            if exists:
                raise CollabConflictError(f"Branch {name!r} already exists in project {project_id!r}")
            now = _now_iso()
            con.execute(
                "INSERT INTO branch(project_id, name, head_revision_id, created_by, created_at) VALUES(?,?,?,?,?)",
                (project_id, name, from_revision_id, author, now),
            )
            con.commit()
        return {
            "project_id": project_id,
            "name": name,
            "head_revision_id": from_revision_id,
            "created_by": author,
            "created_at": now,
        }

    def list_branches(self, project_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT * FROM branch WHERE project_id = ? ORDER BY name ASC",
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Immutable Revisions & Frozen Versions ---

    def commit_revision(
        self,
        project_id: str,
        branch: str,
        author: str,
        message: str,
        template: dict[str, Any] | None = None,
        artifacts: dict[str, dict[str, Any]] | None = None,
        metrics: dict[str, Any] | None = None,
        kind: Literal["microversion", "version", "merge"] = "microversion",
        merge_parent_id: str | None = None,
        expected_parent_id: str | None = None,
        revision_id: str | None = None,
    ) -> dict[str, Any]:
        """Append an immutable revision to a branch with optimistic parent concurrency check."""
        template_sha: str | None = None
        if template is not None:
            tpl_bytes = json.dumps(template, sort_keys=True, separators=(",", ":")).encode("utf-8")
            template_sha = self.put_blob(tpl_bytes)["sha256"]

        with closing(self._connect()) as con:
            b = con.execute(
                "SELECT head_revision_id FROM branch WHERE project_id = ? AND name = ?",
                (project_id, branch),
            ).fetchone()
            if b is None:
                raise ValueError(f"Branch {branch!r} not found in project {project_id!r}")
            parent_id = b["head_revision_id"]
            if expected_parent_id is not None and parent_id != expected_parent_id:
                raise CollabConflictError(
                    f"Optimistic concurrency conflict on branch {branch!r}: "
                    f"expected head {expected_parent_id!r}, actual head is {parent_id!r}. Pull/merge before committing."
                )

            rid = revision_id or _new_id("rev")
            now = _now_iso()
            con.execute(
                """INSERT INTO revision(
                    id, project_id, branch, parent_id, merge_parent_id, kind,
                    author, message, template_sha256, artifacts_json, metrics_json, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rid,
                    project_id,
                    branch,
                    parent_id,
                    merge_parent_id,
                    kind,
                    author,
                    message,
                    template_sha,
                    json.dumps(artifacts or {}, sort_keys=True),
                    json.dumps(metrics or {}, sort_keys=True),
                    now,
                ),
            )
            con.execute(
                "UPDATE branch SET head_revision_id = ? WHERE project_id = ? AND name = ?",
                (rid, project_id, branch),
            )
            con.commit()

        return self.get_revision(rid)

    def get_revision(self, revision_id: str, include_template: bool = True) -> dict[str, Any]:
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM revision WHERE id = ?", (revision_id,)).fetchone()
        if row is None:
            raise KeyError(f"Revision not found: {revision_id}")
        out = dict(row)
        out["artifacts"] = json.loads(out.pop("artifacts_json") or "{}")
        out["metrics"] = json.loads(out.pop("metrics_json") or "{}")
        if include_template and out.get("template_sha256"):
            out["template"] = json.loads(self.get_blob(out["template_sha256"]).decode("utf-8"))
        else:
            out["template"] = None
        return out

    def list_revisions(self, project_id: str, branch: str | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            if branch:
                rows = con.execute(
                    "SELECT id FROM revision WHERE project_id = ? AND branch = ? ORDER BY created_at DESC, rowid DESC",
                    (project_id, branch),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT id FROM revision WHERE project_id = ? ORDER BY created_at DESC, rowid DESC",
                    (project_id,),
                ).fetchall()
        return [self.get_revision(r["id"], include_template=False) for r in rows]

    def create_version(
        self,
        project_id: str,
        name: str,
        revision_id: str,
        author: str,
        note: str = "",
    ) -> dict[str, Any]:
        """Freeze an immutable named Version milestone pointing to `revision_id`."""
        vid = _new_id("ver")
        now = _now_iso()
        with closing(self._connect()) as con:
            r = con.execute(
                "SELECT id FROM revision WHERE id = ? AND project_id = ?",
                (revision_id, project_id),
            ).fetchone()
            if r is None:
                raise ValueError(f"Revision {revision_id!r} not found in project {project_id!r}")
            try:
                con.execute(
                    "INSERT INTO version_tag(id, project_id, name, revision_id, author, note, created_at) VALUES(?,?,?,?,?,?,?)",
                    (vid, project_id, name, revision_id, author, note, now),
                )
                con.commit()
            except sqlite3.IntegrityError:
                raise CollabConflictError(f"Version {name!r} already exists in project {project_id!r}")
        return {"id": vid, "project_id": project_id, "name": name, "revision_id": revision_id, "author": author, "note": note, "created_at": now}

    def list_versions(self, project_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT * FROM version_tag WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Non-destructive review comment layers (OpenUSD opinion style) ---

    def add_comment(
        self,
        project_id: str,
        author: str,
        body: str,
        revision_id: str | None = None,
        layer: str = "review_default",
        target_ref: str | None = None,
        anchor_xyz: list[float] | None = None,
    ) -> dict[str, Any]:
        cid = _new_id("cmt")
        now = _now_iso()
        anchor_json = json.dumps([round(float(v), 4) for v in anchor_xyz]) if anchor_xyz is not None else None
        with closing(self._connect()) as con:
            con.execute(
                """INSERT INTO comment(
                    id, project_id, revision_id, layer, author, target_ref,
                    anchor_xyz_json, body, status, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (cid, project_id, revision_id, layer, author, target_ref, anchor_json, body, "open", now),
            )
            con.commit()
        return {
            "id": cid,
            "project_id": project_id,
            "revision_id": revision_id,
            "layer": layer,
            "author": author,
            "target_ref": target_ref,
            "anchor_xyz": json.loads(anchor_json) if anchor_json else None,
            "body": body,
            "status": "open",
            "created_at": now,
            "resolved_at": None,
            "resolved_by": None,
        }

    def list_comments(self, project_id: str, layer: str | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            if layer:
                rows = con.execute(
                    "SELECT * FROM comment WHERE project_id = ? AND layer = ? ORDER BY created_at ASC",
                    (project_id, layer),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM comment WHERE project_id = ? ORDER BY created_at ASC",
                    (project_id,),
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            raw_anchor = d.pop("anchor_xyz_json")
            d["anchor_xyz"] = json.loads(raw_anchor) if raw_anchor else None
            out.append(d)
        return out

    def resolve_comment(self, comment_id: str, resolved_by: str, status: Literal["open", "resolved"] = "resolved") -> dict[str, Any]:
        now = _now_iso() if status == "resolved" else None
        by = resolved_by if status == "resolved" else None
        with closing(self._connect()) as con:
            cur = con.execute(
                "UPDATE comment SET status = ?, resolved_at = ?, resolved_by = ? WHERE id = ?",
                (status, now, by, comment_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Comment not found: {comment_id}")
            con.commit()
            row = con.execute("SELECT * FROM comment WHERE id = ?", (comment_id,)).fetchone()
        d = dict(row)
        raw_anchor = d.pop("anchor_xyz_json")
        d["anchor_xyz"] = json.loads(raw_anchor) if raw_anchor else None
        return d

    # --- Immutable Approval Audit Trail ---

    def set_review_status(
        self,
        project_id: str,
        revision_id: str,
        status: ReviewStatus,
        author: str,
        note: str = "",
    ) -> dict[str, Any]:
        if status not in ALLOWED_REVIEW_STATUSES:
            raise ValueError(f"Invalid review status {status!r}. Allowed: {sorted(ALLOWED_REVIEW_STATUSES)}")
        aid = _new_id("apr")
        now = _now_iso()
        with closing(self._connect()) as con:
            r = con.execute(
                "SELECT id FROM revision WHERE id = ? AND project_id = ?",
                (revision_id, project_id),
            ).fetchone()
            if r is None:
                raise ValueError(f"Revision {revision_id!r} not found in project {project_id!r}")
            con.execute(
                "INSERT INTO approval(id, project_id, revision_id, status, author, note, created_at) VALUES(?,?,?,?,?,?,?)",
                (aid, project_id, revision_id, status, author, note, now),
            )
            con.commit()
        return {"id": aid, "project_id": project_id, "revision_id": revision_id, "status": status, "author": author, "note": note, "created_at": now}

    def list_approvals(self, project_id: str, revision_id: str | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as con:
            if revision_id:
                rows = con.execute(
                    "SELECT * FROM approval WHERE project_id = ? AND revision_id = ? ORDER BY created_at DESC",
                    (project_id, revision_id),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM approval WHERE project_id = ? ORDER BY created_at DESC",
                    (project_id,),
                ).fetchall()
        return [dict(r) for r in rows]

    # --- Advisory Checkout Leases (for non-mergeable binary CAD files) ---

    def acquire_lock(
        self,
        project_id: str,
        resource_key: str,
        holder: str,
        ttl_seconds: int = 1800,
        reason: str = "",
        now_dt: datetime | None = None,
    ) -> dict[str, Any]:
        now = now_dt or datetime.now(UTC)
        expires = now + timedelta(seconds=max(1, ttl_seconds))
        with closing(self._connect()) as con:
            row = con.execute(
                "SELECT * FROM lock_lease WHERE project_id = ? AND resource_key = ?",
                (project_id, resource_key),
            ).fetchone()
            if row is not None:
                cur_exp = datetime.fromisoformat(row["expires_at"])
                if cur_exp > now and row["holder"] != holder:
                    raise LockError(
                        f"{resource_key!r} is checked out by {row['holder']!r} until {row['expires_at']}."
                    )
            con.execute(
                """INSERT INTO lock_lease(project_id, resource_key, holder, reason, acquired_at, expires_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(project_id, resource_key) DO UPDATE SET
                    holder=excluded.holder, reason=excluded.reason,
                    acquired_at=excluded.acquired_at, expires_at=excluded.expires_at""",
                (project_id, resource_key, holder, reason, now.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds")),
            )
            con.commit()
        return {
            "project_id": project_id,
            "resource_key": resource_key,
            "holder": holder,
            "reason": reason,
            "acquired_at": now.isoformat(timespec="seconds"),
            "expires_at": expires.isoformat(timespec="seconds"),
        }

    def release_lock(self, project_id: str, resource_key: str, holder: str, force: bool = False) -> bool:
        with closing(self._connect()) as con:
            row = con.execute(
                "SELECT holder FROM lock_lease WHERE project_id = ? AND resource_key = ?",
                (project_id, resource_key),
            ).fetchone()
            if row is None:
                return False
            if not force and row["holder"] != holder:
                raise LockError(f"Only {row['holder']!r} can release lock on {resource_key!r} (use force=True for admin override).")
            con.execute("DELETE FROM lock_lease WHERE project_id = ? AND resource_key = ?", (project_id, resource_key))
            con.commit()
            return True

    def get_lock(self, project_id: str, resource_key: str, now_dt: datetime | None = None) -> dict[str, Any] | None:
        now = now_dt or datetime.now(UTC)
        with closing(self._connect()) as con:
            row = con.execute(
                "SELECT * FROM lock_lease WHERE project_id = ? AND resource_key = ?",
                (project_id, resource_key),
            ).fetchone()
            if row is None:
                return None
            if datetime.fromisoformat(row["expires_at"]) <= now:
                con.execute("DELETE FROM lock_lease WHERE project_id = ? AND resource_key = ?", (project_id, resource_key))
                con.commit()
                return None
            return dict(row)

    def list_locks(self, project_id: str, now_dt: datetime | None = None) -> list[dict[str, Any]]:
        now = now_dt or datetime.now(UTC)
        with closing(self._connect()) as con:
            rows = con.execute("SELECT * FROM lock_lease WHERE project_id = ?", (project_id,)).fetchall()
            active = []
            expired_keys = []
            for r in rows:
                if datetime.fromisoformat(r["expires_at"]) <= now:
                    expired_keys.append(r["resource_key"])
                else:
                    active.append(dict(r))
            for k in expired_keys:
                con.execute("DELETE FROM lock_lease WHERE project_id = ? AND resource_key = ?", (project_id, k))
            if expired_keys:
                con.commit()
            return active
