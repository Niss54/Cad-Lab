"""SQLite storage for runs, designs, samples and reports (CALIPER_02 §12)."""

import json
import logging
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
# STL and PNG files of an exported real run, so its replay works offline (scripts/export_run.py)
DEMO_ASSETS = ROOT / "fixtures" / "demo_assets"
# design ids end up in file paths, so keep them to plain characters
_DESIGN_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
# a replay puts its own run id in front of every recorded design id
_REPLAY_PREFIX = re.compile(r"^run_[0-9a-f]{8}-")

SCHEMA = """
CREATE TABLE IF NOT EXISTS run (
  id TEXT PRIMARY KEY,
  request TEXT,
  device_id TEXT,
  constraint_json TEXT,
  mode TEXT,
  n_designers INTEGER,
  started_at TEXT,
  source TEXT,
  stopped TEXT
);
CREATE TABLE IF NOT EXISTS design (
  id TEXT PRIMARY KEY,
  run_id TEXT REFERENCES run(id),
  parent_id TEXT,
  hint TEXT,
  template_json TEXT,
  tokens INTEGER,
  gen_seconds REAL,
  status TEXT
);
CREATE TABLE IF NOT EXISTS sample (
  id TEXT PRIMARY KEY,
  design_id TEXT REFERENCES design(id),
  params_json TEXT
);
CREATE TABLE IF NOT EXISTS report (
  sample_id TEXT PRIMARY KEY REFERENCES sample(id),
  passed INTEGER,
  score REAL,
  report_json TEXT,
  stl_path TEXT
);
CREATE INDEX IF NOT EXISTS design_run ON design(run_id);
CREATE INDEX IF NOT EXISTS sample_design ON sample(design_id);
"""


def _from_root(name: str, default: str) -> Path:
    # relative paths in .env are relative to the repo, not to wherever we were started
    path = Path(os.getenv(name, default))
    return path if path.is_absolute() else ROOT / path


def db_path() -> Path:
    return _from_root("DB_PATH", "caliper.db")


def artifact_dir() -> Path:
    return _from_root("ARTIFACT_DIR", "artifacts")


def _recorded_stl(design_id: str) -> Path | None:
    try:
        with closing(_connect()) as con:
            row = con.execute(
                "SELECT r.stl_path FROM report r JOIN sample s ON s.id = r.sample_id"
                " WHERE s.design_id = ? AND r.stl_path IS NOT NULL ORDER BY r.passed DESC, r.score DESC LIMIT 1",
                (design_id,),
            ).fetchone()
    except sqlite3.Error as e:
        log.warning("stl lookup for %s failed: %s", design_id, e)
        return None
    return Path(row["stl_path"]) if row else None


def find_asset(design_id: str, suffix: str) -> Path | None:
    """A design's .stl or .png: next to its recorded STL, in ARTIFACT_DIR, or in the demo assets."""
    if not _DESIGN_ID.match(design_id):
        return None
    candidates = []
    recorded = _recorded_stl(design_id)
    if recorded:
        candidates.append(recorded.with_suffix(suffix))
    # DEMO_ASSETS_DIR points replay at an export's assets before they are committed (scripts/replay_check.py)
    demo_assets = Path(os.environ["DEMO_ASSETS_DIR"]) if os.getenv("DEMO_ASSETS_DIR") else DEMO_ASSETS
    # a replayed design is also found under the id it was recorded with
    for name in dict.fromkeys([design_id, _REPLAY_PREFIX.sub("", design_id, count=1)]):
        candidates += [artifact_dir() / f"{name}{suffix}", demo_assets / f"{name}{suffix}"]
    return next((p for p in candidates if p.is_file()), None)


def find_stl(design_id: str) -> Path | None:
    return find_asset(design_id, ".stl")


def find_png(design_id: str) -> Path | None:
    return find_asset(design_id, ".png")


def run_log_path(run_id: str) -> Path:
    # every event of a live run, one JSON per line; scripts/export_run.py reads it
    return artifact_dir() / "runs" / f"{run_id}.jsonl"


