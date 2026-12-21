# Caliper — Project Brief

**Track:** Local AI (ASUS Ascent GX10)
**One-liner:** Local AI agents that design parts proven to fit your real devices, and your designs never leave your desk.

---

## 1. Problem

Designing a mount, stand, bracket or enclosure for a specific device is slow, fiddly CAD work. The device's exact dimensions, port positions and clearances all have to be right, or the printed part doesn't fit and you print again.

Existing AI CAD tools don't solve this:
- **Cloud text-to-CAD tools** produce a shape from a prompt, but nothing proves the part fits your device, and your design goes to someone else's servers.
- **Research systems** like CADCodeVerify (ICLR 2025) have one model write CAD code, look at renders and fix it in a loop. That's one attempt at a time, free-form code that often fails to compile, and judging by pictures rather than measurements.
- **For hardware startups and makers, dimensions of unreleased products are trade secrets.** Sending them to a cloud AI is a real problem.

## 2. Users

- Hardware startups and product teams designing enclosures and accessories for unreleased devices
- Makers and engineers who need a quick, correct mount or bracket for a specific device
- Demo user: us, designing a stand for the ASUS ZenScreen ASUS lent us

## 3. Core idea: design as search, on the whole chip

| Step | Who does it | Runs on |
|---|---|---|
| Turn the request into a strict constraint sheet | Spec agent (LLM) | GPU |
| Propose shapes as parametric templates in a CAD grammar the model can't break | Many designer agents in parallel (LLM, constrained decoding, shared cached prefix) | GPU, batched |
| Tune every dimension | Parameter sweep, no AI | Arm CPU cores |
| Prove the part fits | Deterministic geometry checker (OpenCascade via CadQuery) | Arm CPU cores |
| Fix failures using exact numbers | Repair agent (LLM) | GPU |

The GPU generates while the CPU checks, at the same time, on one chip with shared memory.

## 4. Why it must be local / why the GX10

- **Privacy:** device dimensions, photos and designs of unreleased hardware never leave the box.
- **Parallel attempts are nearly free:** text generation on the GX10 is limited by memory bandwidth (273 GB/s), not math. One read of the model's weights can serve 1 designer or 32. Cloud APIs charge per token for every attempt.
- **Whole-chip use:** OpenCascade geometry is CPU-heavy. The GB10's 20 Arm cores check designs while the Blackwell GPU writes new ones.
- **128 GB unified memory:** the LLM, its cached prompt, and (stretch) a vision model or a second, larger model fit at once.
- **Full control of the engine:** custom grammar-constrained decoding and prefix caching, changeable mid-event.

## 5. Core features (must exist by Sat 9:45 PM)

1. **Constraint sheet + device twins.** Spec agent turns a request into JSON constraints. Twin library includes the ZenScreen (measured at the venue) and the GX10 (150 × 150 × 51 mm).
2. **CAD grammar + compiler.** Designers output JSON operations with named parameters, enforced by llama-server's JSON-schema decoding. Our compiler turns them into CadQuery solids. No model-written Python is ever executed.
3. **Parallel designers + parameter sweep.** N designers with different strategy hints; each template is swept across hundreds of dimension combinations on the CPU pool.
4. **Exact geometry checks + numeric repair.** Valid solid, bed fit, no collision with the twin, clearance, ports open, device supported, stable (won't tip), overhang/printability, material estimate. Failures go back to a repair agent with exact numbers.
5. **UI + whole-chip dashboard.**
   - Design grid with live status and failure reasons
   - 3D viewer with the device twin inside the part
   - STL export
   - Live GPU tokens/sec next to CPU checks/sec

## 6. Stretch (in this order)

1. **Design tree search:** check partial designs early, prune bad starts, and continue good ones from their cached prefix.
2. **Camera → device twin:** photo next to a printed ArUco marker gives real-world scale, and the photo stays on the box.
3. **Vision critic:** a vision-language model answers yes/no questions about rendered views.
4. **Two-tier team:** Qwen3.6-35B-A3B drafts and a larger model repairs the top 3, if memory allows both.
5. **Design library:** accepted designs are added as examples to the cached prefix so later requests start from proven patterns.

## 7. Out of scope

Full FEA/stress simulation, multi-part assemblies with moving parts, arbitrary STEP import of complex devices, slicer integration, cloud deployment, login/auth.

## 8. Demo flow

1. Hold up the ZenScreen. "ASUS lent us this. We need a stand, and pretend the design is confidential."
2. Type: *"A desk stand that holds this screen at 70°, keeps the USB-C port open, and prints without supports."*
3. The constraint sheet appears. The grid fills with 16 designers. Each tile shows its strategy, sweep progress, and red/green check results with reasons ("collision 412 mm³ on +X," "blocks USB-C," "tips over at 70°").
4. Repairs appear; green designs rise to the top. The dashboard shows GPU and CPU both busy.
5. Open the winner in 3D. The ZenScreen twin sits in it; clearance is highlighted; the USB-C keep-out zone is clear.
6. (If printed) Put the real ZenScreen on the printed stand.
7. One chart: designs passing every check vs. number of parallel designers, and grammar vs. free-form validity.

## 9. Judging criteria mapping

### ASUS Local AI track

| ASUS criterion | How Caliper answers it |
|---|---|
| Develop locally on hardware | Everything (LLM, sweep, geometry, UI backend) runs on the GX10 |
| Solve real problems | Device-fit CAD is slow and error-prone; unreleased designs can't go to cloud AI |
| Showcase innovation / novel use of local hardware acceleration | Grammar-constrained decoding, batched parallel designers, cached shared prefix, GPU generation overlapped with CPU geometry on one unified-memory chip |
| Show the value of local AI | Privacy of unreleased designs; extra attempts nearly free; full engine control |
| Inspire and engage | Live design grid, 3D twin fit, physical printed part |
| Hardware care + survey | Return by 3:45 PM; survey before judging ends |

### General judging (Hacker Guide)

| Criterion | Our answer |
|---|---|
| Technical execution | Working search pipeline with exact verification and measured results |
| Creativity | Design as search: AI picks shape, math picks numbers, geometry proves fit |
| Impact | Anyone designing hardware accessories, especially pre-launch |
| Demo and presentation | 3-act demo, one diagram, one chart, a part you can hold |
