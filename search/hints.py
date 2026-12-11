"""The fixed stand strategies of the experiments (eval/run_eval.py passes them): every live run asks Qwen for ideas
for its own request instead (agents/ideas.py)."""

HINTS = (
    "cradle: a flat base with a channel that holds the device's bottom edge",
    "L-bracket: a base plate and a back plate the device leans against",
    "clip-on lip: a base with a front lip and a back stop that grip the bottom edge",
    "slot base: a solid block with one slot cut in the device frame, nothing else",
    "two rails: two separate rails under the device joined by a thin base",
    "minimal frame: the least material that still holds it, thin walls and open sides",
    "solid wedge: a wedge-shaped profile with the device slot cut into its slope",
    "rear brace: a slot in a base plus a sloped brace behind the device",
    "kickstand: a narrow front slot and a long leg reaching back under the device's lean",
    "tilted slot: a thin plate with a leaned slot, wide feet for stability",
    "u-channel: a U-shaped channel the bottom edge sits in, on a base",
    "ribbed base: a thin base plate stiffened by ribs under the slot",
    "hollow wedge: a wedge profile shelled or cut out underneath to save material",
    "cable-hole base: a slotted base with a hole or notch for the cable behind the device",
    "split cradle: two short cradles at the device's ends instead of one long one",
    "low cradle: the lowest base that still holds the device, wide and flat",
)


def hint_for(designer_id: int) -> str:
    return HINTS[designer_id % len(HINTS)]
