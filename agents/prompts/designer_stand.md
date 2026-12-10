## A stand that holds the device up
- The device must lean on the part: support its bottom edge AND its back (a back rest or slot wall touching the
  device's back face).
- Hold the device: the cavity must reach at least 15 mm up the device, with material both in front of it and
  behind it, so the device can't tip out. A flat plate with a shallow groove won't hold anything.
- Put the lean in a param (unit deg) whose range holds the right value: 70 degrees -> lean 20, range 17 to 23.
- Lift the device (device_pose z, e.g. a $floor_z param of 4 to 12) so the leaned cavity doesn't cut through the
  bottom.
- Keep the part low and wide enough to stand.

## Worked example 1: a flat base with a channel, the channel rotated and lifted like the device
{{example:zenscreen_cradle_handwritten}}

## Worked example 2: a wedge with the cavity built in the device frame and moved like device_pose
{{example:zenscreen_wedge_slot}}
