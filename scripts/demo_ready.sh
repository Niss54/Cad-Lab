#!/usr/bin/env bash
# right before the demo, on the GX10: the preflight checks, then a Qwen warm-up, then where to open the UI
# usage: bash scripts/demo_ready.sh     (exit code 0 = ready)
# read-only: it never starts, stops or restarts sessions; the warm-up is one Qwen request
APP_DIR="${APP_DIR:-$HOME/caliper-api}"
PY="${VENV:-$HOME/caliper-venv}/bin/python"
cd "$APP_DIR" 2>/dev/null || { echo "NOT READY: $APP_DIR not found"; exit 1; }

out="$(bash scripts/preflight.sh 2>&1)"
code=$?
if [ "$code" -ne 0 ]; then
  echo "NOT READY. The preflight failed these checks:"
  printf '%s\n' "$out" | grep -E '^  FAIL' || printf '%s\n' "$out" | tail -5
  printf '%s\n' "$out" | tail -1
  exit 1
fi
printf '%s\n' "$out"

echo "Warming up Qwen..."
"$PY" scripts/warmup.py || { echo "NOT READY: the warm-up failed (see above)"; exit 1; }

PORT="$(grep -s '^API_PORT=' .env | tail -1 | cut -d= -f2 | tr -d '\r')"
PORT="${PORT:-8080}"
HOST="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "Ready: open http://${HOST:-localhost}:$PORT (or bash scripts/kiosk.sh)"
