"""Write a measured device twin to twins/library/<id>.json (frozen DeviceTwin format) and check it loads."""
# usage, with caliper measurements in mm (W = width along X, H = height along Z, D = thickness along Y):
#   python scripts/set_twin.py --id zenscreen --size 359.5 226.8 9.0 --mass 830 \
#       --port usb_c -X 0 42 8 12 25 --name "ASUS ZenScreen MB16AHV"
# --port ID FACE U V W H DEPTH can repeat. U, V: the port center along the face's other two axes, in XYZ order
# (+-X face: y, z; +-Y face: x, z; +-Z face: x, y), in the twin frame: origin at the bottom-face center, +Z up.
# W, H: the keep-out size along U and V; DEPTH: how far it sticks out from the face.

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FACES = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")


def twin_json(twin_id: str, name: str, width: float, height: float, depth: float, mass: float | None, ports: list) -> dict:
    """The twin as a box in the twin frame: centered in X and Y, bottom face on z = 0."""
    if min(width, height, depth) <= 0:
        raise ValueError(f"--size must be positive, got {width} {height} {depth}")
    lo = {"X": -width / 2, "Y": -depth / 2, "Z": 0.0}
    hi = {"X": width / 2, "Y": depth / 2, "Z": height}
    out_ports = []
    for pid, face, u, v, pw, ph, keep in ports:
        if face not in FACES:
            raise ValueError(f"port {pid}: face must be one of {', '.join(FACES)}, got {face!r}")
        u, v, pw, ph, keep = map(float, (u, v, pw, ph, keep))
        if min(pw, ph, keep) <= 0:
            raise ValueError(f"port {pid}: W, H and DEPTH must be positive")
        # a center off its face is almost always a measuring or sign mistake
        for axis, value in zip([a for a in "XYZ" if a != face[1]], (u, v)):
            if not lo[axis] - 1e-6 <= value <= hi[axis] + 1e-6:
                raise ValueError(
                    f"port {pid}: {axis.lower()} = {value:g} is off the {face} face ({lo[axis]:g} to {hi[axis]:g})"
                )
        out_ports.append(
            {"id": pid, "face": face, "center_uv": [u, v], "size_wh": [pw, ph], "keepout_depth_mm": keep}
        )
    return {
        "id": twin_id,
        "name": name,
        "mass_g": mass,
        "body": [{"shape": "box", "size": [width, depth, height], "at": [0.0, 0.0, height / 2]}],
        "ports": out_ports,
        "support_face": "-Z",
    }


def _take_ports(argv: list[str]) -> tuple[list[list[str]], list[str]]:
    # argparse would read a face like -X as an option, so the --port groups are taken out first
    ports, rest, i = [], [], 0
    while i < len(argv):
        if argv[i] == "--port":
            group = argv[i + 1 : i + 8]
            if len(group) < 7:
                raise SystemExit("--port needs 7 values: ID FACE U V W H DEPTH")
            ports.append(group)
            i += 8
        else:
            rest.append(argv[i])
            i += 1
    return ports, rest


def main(argv: list[str] | None = None) -> int:
    from pydantic import ValidationError

    from twins import models

    ports, argv = _take_ports(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(
        description="Write a measured device twin and check it loads.",
        epilog="--port ID FACE U V W H DEPTH  (repeatable) a port and its keep-out box, see the top of this file",
    )
    ap.add_argument("--id", required=True, help="twin id, also the file name (e.g. zenscreen)")
    ap.add_argument("--size", nargs=3, type=float, required=True, metavar=("W", "H", "D"),
                    help="width (X), height (Z), thickness (Y) in mm")
    ap.add_argument("--mass", type=float, default=None, metavar="G", help="mass in grams")
    ap.add_argument("--name", required=True)
    ap.add_argument("--library", default=str(models.LIBRARY), help="folder to write into (tests use a temp one)")
    args = ap.parse_args(argv)

    width, height, depth = args.size
    try:
        data = twin_json(args.id, args.name, width, height, depth, args.mass, ports)
        models.DeviceTwin.model_validate(data)
    except (ValueError, ValidationError) as e:
        print(f"not written: {e}")
        return 1

    library = Path(args.library)
    path = library / f"{args.id}.json"
    old = None
    if path.exists():
        try:
            old = models.load_twin(args.id) if library == models.LIBRARY else None
        except (OSError, ValueError):
            old = None
    library.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # read it back the way the checker does (load_twin reads twins.models.LIBRARY)
    saved, models.LIBRARY = models.LIBRARY, library
    try:
        twin = models.load_twin(args.id)
    finally:
        models.LIBRARY = saved
    x, y, z = twin.bbox_mm()
    print(f"wrote {path}")
    print(f"{twin.name}: bbox {x:g} x {y:g} x {z:g} mm (X width, Y thickness, Z height), mass {twin.mass_g} g")
    for p in twin.ports:
        print(f"  port {p.id} on {p.face} at {p.center_uv}, keep-out {p.size_wh} mm, {p.keepout_depth_mm:g} mm deep")
    if old is not None:
        ox, oy, oz = old.bbox_mm()
        print(f"was: {old.name}, bbox {ox:g} x {oy:g} x {oz:g} mm")
    return 0


if __name__ == "__main__":
    sys.exit(main())
