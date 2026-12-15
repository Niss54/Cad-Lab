import importlib.util
import json
from pathlib import Path

import pytest

from twins import models

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def set_twin():
    spec = importlib.util.spec_from_file_location("set_twin", ROOT / "scripts" / "set_twin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARGS = ["--id", "zenscreen", "--size", "359.5", "226.8", "9", "--mass", "830", "--name", "ASUS ZenScreen MB16AHV"]
# on the left (-X) end: 42 mm up, centered in the thickness
USB_C = ["--port", "usb_c", "-X", "0", "42", "8", "12", "25"]


def test_writes_the_frozen_format_and_loads(set_twin, tmp_path, capsys):
    real_library = models.LIBRARY
    assert set_twin.main([*ARGS, *USB_C, "--library", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "zenscreen.json").read_text(encoding="utf-8"))
    # a box in the twin frame: X width, Y thickness, Z height, bottom face on z = 0
    assert data["body"] == [{"shape": "box", "size": [359.5, 9.0, 226.8], "at": [0.0, 0.0, 113.4]}]
    assert data["ports"] == [
        {"id": "usb_c", "face": "-X", "center_uv": [0.0, 42.0], "size_wh": [8.0, 12.0], "keepout_depth_mm": 25.0}
    ]
    assert (data["mass_g"], data["support_face"], data["name"]) == (830.0, "-Z", "ASUS ZenScreen MB16AHV")
    assert "bbox 359.5 x 9 x 226.8 mm" in capsys.readouterr().out
    # the real library wasn't touched, and load_twin points back at it
    assert models.LIBRARY == real_library


def test_rejects_a_port_off_its_face(set_twin, tmp_path, capsys):
    # z = 300 is above a 226.8 mm tall screen
    bad = ["--port", "usb_c", "-X", "0", "300", "8", "12", "25"]
    assert set_twin.main([*ARGS, *bad, "--library", str(tmp_path)]) == 1
    assert "off the -X face" in capsys.readouterr().out
    assert not (tmp_path / "zenscreen.json").exists()


def test_rejects_a_bad_face(set_twin, tmp_path, capsys):
    bad = ["--port", "usb_c", "left", "0", "42", "8", "12", "25"]
    assert set_twin.main([*ARGS, *bad, "--library", str(tmp_path)]) == 1
    assert "face must be one of" in capsys.readouterr().out
