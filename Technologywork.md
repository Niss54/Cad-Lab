Caliper 3: Technology Choices
Oct 11, 2026
Every choice below follows one rule: the model proposes, and exact geometry decides. Each table gives the choice and why we made it. "Recorded" means the reason is written in the repo; "our reading" means it is inferred. This is part 3 of 3, following the repo at commit d949db5 (Oct 11, 10:20 AM).
The model layer
One off-the-shelf model does three jobs: reading the request, proposing designs, and recommending fixes.
Choice
Why
Qwen3.6-35B-A3B in llama-server, not the planned Nemotron
Recorded in the team's Q&A: it gave an enforced output format with thinking off, parallel slots, and vision, so the fix step can look at a picture of the design.
Run the model server ourselves, on the GX10
Recorded in the README: that is what gives an enforced format, thinking turned off and 16 parallel slots. The model listens on the box only.
No training or fine-tuning
The model is steered by a written manual, worked examples and a forced output format. Our reading: a prompt can be changed in minutes during a hackathon, and training cannot.
Shared text first, hint last
Recorded in the code: every designer sends the same opening, so the server can reuse work it has already done. A Warm up button preloads it.
A different strategy hint and randomness per designer
Recorded in the design doc: so the designers explore different shapes instead of the same one.
Validate every reply, retry once, then mark it failed
Recorded in the code rules. The retry shows the model its own error.
Several designers, but not as many as possible
Measured: 4 designers solved 67% of runs against 33% for one, and 16 gave no further gain. The demo default is 8.
The design format
The model never writes code. It fills in a fixed design format, and our own compiler builds the shape.
Choice
Why
A fixed menu of building moves instead of free code
Recorded in the design doc: valid instructions, no running of AI-written code, and fewer tokens. Measured: 1,021 tokens per design against 4,193 for free-form code.
Sixteen moves, up from thirteen
Recorded: revolve, loft and hole pattern, plus a hollow closed shell, were added so round and hollow parts such as cups and knobs can be built.
Sizes as ranges and formulas
This is what lets a sweep, not the model, pick the numbers. Measured: the sweep took solved runs from 3 of 8 to 6 of 8.
Formulas limited to arithmetic, min and max
A small safe calculator evaluates them, so nothing the model writes can run as a program.
A tidy-up step before validation
It fixes small slips such as duplicate names or steps in the wrong order, so a nearly right design isn't thrown away.
Edits as small patches
Recorded in the architecture doc: every recommendation is a patch the code can apply, so one mechanism serves automatic repair and review.
An "imported" move that only people can add
Recorded: an uploaded CAD part enters as one fixed move. The format sent to the model leaves it out, so designers never write one.
The format guarantees well-formed instructions and nothing more. In the format experiment 58% of designs built a valid solid, so never say every design is valid.
The geometry layer
Fit is measured by an exact CAD engine on the processor cores, never judged by the model.
Choice
Why
CadQuery on OpenCascade
An exact CAD engine, so overlaps and distances are measured, not estimated. It also had builds for the GX10's Arm processor, which the design doc flagged as a requirement.
Latin hypercube sampling, 64 tries plus the defaults
It spreads the tries evenly across every size range, so few samples cover a lot of ground.
16 worker processes
Recorded: the box has 20 cores, and the rest are left for the model server, the web server and the system.
Separate processes with a 5-second limit
Recorded: the CAD engine can hang on odd shapes, and a hung process can be dropped without stalling the rest.
Workers started fresh, not copied
Recorded from the first experiment on the box: copying a process that already runs the CAD engine can deadlock.
Checks in order, stopping at the first failure
Recorded: it saves time, and it names the single problem to fix first.
The support face follows the device's pose
Recorded: a device turned on its side rests on a different face, and the old rule misjudged those designs.
Device twins carry an accuracy label
Recorded: placeholder, estimated or measured. The label drives the on-screen "approximate" note and the print warning.
Skip a rounded edge that can't be built
Recorded: rounding is cosmetic, so it shouldn't fail a whole design.
Separate print checks on the exported file
Recorded: the STL itself is checked for one closed body, bed fit, flat contact and no supports, so the printable file is what was tested.
The repair loop
A failing design gets exact, computed fixes first, and the model is asked last.
Choice
Why
Exact fixes ahead of the model
Measured: the first loop, which only asked the model, added no solved runs (6 of 8 with it, 6 of 8 without). With exact fixes first, the loop solved 11 of 12 runs against 6 of 12 without it.
Four exact fixes: pose, seat, bridge, sweep
Recorded: each answers one kind of failure with a measurement (wrong tilt, device not resting on the part, separate pieces, a size range that stops too soon). None needs a model call.
The model asked without "set this size" edits
Recorded: a value inside a size's range is one the sweep already tried, so those edits were wasted.
An exact collision report for the model
Recorded: it names which piece overlaps the device, by how much and near which face, so the fix can be a number.
Keep a fix only if the re-test is better
The same rule for every source of fix, judged on the same size samples, so a wrong suggestion costs seconds and is undone.
Every fix tried is shown
Recorded: the Suggestions list names who proposed each fix and what came of it, so the repair is visible, not claimed.
Of the patches the loop kept with 4 designers, 39 came from exact fixes and 9 from the model. So the fair description is "exact fixes repair most designs, and the model adds some", not "the AI repairs its own designs".
The server, website and public access
A small web server on the GX10 runs the engine and serves the website, so the whole demo comes from the box.
Choice
Why
FastAPI with a WebSocket
The server pushes each event as it happens, which is what makes the live grid possible.
SQLite and plain files
No database server to set up. Every live event also goes to a log file, so a finished run reopens even after a restart.
React, TypeScript, Tailwind and three.js
A standard web stack with a 3D viewer that loads printable files directly.
One job at a time, newest request wins
Recorded: a run uses the checker workers and the model's slots, so a new request replaces the live run instead of queueing.
A public site through a tunnel
Recorded: the same website is hosted on Vercel and reaches the GX10 through a cloudflared tunnel, so judges can try it themselves.
No login, but rate limits for outside visitors
Recorded: a passcode was tried and removed. Visitors through the tunnel get one run every 30 seconds and 20 an hour.
The model reachable only on the box
Recorded: llama-server listens on 127.0.0.1. What leaves through the tunnel is the server's answer to a browser that asked.
Replay with an on-screen badge
Recorded: a backup if the model or venue Wi-Fi fails, clearly labelled so it is never passed off as live. The public site falls back to it when the GX10 is offline.
A proof panel and an on-chip timeline
Recorded: live readings from the machine show the work is happening on the GX10, on both the graphics chip and the processor cores.
Voice as an optional add-on
Recorded: ElevenLabs provides speech, and the phone answers are written by Qwen on the GX10 through one token-protected path. It is off unless keys are set.
Evidence and how we worked
The numbers are generated from logged runs, and the build was organised so two people could work in parallel.
Choice
Why
Experiments run the same code as a live run
Recorded: each run is one logged row, so a result describes the real system.
Results and claims are generated, never typed
Recorded: one script builds the results folder, and another copies the allowed sentences into the README, the Devpost text and the pitch.
A "don't say" list next to the claims
Recorded: the claims file names what may not be said, such as "every design is valid" or "proves".
Negative results are kept
Recorded: the first repair loop's flat result stays in the results, next to the loop that replaced it.
Four data formats frozen first
Recorded in the build plan: the design format, the device twin and rule sheet, the check report, and the live event messages were fixed early so every module could be built cleanly against stable contracts.
Unified ownership by niss
niss owns the entire stack: the grammar, model agents, search, evaluation, twins, checks, server, website, GX10 setup, and diagrams.
Risky parts tested first
Small experiments proved the CAD engine and the forced output format worked on the box before anything was built on them.
Architecture diagrams drawn from the code
Recorded in docs/ARCHITECTURE.md: fourteen diagrams where every box names a real function, endpoint or file.
Built with Claude Code, with a test file for nearly every piece
Recorded in the README and the project rules: build the smallest testable piece, run its test, then commit.
Limits and gaps still open
• The ZenScreen twin is not measured. It uses the MB169CK's spec size with the USB-C position estimated, so the print note says to check the port before printing.
• Wall thickness and strength are not checked.
• A part with no device is not compared with the sizes the request names. One of the 30 any-prompt tests passed every check while leaving out a size that couldn't be printed.
• The samples are small. Each experiment has 3, 4 or 6 tasks, and most ZenScreen rows used the older placeholder twin.
• The review-plus-model batch is partial. It stopped after 36 of 51 designs.
• Voice is merged but was still off on the GX10 when the docs were last updated, and the phone-call script had not been rehearsed with a real call.
• Uploaded CAD has limits. Ports and mass are typed in, designers see only the bounding box, and an uploaded part has no sizes for the sweep to tune.
• The public page shows what the server shows. While the tunnel is on, devices, runs and results reach whoever opens the page, so "nothing leaves the box" is not a claim to make.
• Tree search was planned and never built.
