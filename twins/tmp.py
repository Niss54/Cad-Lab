"""Twins that are not in the library: a device built from the numbers a person typed, kept for its run only."""

import os
import secrets
from pathlib import Path

from pydantic import TypeAdapter

from twins.models import LIBRARY, NO_DEVICE, DeviceTwin, TwinId, load_twin

ROOT = Path(__file__).resolve().parents[1]
# what every such twin's name ends with, so nothing made from it can be called measured
FROM_NUMBERS = "(from your numbers, not measured)"


def tmp_dir() -> Path:
    folder = Path(os.getenv("ARTIFACT_DIR", "artifacts"))
    folder = folder if folder.is_absolute() else ROOT / folder
    return folder / "twins_tmp"


def make_temp_twin(name: str, width: float, height: float, thickness: float) -> DeviceTwin:
    """A box in the twin frame (X width, Y thickness, Z height, bottom face on z = 0), no ports, mass unknown."""
    label = " ".join(name.split())[:40] or "device"
    return DeviceTwin(
        id=f"tmp_{secrets.token_hex(4)}",
        name=f"{label} {FROM_NUMBERS}",
        mass_g=None,
        body=[{"shape": "box", "size": [width, thickness, height], "at": [0, 0, height / 2]}],
        ports=[],
        support_face="-Z",
    )


def save_temp_twin(twin: DeviceTwin) -> Path:
    path = tmp_dir() / f"{twin.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(twin.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def library_twins() -> list[DeviceTwin]:
    twins = []
    for path in sorted(LIBRARY.glob("*.json")):
        try:
            twins.append(load_twin(path.stem))
        except (OSError, ValueError):
            # a broken library file is skipped here; GET /twins logs it
            continue
    return twins


def find_twin(device_id: str | None) -> DeviceTwin | None:
    """The twin for a sheet's device_id: from the library, else a saved temporary one; None when there is no device."""
    if not device_id or device_id == NO_DEVICE:
        return None
    try:
        # check the id first so it can't point outside the two twin folders
        TypeAdapter(TwinId).validate_python(device_id)
        if device_id.startswith("tmp_"):
            return DeviceTwin.model_validate_json((tmp_dir() / f"{device_id}.json").read_text(encoding="utf-8"))
        return load_twin(device_id)
    except (OSError, ValueError):
        return None
