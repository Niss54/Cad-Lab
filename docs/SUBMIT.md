# Caliper: the Devpost form, field by field

**Deadline: 12:30 PM Sunday.** That is the deadline, not the target. niss reviews and submits the form.

Nobody has checked the field names below against this hackathon's form. The names in quotes are what Devpost usually calls them, from memory, so match the fields by meaning. The text comes from [`docs/DEVPOST.md`](DEVPOST.md); don't type a number into the form that isn't in that file.

## Before you start

```bash
python3 scripts/sync_claims.py --check
```

It must say every doc is up to date. If it doesn't, run it without `--check`, read the change, commit it, and only then paste.

You also need the video link and the table number.

## The fields

| Field on the form | What goes in it |
|---|---|
| Project title ("Project name") | `Caliper` |
| Tagline ("Elevator pitch") | The bold line at the top of `docs/DEVPOST.md`: `Caliper designs stands, mounts and enclosures that are proven to fit a real device, entirely on one ASUS GX10.` It is 110 characters. |
| Project story ("About the project") | The sections of `docs/DEVPOST.md`, as in the next table. |
| Built with | One tag per item of the `## Built with` line: Python, Qwen3.6-35B-A3B, llama.cpp, CadQuery, OpenCascade, trimesh, FastAPI, SQLite, React, TypeScript, Tailwind CSS, three.js, PrusaSlicer, Claude Code, ASUS Ascent GX10. ElevenLabs and Twilio: see the note under this table. |
| Link ("Try it out"): GitHub | `https://github.com/Niss54/Cad-Lab` |
| Link ("Try it out"): public page | `https://caliper-olive.vercel.app` (it plays the replay, because it is not connected to the GX10 during judging; the `## Try it out` lines of `docs/DEVPOST.md` say so) |
| Video link ("Video demo link") | `____________________` |
| Table number | `____` |
| Team | niss. |

About the tags:

- PrusaSlicer: `scripts/print_bundle.py` slices with it when it is installed, and the bundle in the repo was sliced with it on the laptop (3h 0m 50s, 43.57 g at 15% infill).
- ElevenLabs and Twilio: Caliper Voice is merged and was switched on during the morning. At 11:46 AM `GET /voice/status` answered `enabled: true` and `call_enabled: true`: spoken requests, narration and the phone call are switched on (the call since 11:39 AM; at 09:45 both were false). `docs/DEMO_CHECKLIST.md` has the steps for the call. Add the ElevenLabs tag once a spoken request has been tried on the GX10 (it needs a microphone: the GX10 has none of its own). Add Twilio only if the phone part is set up and a real call worked; if not, take it out of the pasted `## Built with` line too.
- Vercel: the live page is hosted there. Add the tag if you want it; `docs/DEVPOST.md` doesn't list it.

### The story, heading by heading

If the form has one story box, paste everything from `## Inspiration` to the end of `## What's next for Caliper`, headings included. If it has one box per heading, paste the text under the heading of the same name. `## Best Use of ElevenLabs` and `## Try it out` come after those and have their own rows below.

| Devpost heading | Heading in `docs/DEVPOST.md` | What is under it |
|---|---|---|
| Inspiration | `## Inspiration` | One paragraph. |
| What it does | `## What it does` | One paragraph, the feature bullets (Any prompt, Suggestions, Stop and replace, Runs and downloads, Bring your own CAD, Print-ready output) and the Live demo run line. |
| How we built it | `## How we built it` | Five bullets. |
| Challenges we ran into | `## Challenges we ran into` | Three bullets. |
| Accomplishments that we're proud of | `## Accomplishments that we're proud of` | The result lines, and the sentence under them that says the results suggest and don't prove. Paste that sentence too. |
| What we learned | `## What we learned` | Four bullets. |
| What's next for Caliper | `## What's next for Caliper` | Three bullets. |
| The ElevenLabs prize's own text box, if the form has one; if not, the end of the story | `## Best Use of ElevenLabs` | One paragraph. Paste it only if the prize is selected (see Tracks and prizes). |
| "Try it out" links | `## Try it out` | The public page and the code. |

`docs/DEVPOST.md` has HTML comments around each result sentence (`<!-- claim: ... -->`). They are how `scripts/sync_claims.py` finds the sentences, and they don't belong in the form. This prints the story without them:

