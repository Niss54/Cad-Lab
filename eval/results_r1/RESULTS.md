# R1: review mode on real failed AI designs

Deterministic: no LLM. Each design that failed at iteration 0 in a real run gets review_design with rounds=3: the seat (the device moved along Z onto the part), in R1v2 also the bridge (a box joining the two closest pieces of a design that doesn't build), in R1v3 also the pose (the device turned to the asked tilt), and up to 2 set_range moves from the sweep's own samples, each proven by a sweep (k=64) and chained; Qwen is not asked.

R1 + Qwen then reviews what the exact fixes left failing again, with Qwen asked for fixes next to the same exact fixes.

Inputs: 59 failed iteration-0 templates found, 0 duplicates, 59 distinct designs. Runs from eval/run_eval.py (L1, E3, E2) never saved their templates, so they are not here.

## All sets side by side

Fixed to a full pass: R1 (seat + sweep) 6/59 = 10% (95% CI 3%-19%); R1v2 (seat + bridge + sweep) 7/59 = 12% (95% CI 5%-20%); R1v3 (pose + seat + bridge + sweep) 8/59 = 14% (95% CI 5%-22%); R1 + Qwen (pose + seat + bridge + sweep + Qwen) 5/51 = 10% (95% CI 2%-20%).

| first failing check | designs | R1 fixed | R1v2 fixed | R1v3 fixed | R1 + Qwen fixed |
|---|---|---|---|---|---|
| collision | 12 | 2/12 = 17% (95% CI 0%-42%) | 2/12 = 17% (95% CI 0%-42%) | 2/12 = 17% (95% CI 0%-42%) | 0/11 = 0% (95% CI 0%-0%) |
| supported | 6 | 2/6 = 33% (95% CI 0%-67%) | 2/6 = 33% (95% CI 0%-67%) | 3/6 = 50% (95% CI 17%-83%) | 0/2 = 0% (95% CI 0%-0%) |
| retained | 16 | 2/16 = 12% (95% CI 0%-31%) | 2/16 = 12% (95% CI 0%-31%) | 2/16 = 12% (95% CI 0%-31%) | 2/14 = 14% (95% CI 0%-36%) |
| orientation | 2 | 0/2 = 0% (95% CI 0%-0%) | 0/2 = 0% (95% CI 0%-0%) | 0/2 = 0% (95% CI 0%-0%) | 2/2 = 100% (95% CI 100%-100%) |
| valid_solid | 17 | 0/17 = 0% (95% CI 0%-0%) | 1/17 = 6% (95% CI 0%-18%) | 1/17 = 6% (95% CI 0%-18%) | 1/16 = 6% (95% CI 0%-19%) |
| other | 6 | 0/6 = 0% (95% CI 0%-0%) | 0/6 = 0% (95% CI 0%-0%) | 0/6 = 0% (95% CI 0%-0%) | 0/6 = 0% (95% CI 0%-0%) |

Fixes kept, per round, by who made them:

| set | designs | bridge | pose | qwen | seat | sweep | Qwen calls |
|---|---|---|---|---|---|---|---|
| R1 | 59 | 0 | 0 | 0 | 15 | 36 | 0 |
| R1v2 | 59 | 9 | 0 | 0 | 16 | 37 | 0 |
| R1v3 | 59 | 9 | 1 | 0 | 16 | 37 | 0 |
| R1 + Qwen | 51 | 7 | 0 | 36 | 11 | 25 | 141 |

| set | commit (rows) |
|---|---|
| R1 | 540889c (59) |
| R1v2 | c227947-dirty (59) |
| R1v3 | 97996fa (59) |
| R1 + Qwen | 97996fa-dirty (36), b39b467-dirty (14), b39b467 (1) |

R1v2 (c227947-dirty) and R1 + Qwen (97996fa-dirty) and R1 + Qwen (b39b467-dirty): those rows ran with local edits on top of that commit, which were committed afterwards, so the hash is the base they ran on, not the exact code.

## R1: seat + sweep

59 reviews, commit 540889c (59), pool of 4 workers, from 2026-10-11T01:32:30 to 2026-10-11T01:36:20 (start times). 59 of 59 ran while an eval queue was running on the same machine, so their seconds are upper bounds.

**Fixed to a full pass: 6/59 = 10% (95% CI 3%-19%)** of the designs that still fail with today's checks.

| first failing check | designs | fixed to pass | improved | no gain |
|---|---|---|---|---|
| collision | 12 | 2/12 = 17% (95% CI 0%-42%) | 10 | 0 |
| supported | 6 | 2/6 = 33% (95% CI 0%-67%) | 2 | 2 |
| retained | 16 | 2/16 = 12% (95% CI 0%-31%) | 3 | 11 |
| orientation | 2 | 0/2 = 0% (95% CI 0%-0%) | 2 | 0 |
| valid_solid | 17 | 0/17 = 0% (95% CI 0%-0%) | 0 | 17 |
| other | 6 | 0/6 = 0% (95% CI 0%-0%) | 3 | 3 |

51 of them are ZenScreen designs checked against the placeholder twin of that time (fixed to pass: 3/51 = 6% (95% CI 0%-14%)), not the twin the repo has now.

Median seconds per review: 3.3 (max 15.6).
Fixes kept, per round: sweep 36, seat 15.

Top reasons the rest stayed failing (check at the end, reason with numbers as N):
- retained (14): back (+Y) face: N mmN contactN top of contact N mm up; need N mmN and N mm
- supported (8): not supported: contact N mmN = N% of the -Z face (need N%)
- collision (5): collision N mmN on -Z side (limit N mmN)

Example chains:
- 3f68730890d6 (live zenscreen stand): retained 15 % short -> retained 0 % short -> passes (391.0 g); checks passed 6/10 -> 6/10 -> 10/10; round 1: improves (sweep), round 2: proven_fix (sweep)
- 2d5efab82428 (06_gx10_tray): supported 15 % short -> passes (49.0 g); checks passed 4/10 -> 10/10; round 1: proven_fix (seat)
- d5a3c2c61c60 (04_gx10_vertical): collision 16,202 mm3 -> passes (92.8 g); checks passed 2/10 -> 10/10; round 1: proven_fix (seat)

## R1v2: seat + bridge + sweep

59 reviews, commit c227947-dirty (59), pool of 4 workers, from 2026-10-11T02:24:59 to 2026-10-11T02:31:11 (start times). None ran while an eval queue was running on the same machine.

**Fixed to a full pass: 7/59 = 12% (95% CI 5%-20%)** of the designs that still fail with today's checks.

| first failing check | designs | fixed to pass | improved | no gain |
|---|---|---|---|---|
| collision | 12 | 2/12 = 17% (95% CI 0%-42%) | 10 | 0 |
| supported | 6 | 2/6 = 33% (95% CI 0%-67%) | 2 | 2 |
| retained | 16 | 2/16 = 12% (95% CI 0%-31%) | 3 | 11 |
| orientation | 2 | 0/2 = 0% (95% CI 0%-0%) | 2 | 0 |
| valid_solid | 17 | 1/17 = 6% (95% CI 0%-18%) | 6 | 10 |
| other | 6 | 0/6 = 0% (95% CI 0%-0%) | 3 | 3 |

51 of them are ZenScreen designs checked against the placeholder twin of that time (fixed to pass: 3/51 = 6% (95% CI 0%-14%)), not the twin the repo has now.

Median seconds per review: 3.4 (max 149.4).
Fixes kept, per round: sweep 37, seat 16, bridge 9.

Top reasons the rest stayed failing (check at the end, reason with numbers as N):
- retained (15): back (+Y) face: N mmN contactN top of contact N mm up; need N mmN and N mm
- supported (10): not supported: contact N mmN = N% of the -Z face (need N%)
- collision (5): collision N mmN on -Z side (limit N mmN)

Example chains:
- 3f68730890d6 (live zenscreen stand): retained 15 % short -> retained 0 % short -> passes (391.0 g); checks passed 6/10 -> 6/10 -> 10/10; round 1: improves (sweep), round 2: proven_fix (sweep)
- 9fac427ddb5e (03_gx10_corner): doesn't build (2 pieces) -> passes (24.0 g); checks passed 0/10 -> 10/10; round 1: proven_fix (bridge)
- 2d5efab82428 (06_gx10_tray): supported 15 % short -> passes (49.0 g); checks passed 4/10 -> 10/10; round 1: proven_fix (seat)

## R1v3: pose + seat + bridge + sweep

59 reviews, commit 97996fa (59), pool of 4 workers, from 2026-10-11T03:23:22 to 2026-10-11T03:29:41 (start times). None ran while an eval queue was running on the same machine.

**Fixed to a full pass: 8/59 = 14% (95% CI 5%-22%)** of the designs that still fail with today's checks.

| first failing check | designs | fixed to pass | improved | no gain |
|---|---|---|---|---|
| collision | 12 | 2/12 = 17% (95% CI 0%-42%) | 10 | 0 |
| supported | 6 | 3/6 = 50% (95% CI 17%-83%) | 1 | 2 |
| retained | 16 | 2/16 = 12% (95% CI 0%-31%) | 3 | 11 |
| orientation | 2 | 0/2 = 0% (95% CI 0%-0%) | 2 | 0 |
| valid_solid | 17 | 1/17 = 6% (95% CI 0%-18%) | 6 | 10 |
| other | 6 | 0/6 = 0% (95% CI 0%-0%) | 3 | 3 |

51 of them are ZenScreen designs checked against the placeholder twin of that time (fixed to pass: 3/51 = 6% (95% CI 0%-14%)), not the twin the repo has now.

Median seconds per review: 3.1 (max 147.9).
Fixes kept, per round: sweep 37, seat 16, bridge 9, pose 1.

Top reasons the rest stayed failing (check at the end, reason with numbers as N):
- retained (15): back (+Y) face: N mmN contactN top of contact N mm up; need N mmN and N mm
- supported (10): not supported: contact N mmN = N% of the -Z face (need N%)
- collision (5): collision N mmN on -Z side (limit N mmN)

Example chains:
- e300aa934786 (04_gx10_vertical): supported 15 % short -> orientation 87 deg off -> passes (85.2 g); checks passed 4/10 -> 5/10 -> 10/10; round 1: improves (seat), round 2: proven_fix (pose)
- 3f68730890d6 (live zenscreen stand): retained 15 % short -> retained 0 % short -> passes (391.0 g); checks passed 6/10 -> 6/10 -> 10/10; round 1: improves (sweep), round 2: proven_fix (sweep)
- 9fac427ddb5e (03_gx10_corner): doesn't build (2 pieces) -> passes (24.0 g); checks passed 0/10 -> 10/10; round 1: proven_fix (bridge)

## R1 + Qwen: pose + seat + bridge + sweep + Qwen

Reviewed 51 of the 51 designs the exact fixes left failing: fixed to pass 5/51 = 10% (95% CI 2%-20%); 5 of the 5 passes ended on a fix Qwen made; 141 Qwen calls, 2.8 per design.

51 reviews, commit 97996fa-dirty (36), b39b467-dirty (14), b39b467 (1), pool of 4 workers, from 2026-10-11T03:31:29 to 2026-10-11T11:43:39 (start times). None ran while an eval queue was running on the same machine.

**Fixed to a full pass: 5/51 = 10% (95% CI 2%-20%)** of the designs that still fail with today's checks.

| first failing check | designs | fixed to pass | improved | no gain |
|---|---|---|---|---|
| collision | 11 | 0/11 = 0% (95% CI 0%-0%) | 11 | 0 |
| supported | 2 | 0/2 = 0% (95% CI 0%-0%) | 1 | 1 |
| retained | 14 | 2/14 = 14% (95% CI 0%-36%) | 3 | 9 |
| orientation | 2 | 2/2 = 100% (95% CI 100%-100%) | 0 | 0 |
| valid_solid | 16 | 1/16 = 6% (95% CI 0%-19%) | 13 | 2 |
| other | 6 | 0/6 = 0% (95% CI 0%-0%) | 3 | 3 |

48 of them are ZenScreen designs checked against the placeholder twin of that time (fixed to pass: 5/48 = 10% (95% CI 2%-19%)), not the twin the repo has now.

Median seconds per review: 45.0 (max 224.1).
Fixes kept, per round: qwen 36, sweep 25, seat 11, bridge 7.

Top reasons the rest stayed failing (check at the end, reason with numbers as N):
- supported (17): not supported: contact N mmN = N% of the -Z face (need N%)
- retained (13): back (+Y) face: N mmN contactN top of contact N mm up; need N mmN and N mm
- bed_fit (7): bbox N x N x N mm does not fit the N x N x N mm bed (X over by N mm)

Example chains:
- 8abce9c18274 (live zenscreen stand): doesn't build -> supported 3.9 % short -> retained 35 % short -> passes (123.3 g); checks passed 0/10 -> 4/10 -> 6/10 -> 10/10; round 1: improves (qwen), round 2: improves (qwen), round 3: proven_fix (qwen)
- e3fbc27ca8b0 (live zenscreen stand): orientation 44.1 deg off -> orientation 44.1 deg off -> orientation 41 deg off -> passes (532.2 g); checks passed 5/10 -> 5/10 -> 5/10 -> 10/10; round 1: improves (sweep), round 2: improves (sweep), round 3: proven_fix (qwen)
- cab8110f75e1 (live zenscreen stand): retained 25 % short -> retained 15 % short -> passes (26.9 g); checks passed 6/10 -> 6/10 -> 10/10; round 1: improves (qwen), round 2: proven_fix (qwen)
