#!/usr/bin/env bash
# after the demo recording, on the GX10: one command from the recorded run to the replay fixture and the print files
# usage: bash scripts/finalize_demo.sh <run_id> [--allow-estimated] [--allow-placeholder]
#   a) time to first green          -> export/demo/<run_id>/first_green.txt
#   b) the run as a replay fixture  -> export/demo/<run_id>/fixtures/ (demo_run.jsonl, demo_assets/, README.md)
#   c) print bundle of the winner   -> export/demo/<run_id>/print/<design_id>/ (fewest grams; a tie goes to the first pass)
#   d) replay check on :8090 (a temporary API that shuts itself down)
#   e) a summary
# It refuses a run made with a twin that isn't measured (twins/accuracy.py) unless its flag is given: --allow-estimated
# for a twin whose USB-C position is estimated, --allow-placeholder for a placeholder. So neither can pass as the final
# demo by accident, and the fixture's README, the summary and first_green.txt all say which accuracy the run had.
# Everything goes to export/ (gitignored): the checkout stays clean for git pull. The fixture is committed from the
# laptop (commands printed at the end). It never starts, stops or restarts tmux sessions.
set -uo pipefail
APP_DIR="${APP_DIR:-$HOME/caliper-api}"
PY="${VENV:-$HOME/caliper-venv}/bin/python"
RUN=""
ALLOW=""
for arg in "$@"; do
  case "$arg" in
    --allow-placeholder) ALLOW="$ALLOW --allow-placeholder" ;;
    --allow-estimated) ALLOW="$ALLOW --allow-estimated" ;;
    -*) echo "unknown option: $arg"; exit 2 ;;
    *) RUN="$arg" ;;
  esac
done
if [ -z "$RUN" ]; then
  echo "usage: bash scripts/finalize_demo.sh <run_id> [--allow-estimated] [--allow-placeholder]"
  exit 2
fi
cd "$APP_DIR" || { echo "no $APP_DIR"; exit 1; }
OUT="export/demo/$RUN"
mkdir -p "$OUT"
HOST="$(hostname -I 2>/dev/null | awk '{print $1}')"
HOST="${HOST:-169.233.72.176}"
# the output folder as scp sees it from the laptop (relative to the GX10 user's home)
REMOTE="${APP_DIR#"$HOME"/}/$OUT"

echo "== which twin and commit $RUN used"
"$PY" scripts/demo_facts.py check "$RUN" --out "$OUT" $ALLOW
code=$?
[ "$code" -eq 0 ] || exit "$code"

echo
echo "== a) time to first green"
"$PY" scripts/first_green.py "$RUN" | tee "$OUT/first_green.txt"
[ "${PIPESTATUS[0]}" -eq 0 ] || { echo "first_green.py failed"; exit 1; }
# which twin the time was measured with, and how far that twin can be trusted
"$PY" -c 'import json, sys; f = json.load(open(sys.argv[1])); print("twin: %s" % (f["twin_name"] or "unknown")); print("twin accuracy: %s" % f["twin_accuracy"])' "$OUT/facts.json" | tee -a "$OUT/first_green.txt"

echo
echo "== b) replay fixture"
"$PY" scripts/export_run.py "$RUN" --out "$OUT/fixtures" || { echo "export_run.py failed"; exit 1; }
"$PY" scripts/demo_facts.py readme "$OUT" || exit 1
echo "README: $OUT/fixtures/README.md"

echo
echo "== c) print bundle of the winning design"
WINNER="$("$PY" -c 'import json, sys; w = json.load(open(sys.argv[1]))["winner"]; print(w["design_id"] if w else "")' "$OUT/facts.json")"
if [ -n "$WINNER" ]; then
  "$PY" scripts/print_bundle.py "$WINNER" --twin zenscreen --out "$OUT/print/$WINNER" || { echo "print_bundle.py failed"; exit 1; }
else
  echo "no design passed, so there is nothing to print"
fi

echo
echo "== d) replay check on :8090"
"$PY" scripts/replay_check.py "$OUT/fixtures" --port 8090
check=$?

echo
echo "== e) summary"
"$PY" scripts/demo_facts.py summary "$OUT" --replay-check "$check"

echo
echo "== on the laptop (PowerShell, from the repo root)"
if [ -n "$WINNER" ]; then
  echo "Slice the print bundle (PrusaSlicer runs on the laptop):"
  echo "  New-Item -ItemType Directory -Force export\\demo\\$RUN | Out-Null; scp -r asus@${HOST}:$REMOTE/print/$WINNER export\\demo\\$RUN\\; python scripts\\print_bundle.py --slice-only export\\demo\\$RUN\\$WINNER"
fi
echo "Commit the replay fixture (it replaces the old one), then git pull in ~/caliper-api:"
echo "  git rm -q -r --ignore-unmatch fixtures/demo_assets; scp -r asus@${HOST}:$REMOTE/fixtures/* fixtures\\; git add fixtures/demo_run.jsonl fixtures/README.md fixtures/demo_assets; git commit -m \"replay fixture: $RUN\"; git push"
[ "$check" -eq 0 ]