```bash
sed -E 's/<!--[^>]*-->//g' docs/DEVPOST.md | sed -n '/^## Inspiration/,/^## Best Use of ElevenLabs/p' | sed '$d'
```

On a Mac, add `| pbcopy` to put it on the clipboard. After pasting, look at the preview: no `<!--` should show.

Length, counted at 11:25 AM on Oct 11 with the comments removed: the story (`## Inspiration` to the end of `## What's next for Caliper`) is 1,595 words, `## Best Use of ElevenLabs` is 228, and the whole file from the bold tagline to the end is 1,935. The form states no limit that we know of. Add `| wc -w` to the command above to count again. If a box has a limit, the result lines under Accomplishments are the longest and each can go on its own.

### Pictures

Upload these if the form has a gallery:

- `eval/results_final/fig_headline.png`, `fig_loop_v4.png`, `fig_e4_overlap.png` and `fig_e5_cadprompt.png`: the results charts.
- `docs/screenshots/01_design_run.png`, `02_passed_checks.png`, `03_review.png`, `04_print_panel.png`, `05_results.png`, `06_activity.png`, `07_suggestions.png`: the UI. `docs/screenshots/README.md` says what each one shows and which are replays.
- `docs/diagrams/01_hardware.svg` and `docs/diagrams/02_design_run.svg`, if the gallery takes SVG files. If it doesn't, leave them out.

If the form asks for one thumbnail, use `docs/screenshots/01_design_run.png`.

## Tracks and prizes

| Select | When |
|---|---|
| Local AI (ASUS) | Always. This is our track. |
| Best Use of ElevenLabs | Only once Caliper Voice has been switched on and tried on the GX10: `GET /voice/status` says `enabled: true`, a spoken request worked and, for the phone part, `call_enabled: true` and a real call worked. At 11:46 AM `GET /voice/status` answered `enabled: true` and `call_enabled: true`: spoken requests, narration and the phone call are switched on (the call since 11:39 AM; at 09:45 both were false). `docs/DEMO_CHECKLIST.md` has the steps for the call. Nobody had tried a spoken request from this side when this was written, so try one first. If voice is switched off again, don't select it and don't paste its section. |

Select nothing else unless the project really uses it.

## Features: what is on `main`, and what is switched on

`docs/DEVPOST.md` describes only what is on `main`. Two things to know before pasting:

- **Any prompt is merged** (9:50 AM) and needs no switch. Its bullet is in `docs/DEVPOST.md` under "What it does"; it adds no tag.
- **Caliper Voice is merged and switched on, the phone call included.** Its code, its README section and `## Best Use of ElevenLabs` are on `main`. At 11:46 AM `GET /voice/status` answered `enabled: true` and `call_enabled: true`: spoken requests, narration and the phone call are switched on (the call since 11:39 AM; at 09:45 both were false). `docs/DEMO_CHECKLIST.md` has the steps for the call. Until a spoken request has been tried on the GX10, the form leaves out the ElevenLabs section, the tags and the prize; the phone call is left out of the text unless `call_enabled` is true and a real call worked.

The public page (no login; it plays the replay while it is not connected to the GX10), Bring your own CAD, the proof panel, Suggestions, Stop and replace and the downloads are merged and need no switch.

## Checklist

- [ ] `python3 scripts/sync_claims.py --check` said every doc is up to date before pasting.
- [ ] The preview shows no `<!--` text and no `[__]` or `[link]` blanks.
- [ ] The video link opens in a private window, with no login. Our plan asked for 2 minutes or less. If it shows the replay, the video says so.
- [ ] The repo is public: `https://github.com/Niss54/Cad-Lab` opens in a private window.
- [ ] `https://caliper-olive.vercel.app` opens in a private window, with no login. Its badge says Replay, because the site is not connected to the GX10 during judging (decided at 10:40 AM); `## Try it out` in `docs/DEVPOST.md` says so.
- [ ] The table number is filled in.
- [ ] Local AI (ASUS) is selected. Best Use of ElevenLabs is selected only if voice was switched on and tried; if not, its section and the ElevenLabs and Twilio tags are not in the form either.
- [ ] niss is listed as the author on the submission.
- [ ] The ASUS survey is done before judging ends.
- [ ] Submitted before 12:30 PM, and the page says it is submitted. Take a screenshot of that page.
