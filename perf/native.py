"""Native Rust & C++ acceleration bridge for Cad-Lab's Adaptive CAD Performance Platform.

Auto-discovers compiled release binaries:
- Rust: `native/cad_fast_rs/target/release/cad_fast_rs[.exe]` (fast STL parsing, duplicate detection, SHA-256)
- C++:  `native/cad_sidecar_cpp/cad_sidecar[.exe]` (edge-hash watertightness, boundary & non-manifold check, signed volume)

Falls back cleanly and transparently when a binary is not built.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_EXE = ".exe" if os.name == "nt" else ""


def rust_binary() -> Path | None:
    p = ROOT / "native" / "cad_fast_rs" / "target" / "release" / f"cad_fast_rs{_EXE}"
    return p if p.is_file() else None


def cpp_binary() -> Path | None:
    p = ROOT / "native" / "cad_sidecar_cpp" / f"cad_sidecar{_EXE}"
    return p if p.is_file() else None


def native_capabilities() -> dict[str, Any]:
    r = rust_binary()
    c = cpp_binary()
    return {
        "rust_fast_parser": str(r) if r else None,
        "cpp_topology_sidecar": str(c) if c else None,
    }


def analyze_stl_rust(path: str | Path) -> dict[str, Any] | None:
    exe = rust_binary()
    if exe is None:
        return None
    res = subprocess.run([str(exe), "stl", str(Path(path).resolve())], capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"cad_fast_rs failed ({res.returncode}): {res.stderr.strip()}")
    return json.loads(res.stdout)


def check_stl_topology_cpp(path: str | Path) -> dict[str, Any] | None:
    exe = cpp_binary()
    if exe is None:
        return None
    res = subprocess.run([str(exe), str(Path(path).resolve())], capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"cad_sidecar failed ({res.returncode}): {res.stderr.strip()}")
    return json.loads(res.stdout)
