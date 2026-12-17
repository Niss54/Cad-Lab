#!/usr/bin/env bash
# runs the loop experiments in tmux session "evals": L1, then E3, then E2; then summary.csv, the figures, RESULTS.md
# usage: bash scripts/queue_evals.sh              start (refuses if Qwen is down or busy, or a queue already runs)
#        bash scripts/queue_evals.sh --dry-run    print each step's plan and estimated time, run nothing
#        extra args go to every eval/run_eval.py step and win over the defaults below
# stop:  tmux kill-session -t evals    then run this again to continue; finished rows are skipped
#
# every step uses a fixed 300 s budget, E3 included, not the 90 s in CALIPER_04: one Qwen call takes 70-90 s with
# 8 lineages running, so at 90 s a lineage can't finish even one repair round and the loop conditions would compare
# nothing. E3 leaves out 03_gx10_corner so E3 (n1, n16) and E2 sweep_off fit about 100 min; E3 n4 and E2 sweep_on
# are copies of L1 rows (--reuse), so they cost nothing once L1 has run.
set -euo pipefail
CALIPER="${CALIPER:-$HOME/caliper}"
PY="${VENV:-$HOME/caliper-venv}/bin/python"
SESSION=evals
LOG="$CALIPER/eval/results/queue.log"
LLM="http://127.0.0.1:8001"
TASKS="01_zenscreen_stand,03_gx10_corner,04_gx10_vertical,06_gx10_tray"
E3_TASKS="01_zenscreen_stand,04_gx10_vertical,06_gx10_tray"
COMMON=(--seeds 0,1 --budget 300 --reuse)
STEPS=("--only L1 --tasks $TASKS" "--only E3 --tasks $E3_TASKS" "--only E2 --tasks $TASKS")

cd "$CALIPER"

for arg in "$@"; do
  if [ "$arg" = "--dry-run" ]; then
    for step in "${STEPS[@]}"; do
      echo "== $step"
      # shellcheck disable=SC2086
      "$PY" eval/run_eval.py $step "${COMMON[@]}" "$@"
    done
    echo "(a step planned before L1 has rows counts E3 n4 and E2 sweep_on as runs; with --reuse they become copies)"
    exit 0
  fi
done

if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "The queue is already running (watch: tmux attach -t $SESSION; stop: tmux kill-session -t $SESSION)."
  exit 1
fi
if pgrep -f 'eval/(run_eval|e1)\.py' >/dev/null; then
  echo "An eval is already running outside this queue:"; pgrep -af 'eval/(run_eval|e1)\.py'
  exit 1
fi

if ! curl -s -m 5 -o /dev/null "$LLM/v1/models"; then
  echo "llama-server isn't answering on $LLM. Start it first: bash scripts/start_qwen.sh"
  exit 1
fi

echo "Note: the API has no endpoint that says whether a live run is going, so that check is skipped."
echo "Checking Qwen's slots instead: a live run (or anything else) using them means it's not idle."
for i in 1 2 3; do
  busy="$(curl -s -m 5 "$LLM/slots" | "$PY" -c 'import json, sys; print(sum(s.get("is_processing", False) for s in json.load(sys.stdin)))' 2>/dev/null || echo "?")"
  if [ "$busy" = "?" ]; then
    echo "Couldn't read $LLM/slots, so the busy check is skipped."
    break
  fi
  if [ "$busy" != "0" ] && [ "${QUEUE_FORCE:-0}" != "1" ]; then
    echo "$busy of Qwen's slots are busy, so something is using it (a live run or the demo?). Not starting."
    echo "Wait until it's idle, or start anyway with: QUEUE_FORCE=1 bash scripts/queue_evals.sh"
    exit 1
  fi
  sleep 1
done

mkdir -p "$(dirname "$LOG")"
body=""
for step in "${STEPS[@]}"; do
  # shellcheck disable=SC2086
  cmd="$(printf '%q ' "$PY" eval/run_eval.py $step "${COMMON[@]}" "$@")"
  body+="echo \"== $step: started \$(date '+%F %T')\"; $cmd; echo \"== exited with \$? at \$(date '+%F %T')\"; "
done
# metrics and figures run whether the steps finished or stopped early; they only read runs.jsonl
tmux new -d -s "$SESSION" "cd '$CALIPER' && export PYTHONUNBUFFERED=1 && {
  $body
  '$PY' eval/metrics.py
  '$PY' eval/figures.py
  '$PY' eval/summarize.py > /dev/null && echo \"== RESULTS.md updated\"
  echo \"== done \$(date '+%F %T')\"
} 2>&1 | tee -a '$LOG'"

echo "Queue started in tmux session '$SESSION'."
echo "Watch: tmux attach -t $SESSION   (detach: Ctrl-b d)   log: $LOG"
echo "Stop:  tmux kill-session -t $SESSION   (run this script again to continue)"
