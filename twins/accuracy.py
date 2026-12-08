"""How far a device twin's numbers can be trusted, read from its name: placeholder, estimated or measured."""
# standard library only, so the shell scripts can ask with any python3:
#   python3 -m twins.accuracy twins/library/zenscreen.json     prints "<accuracy><TAB><name>"

import json
import sys
from typing import Literal

Accuracy = Literal["placeholder", "estimated", "measured"]
# the first line of a print bundle made for an estimated twin, and what the UI's tooltip says in short
CHECK_BEFORE_PRINTING = ("CHECK BEFORE PRINTING: the USB-C position on this device twin was estimated, not measured. "
                         "Confirm the port is clear on the real screen first.")
ESTIMATED_NOTE = "USB-C position estimated, not measured"
PLACEHOLDER_NOTE = "placeholder numbers, not measured"


def twin_accuracy(twin) -> Accuracy:
    """"placeholder": made-up numbers; "estimated": a real body size with a guessed port position; else "measured".
    twin is a DeviceTwin, a twin dict or just the twin's name."""
    name = twin if isinstance(twin, str) else twin["name"] if isinstance(twin, dict) else twin.name
    if "PLACEHOLDER" in name.upper():
        return "placeholder"
    # a twin whose own name says it wasn't measured (a guessed port, or sizes typed in by the user) is an estimate
    if "ESTIMATED" in name.upper() or "NOT MEASURED" in name.upper():
        return "estimated"
    return "measured"


def accuracy_note(accuracy: str | None) -> str:
    """What to say next to a twin that isn't measured; "" for a measured one."""
    return {"placeholder": PLACEHOLDER_NOTE, "estimated": ESTIMATED_NOTE}.get(accuracy or "", "")


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        twin_name = json.load(f)["name"]
    print(f"{twin_accuracy(twin_name)}\t{twin_name}")