def append_run_log(run_id: str, text: str) -> None:
    try:
        path = run_log_path(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError as e:
        log.warning("run log for %s: %s", run_id, e)


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path(), timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _write(sql: str, params: tuple) -> bool:
    # a failed write is logged and retried once; it never stops the run
    for attempt in (1, 2):
        try:
            with closing(_connect()) as con, con:
                con.execute(sql, params)
            return True
        except sqlite3.Error as e:
            log.warning("db write failed (try %d): %s", attempt, e)
    return False


def init() -> None:
    try:
        db_path().parent.mkdir(parents=True, exist_ok=True)
        with closing(_connect()) as con:
            con.executescript(SCHEMA)
            # databases made before the source and stopped columns existed get them added
            have = {row["name"] for row in con.execute("PRAGMA table_info(run)")}
            for column in ("source", "stopped"):
                if column not in have:
                    con.execute(f"ALTER TABLE run ADD COLUMN {column} TEXT")
    except (OSError, sqlite3.Error) as e:
        log.error("could not create tables in %s: %s", db_path(), e)


def save_run(
    run_id: str, request: str, device_id: str | None, mode: str, n_designers: int, started_at: str, source: str
) -> bool:
    # mode is the design mode (grammar or freeform); source is live, replay or eval (a run started by a script)
    return _write(
        "INSERT INTO run (id, request, device_id, mode, n_designers, started_at, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, request, device_id, mode, n_designers, started_at, source),
    )


def set_stopped(run_id: str, reason: str) -> bool:
    # why a run ended early: stopped by the user, or replaced by a new request
    return _write("UPDATE run SET stopped = ? WHERE id = ?", (reason, run_id))


def set_constraint(run_id: str, constraint_json: str) -> bool:
    return _write("UPDATE run SET constraint_json = ? WHERE id = ?", (constraint_json, run_id))


# saving the same id again updates the row (e.g. a design's status changes)
def save_design(
    design_id: str,
    run_id: str,
    status: str,
    hint: str | None = None,
    template_json: str | None = None,
    parent_id: str | None = None,
    tokens: int | None = None,
    gen_seconds: float | None = None,
) -> bool:
    return _write(
        "INSERT OR REPLACE INTO design (id, run_id, parent_id, hint, template_json, tokens, gen_seconds, status)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (design_id, run_id, parent_id, hint, template_json, tokens, gen_seconds, status),
    )


def save_sample(sample_id: str, design_id: str, params_json: str) -> bool:
    return _write(
        "INSERT OR REPLACE INTO sample (id, design_id, params_json) VALUES (?, ?, ?)",
        (sample_id, design_id, params_json),
    )


def save_report(sample_id: str, passed: bool, score: float | None, report_json: str, stl_path: str | None) -> bool:
    return _write(
        "INSERT OR REPLACE INTO report (sample_id, passed, score, report_json, stl_path) VALUES (?, ?, ?, ?, ?)",
        (sample_id, int(passed), score, report_json, stl_path),
    )


def _json(text: str | None):
    return json.loads(text) if text else None


def design_record(design_id: str) -> dict | None:
    """What a passed design was made for: its run's device and constraint sheet, and its best passing report."""
    if not db_path().is_file():
        # no runs recorded on this machine; don't create an empty database just to look
        return None
    try:
        with closing(_connect()) as con:
            row = con.execute(
                "SELECT d.run_id, ru.device_id, ru.constraint_json FROM design d JOIN run ru ON ru.id = d.run_id"
                " WHERE d.id = ?",
                (design_id,),
            ).fetchone()
            if row is None:
                return None
            best = con.execute(
                "SELECT r.report_json FROM report r JOIN sample s ON s.id = r.sample_id"
                " WHERE s.design_id = ? AND r.passed = 1 ORDER BY r.score DESC LIMIT 1",
                (design_id,),
            ).fetchone()
    except sqlite3.Error as e:
        log.warning("design lookup for %s failed: %s", design_id, e)
        return None
    return {
        "run_id": row["run_id"],
        "device_id": row["device_id"],
        "sheet": _json(row["constraint_json"]),
        "report": _json(best["report_json"]) if best else None,
    }


def get_run(run_id: str) -> dict | None:
    """The run, its designs, and each design's best passing report (highest score)."""
    with closing(_connect()) as con:
        run = con.execute("SELECT * FROM run WHERE id = ?", (run_id,)).fetchone()
        if run is None:
            return None
        # the passed designs, as before; checked ones are saved too, for their downloads (design_files)
        designs = con.execute(
            "SELECT * FROM design WHERE run_id = ? AND status = 'passed' ORDER BY rowid", (run_id,)
        ).fetchall()
        best = con.execute(
            "SELECT s.design_id, r.report_json, r.stl_path FROM report r"
            " JOIN sample s ON s.id = r.sample_id JOIN design d ON d.id = s.design_id"
            " WHERE d.run_id = ? AND r.passed = 1 ORDER BY r.score ASC",
            (run_id,),
        ).fetchall()
    # sorted ascending, so the last row per design is its best
    best_by_design = {row["design_id"]: row for row in best}
    out_designs = []
    for d in designs:
        b = best_by_design.get(d["id"])
        out_designs.append({
            "id": d["id"],
            "parent_id": d["parent_id"],
            "hint": d["hint"],
            "template": _json(d["template_json"]),
            "tokens": d["tokens"],
            "gen_seconds": d["gen_seconds"],
            "status": d["status"],
            "best_report": _json(b["report_json"]) if b else None,
            "stl_url": f"/designs/{d['id']}/stl" if b else None,
            # same lookups the file routes use, so the UI only asks for files that exist
            "has_stl": find_stl(d["id"]) is not None,
            "has_png": find_png(d["id"]) is not None,
        })
    return {
        "run": {
            "id": run["id"],
            "request": run["request"],
            "device_id": run["device_id"],
            "constraint": _json(run["constraint_json"]),
            "mode": run["mode"],
            "source": run["source"],
            "stopped": run["stopped"],
            "n_designers": run["n_designers"],
            "started_at": run["started_at"],
        },
        "designs": out_designs,
    }


def list_runs(limit: int = 10) -> list[dict]:
    """The latest runs, newest first: what was asked, when, on which device, and how many designs passed."""
    if not db_path().is_file():
        return []
    try:
        with closing(_connect()) as con:
            rows = con.execute(
                "SELECT r.id, r.request, r.device_id, r.n_designers, r.started_at, r.source,"
                " (SELECT COUNT(*) FROM design d WHERE d.run_id = r.id AND d.status = 'passed') AS winners"
                " FROM run r ORDER BY r.started_at DESC, r.rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
    except sqlite3.Error as e:
        log.warning("run list failed: %s", e)
        return []
    return [dict(row) for row in rows]


def design_files(design_id: str) -> dict | None:
    """Everything saved for one checked design, passed or not: its run, its template and its best report."""
    if not _DESIGN_ID.match(design_id) or not db_path().is_file():
        return None
    try:
        with closing(_connect()) as con:
            row = con.execute(
                "SELECT d.id, d.run_id, d.hint, d.template_json, d.status, ru.request, ru.device_id,"
                " ru.constraint_json, ru.started_at, ru.source FROM design d JOIN run ru ON ru.id = d.run_id"
                " WHERE d.id = ?",
                (design_id,),
            ).fetchone()
            if row is None:
                return None
            # a passing report first, then the best score, then the latest
            best = con.execute(
                "SELECT r.report_json, s.params_json FROM report r JOIN sample s ON s.id = r.sample_id"
                " WHERE s.design_id = ? ORDER BY r.passed DESC, r.score DESC, s.rowid DESC LIMIT 1",
                (design_id,),
            ).fetchone()
    except sqlite3.Error as e:
        log.warning("design files for %s failed: %s", design_id, e)
        return None
    return {
        "design_id": row["id"],
        "run_id": row["run_id"],
        "hint": row["hint"],
        "status": row["status"],
        "template": _json(row["template_json"]),
        "request": row["request"],
        "device_id": row["device_id"],
        "sheet": _json(row["constraint_json"]),
        "started_at": row["started_at"],
        "source": row["source"],
        "report": _json(best["report_json"]) if best else None,
        "params": _json(best["params_json"]) if best else None,
    }
