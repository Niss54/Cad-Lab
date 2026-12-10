"""Free-form designer for experiment E1 only: Qwen writes CadQuery Python as text; nothing here runs it."""

import ast
import re

from llm.client import chat_text
from twins.models import ConstraintSheet, DeviceTwin

# shared word for word with E1's grammar prompt, so the two modes differ only in what they write
CONVENTIONS = """Units are mm and degrees.
The device twin's frame: origin at the center of the device's bottom face, +Z up; X = width, Y = thickness (front
to back), Z = height as the device stands. The twin's body boxes and ports are given in that frame.
The device is placed in the part's world by a device_pose {at: [x, y, z], rotate_deg: [rx, ry, rz]}: rotate it
around world X first, then Y, then Z (right-hand rule, through the origin), then move it to `at`.
The part is printed standing on the bed at z = 0, building upward, and must fit the sheet's bed_mm.
The part must not overlap the device; leave the sheet's clearance_mm around it and keep its open_ports clear.
The sheet's orientation.tilt_deg, when set, is the angle between the device's Z axis and the desk: 90 = Z points
straight up (as in the twin), 0 = Z lies flat; it must come out within 3 degrees."""

# a CadQuery version of grammar/examples/zenscreen_cradle_handwritten.json, the grammar prompt's example
EXAMPLE = '''import cadquery as cq

# device size from the twin, clearance from the sheet
dev_x, dev_y, dev_z = 360, 10, 225
clear = 0.3
length, base_d, base_h, wall, slot_depth, tilt, edge_r = 120, 90, 5, 3, 15, 15, 2

base = cq.Workplane("XY").box(length, base_d, base_h).translate((0, 0, base_h / 2)).edges("|Z").fillet(edge_r)
walls = cq.Workplane("XY").box(length, dev_y + 2 * clear + 2 * wall, slot_depth + wall).translate(
    (0, 0, (slot_depth - wall) / 2)
)
slot = cq.Workplane("XY").box(dev_x + 2 * clear, dev_y + 2 * clear, slot_depth + 1).translate(
    (0, 0, (slot_depth + 1) / 2)
)
channel = walls.cut(slot).rotate((0, 0, 0), (1, 0, 0), -tilt).translate((0, 0, base_h + wall))
result = base.union(channel)
device_pose = {"at": [0, 0, base_h + wall], "rotate_deg": [-tilt, 0, 0]}
'''

SYSTEM = f"""You design 3D-printable parts that hold a real device. You answer with ONE Python script that builds
the part with CadQuery.

{CONVENTIONS}

The script:
- uses only `import cadquery as cq` and `import math`;
- puts the finished part in a variable named `result`: a cq.Workplane or cq.Shape holding exactly one solid;
- sets `device_pose = {{"at": [x, y, z], "rotate_deg": [rx, ry, rz]}}` with plain numbers: where the device sits;
- reads no files, uses no network and prints nothing.
Reply with the script in one ```python block and nothing else.

Example, for a different device and request:
```python
{EXAMPLE}```"""

_BLOCK = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.DOTALL)


def task_brief(request: str, twin: DeviceTwin, sheet: ConstraintSheet) -> str:
    """The user message; both E1 modes send exactly this."""
    return (
        f"Request: {request}\n\n"
        f"Constraint sheet:\n{sheet.model_dump_json()}\n\n"
        f"Device twin:\n{twin.model_dump_json()}"
    )


def extract_code(text: str) -> str | None:
    """The longest fenced code block, or the whole reply if it is bare code that sets `result`."""
    blocks = [b.strip() for b in _BLOCK.findall(text) if b.strip()]
    if blocks:
        return max(blocks, key=len)
    bare = text.strip()
    return bare if re.search(r"^result\s*=", bare, re.MULTILINE) else None


def _problem(code: str | None) -> str | None:
    # static checks only: parsing never runs the code
    if code is None:
        return "no ```python code block"
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError on line {e.lineno}: {e.msg}"
    names = {t.id for node in ast.walk(tree) if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}
    return None if "result" in names else "the script never assigns `result`"


async def write_code(
    request: str,
    twin: DeviceTwin,
    sheet: ConstraintSheet,
    temperature: float = 0.7,
    max_tokens: int = 3000,
    seed: int | None = None,
) -> tuple[str | None, dict, str | None]:
    """Ask for a script; one retry if it has no code block or doesn't parse. Returns (code, info, error)."""
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task_brief(request, twin, sheet)}]
    total = {"tokens_in": 0, "tokens_out": 0, "seconds": 0.0, "retries": 0}
    for attempt in range(2):
        text, info = await chat_text(messages, temperature, max_tokens, seed)
        for key in ("tokens_in", "tokens_out", "seconds"):
            total[key] += info[key]
        code = extract_code(text)
        problem = _problem(code)
        if problem and info["finish_reason"] == "length":
            problem = f"it was cut off at max_tokens={max_tokens}, keep it shorter; {problem}"
        if problem is None:
            total["retries"] = attempt
            return code, total, None
        messages = [
            *messages,
            {"role": "assistant", "content": text},
            {"role": "user", "content": f"That reply was not usable: {problem}. Send the whole script again, fixed."},
        ]
    total["retries"] = 1
    return None, total, problem
