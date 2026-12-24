"""CLI for Cad-Lab Collaboration & Revision Control: `python -m collab <command>`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from collab.bundle import export_bundle, import_bundle
from collab.diff_merge import semantic_diff, three_way_merge
from collab.store import CollabStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m collab", description="Cad-Lab Collaboration CLI")
    parser.add_argument("--store", default=".collab_store", help="Directory for collab.db and content-addressed blobs")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("create-project", help="Create a collaborative CAD project")
    p_init.add_argument("name")
    p_init.add_argument("--author", default="niss")

    p_commit = sub.add_parser("commit", help="Commit an immutable revision")
    p_commit.add_argument("project_id")
    p_commit.add_argument("--branch", default="main")
    p_commit.add_argument("--author", default="niss")
    p_commit.add_argument("-m", "--message", required=True)
    p_commit.add_argument("--template", help="Path to DesignTemplate JSON")
    p_commit.add_argument("--file", action="append", default=[], help="Binary CAD artifact path (repeatable)")

    p_branch = sub.add_parser("branch", help="Create a lightweight branch pointer")
    p_branch.add_argument("project_id")
    p_branch.add_argument("name")
    p_branch.add_argument("--from-branch", default="main")
    p_branch.add_argument("--author", default="niss")

    p_diff = sub.add_parser("diff", help="Run semantic CAD diff between two revisions")
    p_diff.add_argument("rev_a")
    p_diff.add_argument("rev_b")

    p_exp = sub.add_parser("export", help="Export SHA-256-verified portable share bundle (.zip)")
    p_exp.add_argument("project_id")
    p_exp.add_argument("revision_id")
    p_exp.add_argument("out_zip")

    p_imp = sub.add_parser("import", help="Verify and import a portable share bundle (.zip)")
    p_imp.add_argument("bundle_zip")
    p_imp.add_argument("--author", default="niss")

    p_log = sub.add_parser("log", help="Show revision history for a project")
    p_log.add_argument("project_id")
    p_log.add_argument("--branch", default=None)

    args = parser.parse_args(argv)
    store = CollabStore(args.store)

    if args.cmd == "create-project":
        print(json.dumps(store.create_project(args.name, args.author), indent=2))
        return 0

    if args.cmd == "commit":
        tpl = json.loads(Path(args.template).read_text(encoding="utf-8")) if args.template else None
        artifacts = {}
        for f in args.file:
            p = Path(f)
            info = store.put_file(p)
            artifacts[p.name] = info
        rev = store.commit_revision(args.project_id, args.branch, args.author, args.message, template=tpl, artifacts=artifacts)
        print(json.dumps(rev, indent=2))
        return 0

    if args.cmd == "branch":
        print(json.dumps(store.create_branch(args.project_id, args.name, args.author, from_branch=args.from_branch), indent=2))
        return 0

    if args.cmd == "diff":
        d = semantic_diff(store.get_revision(args.rev_a), store.get_revision(args.rev_b))
        print(json.dumps(d.to_dict(), indent=2))
        return 0

    if args.cmd == "export":
        print(json.dumps(export_bundle(store, args.project_id, args.revision_id, args.out_zip), indent=2))
        return 0

    if args.cmd == "import":
        print(json.dumps(import_bundle(store, args.bundle_zip, imported_by=args.author), indent=2))
        return 0

    if args.cmd == "log":
        print(json.dumps(store.list_revisions(args.project_id, branch=args.branch), indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
