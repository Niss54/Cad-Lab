# Caliper: Sunday demo checklist

Steps in order. Each one says who does it, on which machine, and the exact command. Commands come from `README.md` and `scripts/`. The demo checkout on the GX10 is `~/caliper-api`. The GX10 never pushes: commit and push from a laptop, then `git pull` on the GX10.

Fixed times, all Sunday:

| Time | What |
|---|---|
| 10:30 AM | Every feature branch is merged into `main` or abandoned |
| 11:00 AM | Code freeze |
| 12:30 PM | Devpost deadline |
| 2:00 PM | Judging |
| 3:45 PM | GX10 back at the hardware desk |

## Where things stand (Sunday morning)

- The ZenScreen twin is no longer the placeholder. Since 2026-10-11 it is spec size; USB-C position estimated: ASUS's published 360 x 226 x 12 mm and 780 g, with the USB-C port guessed on `-X`, 40 mm up (keep-out 7 x 13 x 25 mm). Nobody measured the screen. Say "spec size; USB-C position estimated"; never call the twin measured.
- The tests no longer hold the placeholder's numbers, so a new twin doesn't break them.
- The old `eval` tmux session is closed, and `demo_ready.sh` ended with `Ready` at 04:08.
- Steps 3 and 4 have been done: live run `run_6d631895` (8 designers, 2 winners, first green at 73.5 s) is the replay fixture in `fixtures/`. Its first-green file is `docs/demo/first_green.txt` and its winner's print files are in `docs/print/mb169ck_stand/`. Repeat them only if the twin or the code changes.
- The API is live (not replay), and its Results tab reads `eval/results_final`.

## 1. Optional: measure the real ZenScreen and write its twin

Only if there is time and a pair of calipers at the venue. Until then the twin stays "spec size; USB-C position estimated".

**Who:** niss measures and runs the script. **Machine:** calipers at the table, then a laptop.

Measure, in mm:

- W, the width. H, the height as the screen stands. D, the thickness.
- The mass in grams, if there is a scale.
- The USB-C port: which face it is on, where its center is, how big the plug is, and how far the plug and cable stick out.

Twin frame: the origin is the center of the bottom face, +Z is up, X is the width, Y is the thickness, and -Y is the front. The code calls `-X` the left face and `+X` the right face. For a port on a `-X` or `+X` face, U is its center along the thickness (0 is the middle) and V is its height above the bottom edge. After writing the twin, turn on **Port keep-outs** in the viewer and check the box sits on the side the real port is on.

From the repo root on the laptop:

```bash
python scripts/set_twin.py --id zenscreen --size <W> <H> <D> --mass <grams> \
    --port usb_c <FACE> <U> <V> <W> <H> <DEPTH> --name "<model name, and what was measured>"
```

It prints the new bounding box and the old one. The scripts read the twin's accuracy from its name: a name with "estimated" in it is treated as estimated, one with "PLACEHOLDER" as a placeholder. Then commit, push, and pull on the GX10:

```bash
git add twins/library/zenscreen.json
git commit -m "twin: ZenScreen measured at the venue"
git push
ssh asus@169.233.72.176 "cd ~/caliper-api && git pull -q"
```

After a new twin, do steps 2 to 4 again so the recording matches it.

**Done when:** the **Target device** list in the UI shows the new name.

## 2. Check the GX10 is ready

**Who:** niss. **Machine:** GX10, over ssh.

```bash
cd ~/caliper-api && bash scripts/demo_ready.sh
```

It runs `scripts/preflight.sh` (Qwen answers and is idle, no eval session, the twin is not the placeholder, the API is live with no run in progress, the tests pass), then warms Qwen up. With the current twin the preflight prints a warning that the USB-C position is estimated; that is not a failure.

**Done when:** it prints `GO` and then `Ready: open http://...:8080`. If it prints `NOT READY`, it lists the checks that failed.

## 3. One live run

**Who:** niss. **Machine:** browser on the laptop; the run happens on the GX10.

1. Open `http://169.233.72.176:8080`.
2. Press **Warm up**.
3. **Target device**: the ZenScreen. **Design task**: the request already in the box. **Designers**: leave it.
4. Press **Run**. The green **Live on GX10** badge shows.
5. Wait for **Run summary**. Write down the run id from the top bar (`run_…`).

Keep other Qwen jobs off the GX10 while it runs. If no design passes, run it again.

**Done when:** **Run summary** shows a time for **First passing design**.

## 4. Record it as the replay

