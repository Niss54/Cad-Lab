import json
import subprocess
import sys
from pathlib import Path

from twins.accuracy import CHECK_BEFORE_PRINTING, accuracy_note, twin_accuracy

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = "ASUS ZenScreen 15.6in PLACEHOLDER (round numbers, not measured)"
ESTIMATED = "ASUS ZenScreen MB169CK (spec size; USB-C position estimated, not measured)"
MEASURED = "ASUS ZenScreen MB169CK"


def test_accuracy_is_read_from_the_name():
    assert twin_accuracy(PLACEHOLDER) == "placeholder"
    assert twin_accuracy(ESTIMATED) == "estimated"
    assert twin_accuracy(MEASURED) == "measured"
    # a placeholder stays one whatever else its name says
    assert twin_accuracy("Screen placeholder, port estimated") == "placeholder"


def test_accuracy_takes_a_name_a_dict_or_a_twin():
    from twins.models import DeviceTwin

    box = [{"shape": "box", "size": [10, 10, 10], "at": [0, 0, 5]}]
    assert twin_accuracy({"name": ESTIMATED}) == "estimated"
    assert twin_accuracy(DeviceTwin(id="t", name=ESTIMATED, mass_g=None, body=box)) == "estimated"
    assert twin_accuracy(DeviceTwin(id="t", name=MEASURED, mass_g=None, body=box)) == "measured"


def test_the_notes_say_what_is_not_measured():
    assert accuracy_note("estimated") == "USB-C position estimated, not measured"
    assert accuracy_note("placeholder") and accuracy_note("measured") == "" and accuracy_note(None) == ""
    assert CHECK_BEFORE_PRINTING.startswith("CHECK BEFORE PRINTING: the USB-C position on this device twin was estimated")


def test_the_shell_scripts_can_ask_with_plain_python(tmp_path):
    # preflight.sh reads "<accuracy><TAB><name>" from this
    path = tmp_path / "twin.json"
    path.write_text(json.dumps({"name": ESTIMATED}), encoding="utf-8")
    out = subprocess.run([sys.executable, "-m", "twins.accuracy", str(path)], cwd=ROOT, capture_output=True, text=True)
    assert out.stdout == f"estimated\t{ESTIMATED}\n"


def test_preflight_warns_for_an_estimated_twin_and_fails_for_a_placeholder():
    text = (ROOT / "scripts" / "preflight.sh").read_text(encoding="utf-8")
    assert 'warn "twin: spec size, USB-C estimated' in text and "python3 -m twins.accuracy" in text
    # only a failed check counts against GO: warn() prints and counts nothing
    lines = {line.split("(")[0]: line for line in text.splitlines() if line.startswith(("warn()", "bad()"))}
    assert "fails" not in lines["warn"] and "fails=$((fails + 1))" in lines["bad"]
    assert 'bad "the ZenScreen twin is still a placeholder' in text


def test_finalize_demo_knows_both_flags():
    usage = subprocess.run(["bash", str(ROOT / "scripts" / "finalize_demo.sh")], capture_output=True, text=True)
    assert usage.returncode == 2 and "[--allow-estimated] [--allow-placeholder]" in usage.stdout
    bad = subprocess.run(["bash", str(ROOT / "scripts" / "finalize_demo.sh"), "run_x", "--nope"], capture_output=True, text=True)
    assert bad.returncode == 2 and "unknown option" in bad.stdout
