from pathlib import Path
import importlib

ROOT = Path(__file__).resolve().parents[1]


def test_packages_import():
    for name in ["grammar", "twins", "checks", "search", "agents", "llm", "api", "eval"]:
        importlib.import_module(name)


def test_design_docs_present():
    # Claude Code reads these, so they must be in the repo
    docs = sorted(p.name for p in (ROOT / "docs").glob("CALIPER_*.md"))
    assert len(docs) == 9, f"expected 9 CALIPER docs in docs/, found {docs}"
