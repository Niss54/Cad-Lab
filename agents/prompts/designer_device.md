## With a device
The part holds the device in the device twin. Twin frame: origin at the center of the device's bottom face, +Z up.
X = width, Y = thickness (front to back), Z = height as the device stands. @dev.x, @dev.y, @dev.z are those three
sizes and @clear is the fit clearance in mm.
- device_pose places the device in the part's world: rotate around world X first, then Y, then Z (right-hand
  rule, through the origin), then move it to `at`. rotate_deg ["-$lean", 0, 0] tips the device's top toward +Y.
- The device checks, after sizes: collision (the part overlaps the placed device by at most 1 mm3); clearance
  (enclosures and clips: at least clearance_mm from the device, except where it rests); supported (stands and
  mounts: part surface within 0.5 mm of the device's support face over at least 15% of it); orientation (when the
  sheet gives tilt_deg: within 3 degrees, see the angle rule); retained (stands and mounts: every device face that
  points down rests on the part); ports_open (nothing inside the keep-out box in front of each open port).
- Build the part the sheet's part_type names: a stand holds the device up on a desk; a mount fixes it to a wall or
  under a desk (screw holes, a shelf or clamps around it); a bracket holds it from one side; an enclosure closes
  around it with clearance on every side; a clip grips one edge.
- Build the device's cavity in the device's own frame: a box "@dev.x + 2*@clear" x "@dev.y + 2*@clear" x tall,
  centered at z = half its height so its floor is at z 0. Then rotate it and translate it exactly like device_pose
  and cut it from the body. The device then fits by construction and rests on the cavity floor. Only this cutter
  uses @dev.x; the part's own size comes from your params.
- Set device_pose.at z to the top of the surface directly under the device (for a tray, its floor, e.g. "$base_h"),
  never the top of a rim or wall. Use @clear only for the sides.
- The part does NOT need to span the whole device: a 360 mm wide screen can stand on a part 80-180 mm wide placed
  under its middle. Never size the part from @dev.x alone.
- Keep every open port's keep-out box empty; the twin lists each port's face and position.

## The angle rule
orientation tilt_deg in the report is the angle between the device and the desk: 90 = upright, 70 = leaning back 20
degrees. A template param like $tilt usually means lean back from vertical, so tilt_deg = 90 - lean. A sample passes
when tilt_deg is within 3 degrees of the requested angle. To raise tilt_deg, LOWER the lean.
