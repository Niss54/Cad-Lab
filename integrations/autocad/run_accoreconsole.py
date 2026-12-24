"""Safe headless AutoCAD Core Console (`accoreconsole.exe`) Sidecar runner.

Copies the input DWG to a separate output path BEFORE launching accoreconsole.exe
so the original authoritative CAD drawing is NEVER mutated in place.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent


def find_accoreconsole() -> Path | None:
    env_path = os.getenv("ACCORECONSOLE_PATH")
    if env_path:
        p = Path(env_path)
        if p.is_file():
            return p
    base = Path(r"C:\Program Files\Autodesk")
    if base.is_dir():
        matches = sorted(base.rglob("accoreconsole.exe"), reverse=True)
        if matches:
            return matches[0]
    return None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_dwg_sanitize(
    source_dwg: str | Path,
    output_dwg: str | Path,
    timeout_s: int = 300,
) -> dict[str, Any]:
    """Sanitize a copy of `source_dwg` into `output_dwg` via accoreconsole.exe."""
    src = Path(source_dwg).resolve()
    dst = Path(output_dwg).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Source DWG not found: {src}")
    if src == dst:
        raise ValueError("Refusing to overwrite original DWG in place; choose a separate output_dwg path.")

    exe = find_accoreconsole()
    if exe is None:
        return {
            "status": "unavailable",
            "reason": "AutoCAD Core Console (accoreconsole.exe) is not installed on this machine.",
            "hint": "Install AutoCAD or set ACCORECONSOLE_PATH to run headless DWG AUDIT/PURGE/SCALELISTEDIT.",
            "source_sha256": _sha256(src),
            "source_modified": False,
        }

    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    before_sha = _sha256(src)
    scr = HERE / "sanitize_dwg.scr"

    res = subprocess.run(
        [str(exe), "/i", str(dst), "/s", str(scr), "/l", "en-US"],
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    after_sha = _sha256(src)
    return {
        "status": "ok" if res.returncode == 0 else "error",
        "returncode": res.returncode,
        "source_sha256": before_sha,
        "source_modified": before_sha != after_sha,
        "output_dwg": str(dst),
        "output_size_bytes": dst.stat().st_size if dst.is_file() else 0,
        "stdout_tail": res.stdout[-2000:],
        "stderr_tail": res.stderr[-1000:],
    }
