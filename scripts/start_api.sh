#!/usr/bin/env bash
# starts the Caliper API (uvicorn api.main:app) on 0.0.0.0:$API_PORT in tmux session "api"
# usage: bash scripts/start_api.sh
set -e
APP_DIR="${APP_DIR:-$HOME/caliper-api}"
VENV="${VENV:-$HOME/caliper-venv}"
LOG="$HOME/caliper-api.log"
cd "$APP_DIR"

# API_PORT from .env if it's set there, else 8080
PORT="$(grep -s '^API_PORT=' .env | cut -d= -f2 | tr -d '\r' || true)"
PORT="${PORT:-8080}"

if tmux has-session -t =api 2>/dev/null; then
  echo "tmux session 'api' is already running (watch it: tmux attach -t api, log: $LOG)"
  exit 0
fi

if curl -s -m 2 -o /dev/null "localhost:$PORT/twins"; then
  echo "Something else is already serving on :$PORT"
  exit 1
fi

tmux new -d -s api "cd '$APP_DIR' && '$VENV/bin/python' -m uvicorn api.main:app --host 0.0.0.0 --port $PORT 2>&1 | tee -a '$LOG'"

echo "Starting the API. Waiting for :$PORT..."
for i in $(seq 1 30); do
  if curl -s -m 2 -o /dev/null "localhost:$PORT/twins"; then
    echo "Caliper API is up on :$PORT (watch it: tmux attach -t api, log: $LOG)"
    exit 0
  fi
  if ! tmux has-session -t =api 2>/dev/null; then
    echo "uvicorn exited. Check: tail -n 30 $LOG"
    exit 1
  fi
  sleep 1
done
echo "Still not up after 30 s. Check: tail -n 30 $LOG"
exit 1
