# Replay fixture

`demo_run.jsonl` is run_6d631895, recorded on the GX10 at 2026-10-11 11:29:51 PDT (2026-10-11T18:29:51+00:00), commit 0436970 (the HEAD of /home/asus/caliper-api when the run started, from git reflog), estimated twin "ASUS ZenScreen MB169CK (spec size; USB-C position estimated, not measured)", 360x226x12 mm (W x H x D).
Twin accuracy: estimated (USB-C position estimated, not measured). The body size is real; the port's place is a guess. To be replaced by a recording made after the port is measured.

The run: 8 designers, 2 winners, first green at 73.5 s, 186.7 s in all.
With `REPLAY=true` the API plays these events at their recorded times. `demo_assets/` holds each winner's STL and render and the renders the recommender looked at.

Made with `scripts/export_run.py` (after a demo: `bash scripts/finalize_demo.sh <run_id>` on the GX10).
