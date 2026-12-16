#!/usr/bin/env bash
# the morning health check, on the GX10: llama-server, the API, replay, review, print, the UI and the commit
# usage: bash scripts/smoke.sh      (one PASS/FAIL line each; exit code 0 only if all pass; under 3 minutes)
# read-only: it never starts, stops or restarts sessions (the replay check's temporary API on :8091 stops itself)
APP_DIR="${APP_DIR:-$HOME/caliper-api}"
PY="${VENV:-$HOME/caliper-venv}/bin/python"
cd "$APP_DIR" 2>/dev/null || { echo "FAIL  $APP_DIR not found"; exit 1; }
exec "$PY" scripts/smoke.py "$@"