**Who:** niss. **Machine:** GX10, then the laptop.

```bash
cd ~/caliper-api && bash scripts/finalize_demo.sh <run_id> --allow-estimated
```

It saves the time to first green, exports the run as a replay fixture, makes the winner's print bundle and checks the replay on :8090, all under `export/demo/<run_id>/`. It refuses a run made with a placeholder twin, and it refuses one made with an estimated twin unless `--allow-estimated` is given, which the current twin needs. Drop the flag only for a measured twin. At the end it prints the laptop commands that slice the print and commit the fixture. Run those, then `git pull` in `~/caliper-api`.

Put the time from `export/demo/<run_id>/first_green.txt` into `docs/PITCH.md`, under "Before the judges arrive". It now says 73.5 s, from `run_6d631895`.

**Done when:** the script's summary says the replay check passed and the fixture is pushed.

## 5. Try the replay fallback switch

**Who:** niss. **Machine:** GX10.

1. Set `REPLAY=true` in `~/caliper-api/.env`.
2. Restart the API: `tmux kill-session -t =api; bash scripts/start_api.sh`
3. In the browser press **Run**. The amber **Replay of a recorded run** badge shows.
4. Set `REPLAY=false`, restart the API the same way, and run `bash scripts/demo_ready.sh` again.

**Done when:** you have seen the amber badge once and the box is back to live.

## 6. Branches in by 10:30 AM, code freeze at 11:00 AM

**Who:** niss. **Machine:** laptop, then the GX10.

By 10:30 AM every feature branch is merged into `main` or abandoned. A branch that isn't merged by then stays out of the demo and out of the docs. At 11:00 AM the code freezes:

```bash
git push                                                          # laptop, last code change
ssh asus@169.233.72.176 "cd ~/caliper-api && git pull -q"
powershell -ExecutionPolicy Bypass -File scripts/deploy_ui.ps1    # niss's laptop, if the UI changed
ssh asus@169.233.72.176 "cd ~/caliper-api && tmux kill-session -t =api; bash scripts/start_api.sh && bash scripts/demo_ready.sh"
```

After 11:00 AM, change only docs.

**Done when:** `demo_ready.sh` says `Ready` on the frozen code.

## 7. Rehearse 3 times

**Who:** niss. **Machine:** laptop and GX10, as in the real pitch.

Steps 8 and 9 have the hard deadline: the Devpost is due at 12:30 PM, and the video link goes in it. If time is short, do them first and rehearse after.

- Follow `docs/PITCH.md` with a timer, including "Before the judges arrive".
- Each rehearsal starts a live run. Press **Stop** on the last run, or wait for it to finish, before the next one: the server does one live run at a time. After a stop, Qwen may finish its in-flight requests for a few seconds.
- The run limit (one start per visitor every 30 s, 20 an hour) is only for visitors on the public site. The kiosk talks to the API directly, so pressing **Run** with a new request (it replaces the run that is going) works there at any time.
- After each one, practice questions from `docs/QA.md`.

**Done when:** three run-throughs end under 3:00.

## 8. Record the demo video

**Who:** niss records and reviews it. **Machine:** laptop.

Screen-record one run-through. `docs/CALIPER_07_PITCH_AND_DEVPOST.md` asks for 2 minutes or less, and for the link to work in a private window. If it shows the replay, say so in the video.

## 9. Submit Devpost before 12:30 PM

**Who:** niss reviews and submits. **Machine:** laptop.

12:30 PM is the deadline, not the target. Start the form as soon as the video link exists.

Follow [`docs/SUBMIT.md`](SUBMIT.md) field by field. It says which part of `docs/DEVPOST.md` goes in which field, lists the tags, the links, the pictures and the track, and ends with a checklist.

**Done when:** every box of the checklist in `docs/SUBMIT.md` is ticked and the page says the project is submitted.

## 10. ASUS survey

**Who:** niss. **Machine:** phone or laptop. Do it before judging ends.

## The demo is hosted on the GX10; the tunnel is up only for the phone call

**Who:** niss. **Machine:** GX10, over ssh.

The demo is the UI the GX10 serves itself, `http://169.233.72.176:8080` (on the GX10: `http://localhost:8080`). At 10:44 AM on Oct 11 that page was loaded in Chromium and Firefox and every request went to the GX10. The public site is not part of the demo.

