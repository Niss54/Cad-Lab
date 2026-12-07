Caliper 2: How It Works
Oct 11, 2026
Caliper turns a typed request into a printable part by having a local model propose shapes, a sweep tune the sizes, and exact geometry decide what passes. This is part 2 of 3: what was built and how it runs. It follows the repo at commit d949db5 (Oct 11, 10:20 AM); the full system description is docs/ARCHITECTURE.md.
One design run
You pick a device, type a request and press Run. Six steps follow, all on the GX10.
1. Spec. The model (Qwen) turns the sentence into a rule sheet: part type, tilt, clearance, which ports stay open, and the printer bed size.
2. Parallel designers. Several designers run at once on the graphics chip (8 by default in the demo settings). Each writes a design in our fixed CAD format, with sizes left as adjustable ranges. The model server enforces the format, and our compiler builds the solid, so code written by the model is never run.
3. Size sweep. The processor cores test each design at its default sizes and at 64 more sampled size combinations.
4. Eleven checks. Each sample is checked against the device twin, in order, stopping at the first failure and reporting the measured miss.
5. Exact fixes, then the model. When nothing passes, Caliper first tries fixes it can compute from measurements, and only then asks the model for edits. A fix is kept only if the checker says the design got better.
6. Print-ready output. A passing design exports as an STL and a 3MF with a print report.
A device twin is a small file describing the device: its size, its ports and which side it rests on. The ZenScreen twin now uses the MB169CK's spec size (360 × 226 × 12 mm, 780 g), with the USB-C position estimated. Nobody has measured the screen.
In the recorded demo run on the GX10 (run_6d631895, one run, not an experiment), the first passing design came at 73.5 s, 2 of 8 designers passed, and the run took 186.7 s.
The eleven checks
The checks run in this order and stop at the first failure, so every failure names one specific problem.
#
Check
Question it answers
1
Valid solid
Is it one real, buildable piece?
2
Bed fit
Does it fit the printer (220 × 220 × 250 mm by default)?
3
Collision
Does it cut into the device?
4
Clearance
Is there a gap where there should be (enclosures and clips)?
5
Supported
Does the device rest on it (stands and mounts)?
6
Orientation
Is the tilt within 3 degrees of what was asked?
7
Retained
Is a leaning device held at its back, so it can't fall out?
8
Ports open
Is the space in front of each port empty?
9
Stable
Is the centre of gravity over the base?
10
Printable
Can it print without supports?
11
Material
How many grams is it? This one only estimates and fails nothing.
A failure reads as a measurement, such as a tilt in degrees or an overlap in mm³. Among designs that pass, the one using the least material wins. For a device turned on its side, the support and retained checks use whichever face now points down.
The checks do not cover strength or wall thickness, and a pass means the part fits the numbers in the device twin, so it is only as good as those numbers.
The repair loop
A failing design is repaired with exact, computed fixes first, and the model is asked last.
Order
Fix
When it is tried
What it does
1
Pose
The tilt is wrong
Turns the device to the asked tilt, then seats it
2
Seat
Support, collision or retention fails
Moves the device up or down so it rests on the part
3
Bridge
The part is in separate pieces
Adds a box that joins the two closest pieces
4
Sweep
The size samples point past a range's edge
Moves that size range in the direction the samples point
5
Qwen
The fixes above didn't help
The model proposes edits from the failure report, a four-view picture and an exact collision report
Every fix is re-tested on the same size samples and kept only if the result is better: more checks passed, then a smaller miss, then less material. A design stops after two rounds with no gain, plus one last round that may only change the shape.
This order came from a failure. The first loop only asked the model and added no solved runs (6 of 8 with it, 6 of 8 without). With exact fixes first, the loop solved 11 of 12 runs against 6 of 12 without it, with 4 designers. Of the patches it kept, 39 came from exact fixes and 9 from the model.
Any prompt
A request doesn't have to be a stand for a library device. With the device set to "From the request", one model call reads the text, and code then decides between four outcomes.
The request…
What happens
Names a library device
The run goes exactly as with a picked device
Gives a device's width, height and thickness
A box twin is built for that run only, labelled "from your numbers, not measured"
Fits no device (a cup, a hook, a knob)
The part gets only the checks that need no device; the device checks read "Not applicable", never "pass"
Is missing a size
Nothing starts; one question comes back, and the answer is added to the request
No number is invented: code keeps a size only when that number is written in the request.
On 30 varied test requests, 22 of the 23 that ran passed every check, and 7 were answered with a question. One of those passes is not what was asked, because no check compares a part that fits no device with the sizes the request names. Failed requests got one retry, so this shows what works today, not a rate. Each outcome is in eval/results_any_prompt/RESULTS.md.
Review mode and your own CAD
Review mode takes a design that already exists and returns fixes that have each been tested.
• It tries the same fixes as the loop: pose, seat, bridge, sweep, and the model's edits.
• Every fix gets a verdict: proven fix, improves, no gain, or bad patch.
• The best proven fix carries into the next round, giving a before-and-after chain and the best design's printable file.
On 59 real failing AI designs, the exact fixes alone turned 8 into passing ones. On 36 of the designs they left failing, adding the model fixed 4 more, in a batch that stopped early.
Bring your own CAD
A STEP, STL, 3MF or OBJ file can be dropped onto the viewer and used in three ways.
Use
What happens
Device to fit
You name it, pick the face it rests on and enter its ports. The checker then tests designs against its real shape, not a box
Part to review
Review mode may add or cut features after the part, or move the device, but never replaces the part. A blocked port gets an exact cut
View only
It shows as a grey reference body
The limits are stated in the README: ports and mass are typed in, not read from the file; designers still see the device as its bounding box; a mesh that isn't closed is repaired or replaced by its outer hull and flagged approximate; and an uploaded part has no adjustable sizes for the sweep to tune.
Around a run
Several features make a run visible, controllable and usable afterwards.
Feature
What it does
Suggestions
Lists every fix tried on a design: who proposed it (pose, seat, bridge, sweep or Qwen), whether it was kept, and the design's state before and after
Stop and replace
Stop ends a live run and keeps the designs that already passed. Pressing Run with a new request replaces the run that is going
Recent runs and downloads
The last 10 runs can be reopened by link. Every checked design downloads its check report, design file and dimensions
Print-ready output
A passing design downloads as STL, 3MF and STEP with a print report. The print note starts with "CHECK BEFORE PRINTING" when a twin's port position is estimated
Proof panel
Reads the hostname, graphics chip, model server and busy cores from the machine every 2 seconds, and can send the model one tiny live prompt
On-chip activity
A timeline of the graphics chip and processor cores over the run
Public site
caliper-olive.vercel.app is a window into the GX10 through a tunnel, with no login. Visitors get one run every 30 seconds and 20 an hour. Offline, it replays a recorded real run
Replay
A recorded real run plays back with an amber badge if the model or network fails
Caliper Voice (optional, off by default)
Speak a request, hear results narrated, or get a phone call when a run is done. The voice is ElevenLabs; the phone answers are written by Qwen on the GX10
The GX10 does one live run or one review at a time. Voice was merged but still switched off on the GX10 when the docs were last updated, so treat it as untested until a real call has worked.
How it answers the track guidelines
Each ASUS Local AI criterion maps to something that was built. The criteria are as the team's planning docs record them.
Criterion
What was built for it
Develop locally on the hardware
The model, the checker, the server and the website all run on the GX10. A proof panel reads the machine live, and a kiosk script opens the app on the box's own display
Solve a real problem
Device-fit parts are slow to design, and an unreleased device's dimensions can't go to a cloud AI
Novel use of local hardware
The graphics chip writes designs while the processor cores check them. In the controlled test the first passing design came after 71 s overlapped, against 108 s in turns
Show the value of local AI
The model listens only on the box, extra attempts cost nothing per token, and running the server ourselves is what allows the enforced format and 16 parallel slots
Inspire and engage
A live grid of designs failing and passing with reasons, a 3D viewer with the device inside the part, a public page anyone can try, and files ready to print
Why this is good
• Trust comes from measurement. A design passes only when geometry says so, whatever the model claimed.
• A wrong suggestion is cheap. It costs a few seconds and is undone.
• Failures are specific. A number and a location is something a person or a fix can act on.
• It is honest about itself. Live and replay are badged, estimated twins are labelled approximate, and results are generated from logged runs, including the ones that went against the team.
What the recorded results say
The clearest results are that a size sweep doubled solved runs and that a repair loop with exact fixes first nearly doubled them again. Every number below is from eval/results_final/CLAIMS.md, which is generated from logged runs.
Experiment
What was compared
Result
Size sweep (E2)
Default sizes only, against 64 extra samples
3 of 8 runs solved, against 6 of 8
Number of designers (E3)
1, 4 and 16 designers
33%, 67% and 67% of runs solved
Format cost (E1)
Fixed format against free-form code
1,021 tokens and 103 s per design, against 4,193 tokens and 472 s
Format validity (E1)
Same
58% built a valid solid, against 33%; the ranges overlap
First repair loop (L1)
Model-only loop off, against on
6 of 8 runs solved both ways
Repair loop with exact fixes, 4 designers (L5)
Loop off, against on
6 of 12 runs solved, against 11 of 12
Repair loop with exact fixes, 1 designer (L5)
Loop off, against on
2 of 12 runs solved, against 8 of 12
Review mode (R1v3)
Exact fixes on real failing designs
8 of 59 became passing
Review mode plus the model (R1qwen)
The model added, on designs still failing
4 of 36 more became passing; the batch stopped early
Chip overlap, first result (E4)
Overlapped, against in turns
First passing design after 71 s, against 108 s
Chip overlap, whole run (E4)
Same
About the same: 99 s against 105 s
Public benchmark (E5)
Fixed format against free-form code, 39 prompts, no device
25 of 39 were one closed solid, against 14 of 39
Cautions before quoting these
• Each experiment has only 3, 4 or 6 tasks, so the ranges are wide. Say "suggests" or "in our tests".
• Most ZenScreen rows used a placeholder twin. Only the L5 and E4 rows used the current twin, which is spec size with an estimated USB-C position.
• Overlap brings the first result sooner, not the whole run. Never say a run finishes sooner.
• The benchmark result is the team's own setup on a subset of CADPrompt, so it is not comparable with any published number.
• Most repairs came from exact fixes. With 4 designers the loop kept 39 patches from exact fixes and 9 from the model.
An honest line for the pitch
One thing failed first: our repair loop, when it only asked the AI, added no solves. So we put exact fixes ahead of the AI. That loop solved 11 of 12 runs, against 6 of 12 without it.
