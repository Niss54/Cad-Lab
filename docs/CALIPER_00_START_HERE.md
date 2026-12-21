# Caliper — Start Here

**Event:** UCSC AI Hackathon @ SF Tech Week, Sat Oct 10 – Sun Oct 11, 2026
**Where:** UCSC Silicon Valley Campus, 3175 Bowers Ave, Santa Clara
**Track:** Local AI (ASUS) — build and demo on the **ASUS Ascent GX10**
**Hacking:** Sat 12:00 PM → Devpost due **Sun 12:30 PM** (feature branches in by 10:30 AM, code freeze 11:00 AM) → judging **Sun 2:00 PM sharp**
**Venue closes 10:00 PM Saturday. The GX10 never leaves the venue.**

## The project in one paragraph

**Caliper** is a private, local multi-agent CAD system that designs mounts, stands, brackets and enclosures that are **proven to fit real devices**. Most AI CAD tools have one model draw one part and hope it's right. Caliper treats design as a **search**:
- **AI proposes shapes.** Design agents write parametric designs in a CAD grammar the model can't break (constrained decoding).
- **Math tunes the dimensions.** A parameter sweep on the GX10's Arm CPU cores tries hundreds of dimension combinations per design.
- **Exact geometry decides what passes.** OpenCascade checks every candidate for collision, clearance, open ports, stability, bed size and printability, while the GPU keeps generating new designs.

Failures get exact numeric repair feedback. Unreleased hardware designs never leave the desk. The demo designs a stand for the ASUS ZenScreen on the GX10, shows the device's digital twin fitting inside it, and (if we can print Saturday night) puts the real ZenScreen on the printed part.

## Files in this pack

| File | What it is |
|---|---|
| CALIPER_00_START_HERE.md | This file: summary, setup, constraints, tonight's checklist |
| CALIPER_01_PROJECT_BRIEF.md | Problem, user, features, demo flow, scope, judging criteria mapping |
| CALIPER_02_SYSTEM_DESIGN.md | Architecture, diagrams, CAD grammar, schemas, checks, search, API, repo layout |
| CALIPER_03_BUILD_PLAN.md | Hour-by-hour plan, roles, checkpoints, cut list, contingencies |
| CALIPER_04_EVALUATION_PLAN.md | Experiments, benchmarks, metrics, statistics |
| CALIPER_05_CLAUDE_INSTRUCTIONS.md | Project instructions for Claude |
| CALIPER_06_PROMPT_PLAYBOOK.md | Exact prompts to paste, in order |
| CALIPER_07_PITCH_AND_DEVPOST.md | 3-minute pitch, demo choreography, Q&A, Devpost text |

## Set up the Claude project

1. Create a project named **Caliper**.
2. Paste the "What are you trying to achieve?" paragraph (below) into that field.
3. Copy the "Project instructions" block from `CALIPER_05_CLAUDE_INSTRUCTIONS.md` into the instructions field. If there isn't one, upload the file.
4. Upload all eight `CALIPER_*.md` files plus the two hackathon PDFs (Track Challenges, Hacker Guide).
5. Work in one chat per workstream (names in `CALIPER_06_PROMPT_PLAYBOOK.md`).

## "What are you trying to achieve?"

> We're building Caliper for the ASUS Local AI track at the UCSC AI Hackathon (Oct 10–11, 2026): a private, local multi-agent CAD system on the ASUS Ascent GX10 that designs mounts, stands, brackets and enclosures that are proven to fit real devices. Instead of one AI drawing one part and hoping, Caliper runs a search on the whole chip. A spec agent turns a request into a constraint sheet. Many designer agents on Qwen3.6-35B-A3B (served with llama-server, sharing one cached prompt prefix) write parametric designs in a JSON CAD grammar enforced by constrained decoding, so they can't produce invalid instructions. A parameter sweep on the GX10's Arm CPU cores tunes every dimension while the GPU keeps generating. A deterministic OpenCascade/CadQuery checker proves each candidate has no collision with the device's digital twin, enough clearance, open ports, stability, a fit on the printer bed, and printability, then feeds exact numbers back for repairs. We must ship a reliable live demo (designing a stand for the ASUS ZenScreen, shown fitting in a 3D viewer and ideally 3D-printed), detailed system-design diagrams of every data flow, and honest measured results: grammar vs. free-form code, template-only vs. template plus sweep, number of parallel designers, overlapped vs. sequential GPU/CPU work, and a CADPrompt benchmark subset. Constraints: the GX10 stays at the venue (on-site hours only), feature freeze Sunday 11:00 AM (feature branches merged or abandoned by 10:30 AM), Devpost by 12:30 PM, hardware returned by 3:45 PM. Keep scope tight, test after every feature, explain technical choices simply, and never invent results.

## Hard constraints

1. **GX10 time is on-site only:** Sat 12:00–10:00 PM, Sun 9:00 AM–1:30 PM (~13 hours). Laptop-only work (UI, charts, write-up) continues at home Saturday night. Schedule GX10 jobs to run unattended while people build other things.
2. **Must build and demo running locally on the GX10.**
3. **Return hardware by 3:45 PM Sunday** in the same condition. **Complete the ASUS survey before judging ends.**
4. **Venue Wi-Fi will be slow** for model downloads. Ask what's preloaded before downloading anything big.
5. **Assume no project code before 12:00 PM Saturday.** Check the Participant Agreement. Planning docs and downloading public datasets/tools are fine.

## Tonight (≤20 minutes, then sleep)

- [ ] Join Discord and verify (discord.gg/s3Y6shpckU → `verify-here`).
- [ ] Ask in Discord:
  - Which models are preloaded on the GX10s? (We ended up running Qwen3.6-35B-A3B in llama-server.)
  - Can teams use Docker and pip on the box?
- [ ] On your laptop, download the CADPrompt benchmark from the CADCodeVerify paper's materials (ICLR 2025, "Generating CAD Code with Vision-Language Models for 3D Designs") so it doesn't depend on venue Wi-Fi.
- [ ] Find out whether you, a friend, your college, or a makerspace can 3D-print Saturday night (optional, but it's the finale).
- [ ] Pack:
  - photo ID, laptop, charger, power strip, water bottle
  - **a ruler or digital calipers** (to measure the ZenScreen for its twin)
  - an Ethernet cable or USB-C Ethernet adapter
- [ ] Plan your ride home for 10 PM Saturday.
