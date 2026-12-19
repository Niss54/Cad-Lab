# Request fidelity, live test: what each run built (read from the screenshots)

The 8 requests were made up for this test (not taken from any earlier list). Each ran once through a live API's
POST /runs with 4 designers and a 180 s budget, under the Qwen lock, on the GX10 (2026-10-11, 1:30 to 2:20 PM).
RESULTS.md is generated from rows.jsonl; this file adds what the pictures show. Screenshots are in screenshots/
(the selected design is named in each one's Scene list), the checker's renders in png/.

| # | request | read as (spec) | outcome | what was built | matches the request? |
|---|---|---|---|---|---|
| 1 | desk stand that leans this monitor back 20 degrees, USB-C free (ZenScreen picked) | desk stand for monitor; ZenScreen; tilt 70; usb_c open; no sizes | passed 1/4, first at 110 s | slotted wedge, 204.5 x 78.7 x 112.7 mm, tilt 71.4, 933 g | yes: a leaning-screen stand, as before (heavy) |
| 2 | toy robot figure from basic shapes | toy robot figure; no device; no sizes | run 1 failed; run 2 passed 2/4 | stacked cubes, 33.7 x 27.3 x 68.9 mm, 35 g (box body and head, a cylinder arm, block legs); the lightest winner is a 5 mm flat silhouette | partly: a blocky robot, not every named part is clear |
| 3 | round plant pot 90 mm across, 75 mm tall, drainage hole | round plant pot; sizes 90 and 75 (overall) | passed 3/4 | tapered pot, 90 x 90 x 75 mm, 76 g, sizes 90.0 and 75.0 | yes |
| 4 | hook over a 40 mm thick door for a backpack | door hook for backpack; door thickness 40 (opening) | passed 1/4, first at 174 s | flat bar hook, 84.5 x 26.8 x 51.2 mm, 22.5 g; gap 38.3 mm | weak: a Z-shaped bracket with a 38.3 mm gap (inside the 2 mm rule, but narrower than the door) and no lip for the bag |
| 5 | bookend that keeps books upright | bookend for shelf; no sizes | passed 2/4 | L-shaped block 33 x 10 x 83 mm (lightest, thin) and a triangular bookend 122 x 23 x 139 mm | yes |
| 6 | wall toothbrush holder, three 15 mm holes in a row, two screw holes | wall toothbrush holder; hole 15 (hole) | run 1 failed; run 2 passed 3/4, first at 62 s | triangular prism holder (d03): a wall plate with the 15 mm holes in a row (one clipped at the edge) and two screw holes; the lightest winner is a round tower with holes through its side | yes for d03, not for the lightest |
| 7 | soap dish with raised ridges and slots so water drains | soap dish with drainage; no sizes | passed 2/4 | perforated bowl, 110 x 110 x 16.6 mm, 42 g, drain holes | mostly: drains through holes, no ridges |
| 8 | rectangular pencil tray 180 mm long, 3 mm walls, two dividers | rectangular pencil tray; length 180 (overall), wall 3 (wall) | run 1 failed; run 2 asked a question; run 3 passed 3/4 | shelled tray (d03), 180 x 50 x 30 mm, walls all round, two dividers, sizes 180.0 and 3.0; the lightest winner (176.1 x 62.5 x 25.7 mm) is mostly a base plate | yes for d03, not for the lightest |

## The failures and their general fixes (no test request is special-cased)

- run_147038ab (robot): 2 of 4 designers wrote a whole vector inside one expression
  (`"at": ["$body_w / 2 + 2.5, 0, $body_h / 2", 0.0, "$body_h / 2"]`) and never compiled. grammar/fixup.py now splits
  such a value into its places (b1a3f26).
- run_054fd2c6 (toothbrush holder): all 4 designers cut each hole from the plain block (three `hole` ops, each with
  `"target": "block"`), so only the last cut reached the part; the new sizes check found no 15 mm hole and failed them.
  grammar/fixup.py now chains a change nothing uses into the next change of the same shape, and the designer prompt
  says to chain changes (c4a605e).
- run_706436f3 (pencil tray): boxes with `centered: false` placed as if centered (a 270 mm long part, a cavity open
  at the bottom) and pieces that never joined. Not fixed in code: the prompt already states the rule. Its second run
  asked "What are the tray's width and the tray's depth?", the part's own sizes, which the spec must never ask; that
  is now filtered in code (89bf68d), and the third run passed.

## Seen, not fixed

- The lightest winner is not always the most faithful one (rows 2, 6, 8): the sweep only minimizes material once
  the checks pass. The UI lists every winner; the screenshots show the most faithful.
- An opening inside the 2 mm rule may be narrower than the thing it fits (row 4, 38.3 mm for a 40 mm door).
- Ideas can run into the 200-character limit and end mid-word.
