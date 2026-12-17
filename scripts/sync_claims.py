"""Copies the "Say" lines of eval/results_final/CLAIMS.md into the docs that quote them, so no number is retyped."""
# usage, from the repo root, after eval/build_final.py rebuilt the results package:
#   python scripts/sync_claims.py           rewrite README.md, docs/DEVPOST.md and docs/PITCH.md in place
#   python scripts/sync_claims.py --check   change nothing; exit 1 if a doc is out of date
# a doc marks what to fill in with HTML comments (GitHub doesn't show them):
#   <!-- claims:say -->            every Say line, word for word, then the "suggests" line
#   <!-- /claims:say -->
#   <!-- claim: Sweep (E2) -->...<!-- /claim -->     that line's sentence and its n
# standard library only, so it runs on a laptop without the Python stack

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAIMS = ROOT / "eval" / "results_final" / "CLAIMS.md"
DOCS = ("README.md", "docs/DEVPOST.md", "docs/PITCH.md")
_BULLET = re.compile(r"^- \*\*(?P<label>.+?):\*\* (?P<body>.*) \((?P<n>n = [^,;]*)[,;].*\)$")
_BLOCK = re.compile(r"(<!-- claims:say -->\n).*?(<!-- /claims:say -->)", re.S)
_ONE = re.compile(r"(<!-- claim: (?P<label>.+?) -->).*?(<!-- /claim -->)", re.S)


def read_claims(text: str) -> tuple[str, list[str], str, dict[str, str]]:
    """(commit, the Say lines as written, the line under them, label -> sentence with its n)."""
    commit = re.search(r"at commit (\S+)", text)
    say, after, short = [], "", {}
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:]
        elif section == "Say" and line.startswith("- "):
            say.append(line)
            m = _BULLET.match(line)
            if m:
                short[m["label"]] = f"{m['body']} ({m['n']})"
        elif section == "Say" and line.strip():
            after = line
    return (commit.group(1) if commit else "unknown"), say, after, short


def sync(doc: str, commit: str, say: list[str], after: str, short: dict[str, str]) -> tuple[str, list[str]]:
    missing: list[str] = []
    block = "\n".join([f"Copied word for word from `CLAIMS.md` (built at commit {commit}). If the two ever differ, "
                       "`CLAIMS.md` wins.", "", *say, "", after]) + "\n"
    doc = _BLOCK.sub(lambda m: m.group(1) + block + m.group(2), doc)

    def one(m: re.Match) -> str:
        if m["label"] not in short:
            missing.append(m["label"])
            return m.group(0)
        return f"{m.group(1)}{short[m['label']]}{m.group(3)}"

    return _ONE.sub(one, doc), missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Copy CLAIMS.md's Say lines into the docs that quote them.")
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if a doc is out of date")
    args = ap.parse_args(argv)
    commit, say, after, short = read_claims(CLAIMS.read_text(encoding="utf-8"))
    stale = lost = 0
    for name in DOCS:
        path = ROOT / name
        if not path.exists():
            continue
        old = path.read_text(encoding="utf-8")
        new, missing = sync(old, commit, say, after, short)
        for label in missing:
            print(f"{name}: CLAIMS.md has no line called {label!r}")
        lost += len(missing)
        stale += new != old
        if new != old and not args.check:
            path.write_text(new, encoding="utf-8")
        print(f"{name}: {'out of date' if new != old and args.check else 'updated' if new != old else 'up to date'}")
    # a quoted line CLAIMS.md no longer has is always an error; a stale doc only under --check
    return 1 if lost or (args.check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
