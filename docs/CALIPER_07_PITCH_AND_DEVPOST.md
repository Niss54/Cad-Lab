# Caliper — Pitch, Demo and Devpost

This is the plan written before the hackathon. Don't rehearse or paste from it. The final versions are `PITCH.md` (the script), `QA.md` (the answers), `DEVPOST.md` (the submission text) and `SUBMIT.md` (the form, field by field, with the submission checklist); where they differ from this file, those and `eval/results_final/CLAIMS.md` win. Some lines below were never measured or are no longer said, for example "16 designers cost about as much per step as one" and "the model can't write a broken design".

Judging: **3-minute pitch + 3-minute Q&A**, starts 2:00 PM sharp. Top teams pitch again in finals at 4:00 PM. Every teammate must be able to explain the project.

ASUS looks for: solving real problems · innovation and novel use of local hardware acceleration · showing the value of local AI · inspiring and engaging.
General judging: technical execution · creativity · impact · demo and presentation.

---

## 1. Pitch structure (3:00 hard limit, ~150 words/min)

| Time | Section | Content |
|---|---|---|
| 0:00–0:20 | Hook | Hold up the ZenScreen. "Designing a part that actually fits a device takes hours of CAD and reprints. AI CAD tools draw one part and hope. And if the device isn't released yet, you can't send its dimensions to a cloud AI." |
| 0:20–0:40 | What | "Caliper designs parts that are proven to fit, entirely on this GX10. It treats design as a search: AI proposes shapes, math tunes the dimensions, exact geometry proves the fit." |
| 0:40–1:40 | Live demo | Type the ZenScreen stand request → constraint sheet → 16 designers fill the grid → red tiles with reasons, repairs → green winners → 3D viewer with the twin inside, port clear → (if printed) set the real ZenScreen on the printed stand. |
| 1:40–2:20 | Why this box | Point at the chip dashboard. "The GPU writes designs while the 20 Arm cores check them, on one chip with shared memory. Generating text here is limited by memory bandwidth, so 16 designers cost about as much per step as one. And the model can't write a broken design: our grammar is enforced token by token." |
| 2:20–2:50 | Evidence | One chart, three numbers (from `eval/results/` only): grammar vs. free-form validity, sweep vs. no sweep, solved % vs. number of designers. One honest finding. |
| 2:50–3:00 | Close | "Your device's dimensions never left this desk, and every part comes with proof it fits." |

## 2. Demo choreography

- **Before judges arrive:**
  - GX10 running; UI open on the laptop or ZenScreen, browser zoomed so text reads from 2 m
  - ZenScreen request typed but not submitted
  - Replay tab ready
  - Printed part on the table
  - Notifications off, laptop on power
- **Know your timing:** the time to first green design for the demo request, measured Saturday night. If it's longer than ~40 s, start the run as you begin the hook.
- **If anything fails:** switch to replay: "Here's the same run recorded last night." Never pretend replay is live.
- Rehearse the exact clicks in the same order every time.

## 3. Q&A prep (answers under 30 words; everyone learns all of them)

| Question | Answer |
|---|---|
| How is this different from text-to-CAD tools? | They generate one shape and hope. We search many, tune dimensions numerically, and prove fit with exact geometry against the real device. Locally. |
| How is this different from CADCodeVerify? | They fix code using pictures, one attempt at a time. We constrain the output grammar, sweep dimensions, verify with measurements, and run many designers in parallel. |
| Can the model write a broken design? | Its JSON always follows our CAD grammar: llama-server enforces the schema, and we never run model-written code. Whether a design builds and fits is measured, and often it doesn't. |
| Why doesn't the AI pick the dimensions? | LLMs are good at ideas, bad at exact numbers. Math is the opposite. So the AI picks the shape and parameter ranges; the sweep finds numbers that pass. |
| How do you know it fits? | OpenCascade checks every candidate: no collision with the device twin, clearance, open ports, support, stability, bed size, overhangs. Numbers, not opinions. |
| Why does it need the GX10? | Privacy for unreleased hardware, nearly free parallel designers because generation is bandwidth-bound, and the CPU cores check while the GPU designs. |
| Why not just one designer? | [E3 numbers: solved % and time vs. N] |
| Did the grammar help? | [E1 numbers] |
| What failed? | [top failure tag + example + what we'd change] |
| Can it do any device? | Any device we can describe as simple shapes with ports. Next step: photo-to-twin with a scale marker [say "built" only if built]. |
| Is it safe to run AI-generated CAD? | The main path never executes model code. The free-form comparison mode runs sandboxed with no network. |
| What would you do with more time? | Assemblies that must mate, a stiffness estimate, a library of verified designs, tree search [if not built]. |

## 4. Each person's 30-second explanation

- A: how the search works and what the experiments show
- B: the grammar, the prompts, and why designs can't be invalid
- C: the geometry checks and how the GX10 runs everything
- D: what the user sees and why it matters

## 5. Devpost sections

1. **Inspiration:** device-fit CAD is slow; AI CAD tools don't prove fit; unreleased designs can't go to the cloud.
2. **What it does:** the demo flow in 5 bullets.
3. **How we built it:**
   - CAD grammar + constrained decoding
   - parallel designers with a shared cached prefix (llama-server, Qwen3.6-35B-A3B)
   - parameter sweep on the Arm cores
   - OpenCascade checks
   - numeric repair
   - FastAPI + WebSocket
   - React + three.js
4. **Architecture:** L1 Mermaid diagram + hardware-mapping view + connection inventory.
5. **Why local / why GX10:** privacy, bandwidth-bound generation making parallel designers cheap, GPU+CPU overlap on unified memory, engine control.
6. **Results:** E1–E4 (and E5/E6 if done) with CIs; failure taxonomy; setup differences vs. CADCodeVerify.
7. **Challenges and lessons learned:** top failure types, what surprised us, what we'd change.
8. **What's next:** photo-to-twin, assemblies, stiffness estimate, design library.
9. **Built with:** Python, llama.cpp (llama-server), Qwen3.6-35B-A3B, CadQuery, OpenCascade, trimesh, FastAPI, SQLite, React, TypeScript, Tailwind, three.js, ASUS Ascent GX10.
10. **Track:** Local AI (ASUS). **Table number:** [__].

## 6. Submission and event checklist

- [ ] Devpost submitted before 12:30 PM (the deadline as of Sunday morning; this plan said 1:00 PM) with Local AI track, table number, repo link, video link
- [ ] Repo README: how to run on the GX10 + replay mode
- [ ] Demo video (≤2 min) works in a private window
- [ ] Architecture diagram and results figures in repo and Devpost
- [ ] Every claim matches `eval/results/`
- [ ] **ASUS survey completed before judging ends**
- [ ] **GX10 returned to the hardware desk by 3:45 PM**, same condition
- [ ] Optional: ASUS content challenge post (LinkedIn/Instagram/TikTok/YouTube) about building on the GX10
