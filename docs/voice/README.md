# Caliper Voice samples

Three clips made on the GX10 on Sunday Oct 11, 2026 by `POST /voice/speak` (ElevenLabs Flash v2.5, `eleven_flash_v2_5`, the premade voice "River"). Every sentence was built by `ui/src/voice/narrate.ts` from real events; no model wrote the words.

| File | What it says | Where the sentence comes from |
|---|---|---|
| `01_first_pass.mp3` | "Designer 0 found a stand that passes every check after 80 seconds. It uses 69 grams of plastic." | run_185f6729, a 4-designer ZenScreen run on the GX10 (10:01 AM): its first `candidate_passed` event |
| `02_run_done.mp3` | "Done in 2 minutes. 2 of 4 designers passed. The lightest stand uses 69 grams." | the same run's `run_done` event |
| `03_review_fix.mp3` | "Round 1: the seat fix moved the device up 70.9 millimeters. Then it passes every check." | the review of `grammar/examples/review/failed_collision.json`, from its recorded result (`ui/src/voice/testdata/review_failed_collision.json`) |

Each clip was played back into `POST /voice/transcribe` (ElevenLabs Scribe v2, `scribe_v2`) and came back with the same words and numbers.

The whole run, as the narrator says it:

1. Four designers are working on a stand for the ZenScreen MB169CK.
2. Designer 0 found a stand that passes every check after 80 seconds. It uses 69 grams of plastic.
3. Designer 3 passed too, after 81 seconds. It uses 639 grams of plastic.
4. Designer 2: kept Qwen's fix, which rebuilt a step. It now gets past the solid-shape check; next is the collision check.
5. Designer 2: searched smaller values of base h. It now gets past the collision check; next is the support check.
6. Designer 2: kept Qwen's fix, which moved the device.
7. Done in 2 minutes. 2 of 4 designers passed. The lightest stand uses 69 grams.

## The phone agent's answers come from Qwen on the GX10

Checked on Oct 11, 2026 at 10:30 AM with ElevenLabs' conversation simulation for the "Caliper" agent (text only: no phone number was connected yet, so this was not a real call). The agent's LLM setting is Custom LLM, pointing at `/llm/v1` on the GX10 through the tunnel, model `Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf`. The run summary it was given was run_185f6729's.

| Who | Said |
|---|---|
| Agent (first message, built by code) | Done in 2 minutes. 2 of 4 designers passed. The lightest stand uses 69 grams. |
| Caller | How many grams? |
| Agent (written by Qwen) | The lightest design weighs 69 grams. |
| Caller | How thick are the walls? |
| Agent (written by Qwen) | I do not have that number. |
| Caller | Thanks, goodbye. |
| Agent (written by Qwen) | Goodbye. |

The GX10's own record (`artifacts/voice/agent_llm.jsonl`) has the three questions arriving from ElevenLabs' servers and Qwen's three answers, each in under 1 s. The same request without the secret token gets 401, and any other path under `/llm/` gets 404.
