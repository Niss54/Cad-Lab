# When the USB-C port is measured

One human task is left: measure where the USB-C port sits on the real ZenScreen MB169CK. Until then the twin is "estimated", and everything made from it says so: the device list ("· approximate"), the replay fixture's README, `docs/demo/first_green.txt` and the print bundle's first line ("CHECK BEFORE PRINTING").

Run these from the repo root on the laptop. `GX=asus@169.233.72.176`.

## 1. Measure

- Which side of the screen the port is on as you face it: left is `-X`, right is `+X`.
- V: millimetres from the bottom edge of the screen up to the middle of the port.
- U stays 0 (the middle of the 12 mm thickness). The 7 x 13 x 25 keep-out is a plug allowance, not a measurement.

## 2. Write the twin

```bash
python scripts/set_twin.py --id zenscreen --size 360 226 12 --mass 780 \
    --port usb_c <-X or +X> 0 <V> 7 13 25 --name "ASUS ZenScreen MB169CK"
python3 -m twins.accuracy twins/library/zenscreen.json
```

**Expect:** the second command prints `measured`, then a tab, then `ASUS ZenScreen MB169CK`. The name must not contain "estimated" or "PLACEHOLDER": that is what `twins/accuracy.py` reads.

## 3. Test, commit, deploy

```bash
ssh $GX 'mkdir -p ~/_to_delete && mv ~/caliper-fin ~/_to_delete/caliper-fin_$(date +%s); git clone -q ~/caliper-api ~/caliper-fin'
scp twins/library/zenscreen.json $GX:caliper-fin/twins/library/zenscreen.json
ssh $GX 'cd ~/caliper-fin && source ~/caliper-venv/bin/activate && python -m pytest -q'
git add twins/library/zenscreen.json
git commit -m "real ZenScreen twin: ASUS MB169CK (ASUS spec 360x226x12 mm, 780 g; USB-C measured; keep-out is a plug allowance)"
git push
ssh $GX 'cd ~/caliper-api && git pull -q && git log -1 --oneline'
```

**Expect:** every test passes (425 on Oct 11). The API reads twins from the file on each request, so it needs no restart for this.

**If it fails:** a test that holds the old port position. Fix the test, not the twin.

## 4. Record the run

```bash
ssh $GX 'cd ~/caliper-api && bash scripts/demo_ready.sh'
```

**Expect:** `OK    ZenScreen twin is measured: ASUS ZenScreen MB169CK`, then `GO`, then `Ready: open http://169.233.72.176:8080`. No `WARN` line about the twin.

Open the page. The device list shows the ZenScreen with no "· approximate". Request: "A desk stand that holds this screen at 70 degrees, keeps the USB-C port open, and prints without supports". 8 designers. Press **Run** and wait for it to finish; the run id is in the top bar.

```bash
ssh $GX 'cd ~/caliper-api && bash scripts/finalize_demo.sh <run_id>'
```

No flags: it refuses a twin that isn't measured, so if it runs, the twin is measured. **Expect** `twin accuracy: measured` and `replay check: OK`. No winners: run once more.

## 5. Commit the recording

```bash
mkdir -p export/demo && rsync -a $GX:caliper-api/export/demo/<run_id>/ export/demo/<run_id>/
git rm -q -r fixtures/demo_assets && mkdir -p fixtures/demo_assets
cp export/demo/<run_id>/fixtures/demo_assets/* fixtures/demo_assets/
cp export/demo/<run_id>/fixtures/demo_run.jsonl export/demo/<run_id>/fixtures/README.md fixtures/
cp export/demo/<run_id>/first_green.txt docs/demo/first_green.txt
cp export/demo/<run_id>/print/*/part.stl export/demo/<run_id>/print/*/print_report.json export/demo/<run_id>/print/*/PRINT.md docs/print/mb169ck_stand/
```

Then update the lines that quote the recorded run, with the numbers from `docs/demo/first_green.txt` and the print report:

- the "Live demo run" line in `README.md` and `docs/DEVPOST.md`, and drop "USB-C position estimated" from them;
- the "Time to first green" line in `docs/PITCH.md`;
- the run id in `README.md` (Replay backup), `docs/DEMO_CHECKLIST.md` and `docs/screenshots/README.md`;
- every other line that says the twin is estimated. Find them with `grep -n "estimate" README.md docs/DEVPOST.md docs/DEVPOST_FULL.md docs/PITCH.md docs/QA.md docs/DEMO_CHECKLIST.md`; lines between claim markers are not typed by hand, so leave those. By content:
  - `README.md`: the bullet under "What these numbers don't show" that says L5 and E4 used "the twin now in the repo" (they used the estimated one, so name it that way); the "check the port by hand" sentence in "Print-ready output"; the twin named in "Screenshots" and in "Replay backup";
  - `docs/DEVPOST.md`: the "A placeholder twin" bullet under Challenges;
  - `docs/QA.md`: the answers to "Is the ZenScreen twin measured?" and "Can I print the part?", the placeholder-twin bullet under "If they push on a number", and the three facts under "The recorded run";
  - `docs/PITCH.md`: the "Never say measured twin" bullet under "If something fails";
  - `docs/DEVPOST_FULL.md`: the "The ZenScreen twin is estimated" bullet in section 7 and the first bullet of "What's next";
  - `docs/DEMO_CHECKLIST.md`: the first bullet of "Where things stand", the "Until then" sentence in step 1, the preflight warning in step 2 and `--allow-estimated` in step 4.

```bash
git add fixtures docs/demo docs/print README.md docs
git commit -m "demo: real MB169CK run + print-ready stand"
git push
ssh $GX 'cd ~/caliper-api && git pull -q'
```

If PrusaSlicer is on the laptop: `python scripts/print_bundle.py --slice-only docs/print/mb169ck_stand` before the commit, so the bundle carries the slicer's time and grams.

The screenshots in `docs/screenshots/` show the estimated twin; retake them from the new recording if there is time.