1. **The tunnel is for the phone agent only.** The ElevenLabs agent that makes the call gets its answers from Qwen on the GX10 through the tunnel's `/llm/v1` door (it needs a token; without one it answers 401). `bash ~/caliper-api/scripts/tunnel.sh status` prints `PASS`. If the call will not be shown, `bash ~/caliper-api/scripts/tunnel.sh stop` makes everything local; a call then reads the run summary but cannot answer questions.
2. **After any tunnel start, tell the agent the new address:** `cd ~/caliper-api && source ~/caliper-venv/bin/activate && python scripts/voice_agent.py setup`. It prints `updated agent Caliper` and `phone number already imported`.
3. **Leave the Vercel site alone.** Do not run `scripts/vercel_api_url.sh`: https://caliper-olive.vercel.app is not pointed at the tunnel, so it only plays the recorded run `run_6d631895` with a **Replay** badge.
4. **The call:** `curl -s localhost:8080/voice/status` on the GX10 says `"call_enabled":true` (since 11:39 AM). The call goes to the saved phone from the Twilio trial number. Twilio's trial message plays first: press any key, then the agent reads the summary and answers. The 11:30 AM test call rang and ended at 13 s because no key was pressed; no call has been heard end to end yet.
5. **No passcode, auto-update off:** the page shows no **Unlock live design**; `grep AUTO_UPDATE ~/caliper-api/.env` says `AUTO_UPDATE=0`.

**Done when:** `http://169.233.72.176:8080` shows **Live on GX10 · 5LHZ** and, if the call is part of the demo, `tunnel.sh status` prints `PASS`.

Voice is the part that is not local: speech goes to ElevenLabs and the call goes through Twilio (see `GET /voice/status` and `docs/voice/README.md`).

## Before judging: bash scripts/smoke.sh

On the GX10: `bash ~/caliper-api/scripts/smoke.sh`. It prints one PASS/FAIL line for llama-server, the API (status, twins, results, tasks), replay, review mode, the print bundle, the UI and the commit. It is read-only, and its own header gives it under 3 minutes.
Exit code 0 means all pass. A FAIL line says what to do, e.g. `git pull` in `~/caliper-api`, or restart the `api` session so it serves the new UI build.

## Any prompt (when a judge asks for a different part)

Set **Target device** to **From the request**, type what they ask for, press **Run**. If a question appears under the task box, type the numbers it asks for and press **Answer**; never guess a size for them. A part with no device shows "Freestanding part: checked for printability" and its device checks read "Not applicable". <!-- any-prompt:line -->On 30 varied requests (4 designers, 3 iterations, 180 s each), 14 device prompts: 9 of the 10 that ran passed every check (8 on the first run), 4 were answered with a question; 10 freestanding prompts: 9 of the 9 that ran passed every check (8 on the first run), 1 was answered with a question; 6 hard cases: 3 of the 4 that ran passed every check, 2 were answered with a question. Each request counts with its last run (10 were run more than once: the ones that failed got one retry, and RESULTS.md lists the rest), so this shows what works today, not a rate. (source eval/results_any_prompt/any_prompt.jsonl, commit 0436970, 41d434c, 41d434c-dirty, 7589f1e, 874ab3b, c6d19ca)<!-- /any-prompt:line --> If it fails, read out what the report says and move on; a picked ZenScreen or GX10 still runs exactly as rehearsed.

## 11. Judging at 2:00 PM

**Who:** niss. **Machine:** laptop and GX10.

Set up from "Before the judges arrive" in `docs/PITCH.md`: `demo_ready.sh`, Present mode, **Warm up**, the review left finished on the **Review** view, the **Results** view scrolled to `fig_headline.png`.

Show the judges: the Proof panel, + optionally ssh in and run nvidia-smi and tmux attach -t qwen.

## 12. Return the GX10 by 3:45 PM

**Who:** niss. **Machine:** GX10 and niss's laptop.

Before it goes back, get everything off it:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/export_tonight.ps1 -DryRun   # shows what it would copy
powershell -ExecutionPolicy Bypass -File scripts/export_tonight.ps1
```

Also copy `export/demo/<run_id>/` if step 4's commands haven't already. Then hand the GX10 back to the hardware desk in the condition it came in.

Finals are at 4:00 PM, after the GX10 is gone. If we might be in them, check before 3:45 that replay runs on a laptop: `REPLAY=true` in the laptop's `.env`, the UI built with `npm run build` in `ui/`, then `python -m uvicorn api.main:app --port 8080`. This is untested. `api.main` does import on a laptop without CadQuery, and that is all that has been checked.
