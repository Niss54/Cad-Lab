Caliper 1: Problem and Solution
Oct 11, 2026
Caliper designs 3D-printable parts and checks that they fit a specific device, with every design written, tuned and checked on one ASUS GX10. This is part 1 of 3: the problem, the solution, and the story for the judges. It follows the repo at commit d949db5 (Oct 11, 10:20 AM); the team's timed script is docs/PITCH.md.
The story to tell
Open with a person, not a technology. This is an illustrative scenario to tell in your own words:
An engineer at a hardware startup is three weeks from launching a new device. She needs a stand for the demo table, a bracket for the test rig and a cover for shipping. None of these are the product. Each one is an afternoon in CAD software: measure the device, model around it, print for hours, and find out the USB port is blocked by two millimetres. Then she does it again.
She would love to ask an AI to do it. But the AI tools she can use draw one shape and hope, and nothing checks it against her device. And the device isn't public yet, so its exact dimensions can't go to a cloud AI.
Then hold up the ZenScreen, as the team's pitch does: "Designing a part that actually fits a device takes hours of CAD and reprints. AI CAD tools draw one part and hope."
The problem
The problem has three parts, and each one blocks a different group of people.
1. Fit work is slow and unforgiving. Stands, mounts, brackets and enclosures all have to match one device's exact size, port positions and clearances. One wrong number costs a reprint that takes hours.
2. Today's AI design tools check nothing. They produce a shape from a prompt, with no test that it fits the device. The project brief also names a research system, CADCodeVerify, which has one model write free-form CAD code and fix it from pictures, one attempt at a time.
3. The people who need this most can't use the cloud. For a hardware team, pre-launch dimensions are confidential, so a cloud tool is ruled out before quality even matters.
Why this is hard for AI
Language models are good at ideas and bad at exact numbers. Asked for a stand, a model will suggest a sensible shape and then get the slot width wrong by a millimetre. Most tools ask the model to do both jobs at once.
The solution
Caliper treats design as a search and gives each part of the job to whatever is good at it.
• A local model proposes shapes. Several copies of the model each propose a different kind of design, in a fixed CAD format the model server enforces.
• A sweep tunes the sizes. The processor cores try each design at 65 size combinations.
• Exact geometry decides what fits. A CAD engine puts a virtual copy of the device into the part and runs eleven checks.
When a design fails, Caliper first tries exact fixes that need no AI: turning the device to the asked tilt, seating it on the part, joining separate pieces, or moving a size range. Only then is the model asked. Any fix is kept only if the checker says the design got better.
The model, the sweep and the checks all run on one ASUS GX10, and the model listens only on that machine. A public web page is a window into the box: it shows the results to whoever opens it, but the design work stays local.
The line that ties it together
The model proposes, a sweep tunes, and exact geometry decides. Every green part passed exact checks against the device's twin, on this desk.
What a user can do with it
• Type a sentence instead of opening CAD software. The request can name a library device, give a device's own width, height and thickness, or need no device at all, such as a cup or a hook.
• Get a question, not a guess. If a size is missing, Caliper asks for it and invents nothing.
• See why a design fails. Each design shows the check it fails and the measured miss, and every fix tried on it is listed.
• Bring a CAD file. A STEP, STL, 3MF or OBJ file can be the device to fit, a part to review and fix, or just a reference.
• Fix an existing design. Review mode tries fixes on it and labels each one proven fix, improves, no gain or bad patch.
• Print the result. A passing design downloads as STL, 3MF or STEP with a print report: one closed body, fits the bed, sits flat, needs no supports.
• Try it from anywhere. The public page at caliper-olive.vercel.app runs jobs on the GX10 with no login, and shows a replay of a real run when the box is offline.
Numbers you can quote
These are the team's own generated claims, from eval/results_final/CLAIMS.md. Each experiment has only 3 to 6 tasks, so say "suggests" or "in our tests", never "proves".
Point
What was measured
Letting a sweep pick the sizes
Runs that found a passing design doubled, from 3 of 8 to 6 of 8
Several designers, not one
4 designers solved 67% of runs against 33% for one; 16 gave no further gain
A fixed format, not free-form code
1,021 tokens per design against 4,193, about 4 times fewer
The first repair loop (model only)
Added nothing: 6 of 8 runs solved with it, 6 of 8 without
The repair loop with exact fixes first
11 of 12 runs solved with it against 6 of 12 without, with 4 designers; 8 of 12 against 2 of 12 with one
Who repairs the designs
Of the patches kept with 4 designers, 39 came from exact fixes and 9 from the model
Review mode on real failing designs
Exact fixes with no AI turned 8 of 59 into passing ones
Graphics chip and processor at once
The first passing design came after 71 s overlapped, against 108 s in turns; the whole run took about the same either way
The recorded demo run is one run, not an experiment: first passing design at 73.5 s, 2 of 8 designers passed, 186.7 s in all, and a winning stand of 165.0 g printed solid.
The one-minute version
This is the elevator version from the team's docs/PITCH.md:
Caliper designs stands, mounts and enclosures that are proven to fit a real device, entirely on one ASUS GX10. Designing a part that fits takes hours of CAD and reprints. AI CAD tools draw one shape and hope. An unreleased device's dimensions can't go to a cloud AI. Caliper treats design as a search. A local Qwen model proposes shapes in a CAD grammar it must follow. A parameter sweep on the Arm cores tunes the dimensions. Exact geometry checks every candidate against a twin of the device. In tests the sweep doubled the runs that found a passing design, from 3 of 8 to 6 of 8, and a grammar design took 1,021 tokens against 4,193 for free-form code. Our first repair loop, which only asked the AI, added no solves. With exact fixes first, the loop solved 11 of 12 runs, against 6 of 12 without it. Each experiment has only a few tasks, so results suggest; they don't prove.
Words to avoid
The team's pitch and claims files rule these out:
• Not "nothing leaves this box" or "your dimensions never left this desk". The public page shows results through a tunnel, and the optional voice feature uses a cloud service. Say "every design is written, tuned and checked on this box".
• Not "every design is valid" or "the model can't write a broken design". The format is always followed, but designs often fail to build or fit.
• Not "measured twin". The ZenScreen twin is spec size with the USB-C position estimated. Nobody measured the screen.
• Not "the AI repairs its own designs". Most kept fixes came from exact fixes, and the model's came second.
• Not "the repair loop doesn't work". That was the first loop; the loop with exact fixes added solved runs.
• Not "overlapping makes a run finish sooner". Only the first passing design came sooner.
• Not "proves", and no comparison with published benchmark numbers.
