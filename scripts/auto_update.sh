#!/usr/bin/env bash
# keeps the GX10's API on origin/main: every 2 min, if AUTO_UPDATE=1 in .env, main moved and the GX10 is idle,
# pull (fast-forward only), reinstall requirements if they changed, smoke-test, and restart tmux "api" only if the
# smoke passes; otherwise go back to the old commit and log why. Log: artifacts/auto_update.log
# usage: tmux new -d -s updater "bash ~/caliper-api/scripts/auto_update.sh"     (stop: tmux kill-session -t =updater)
#        bash scripts/auto_update.sh --once                                      (one check, then exit)
# exported: scripts/smoke.sh and start_api.sh read the same two
export APP_DIR="${APP_DIR:-$HOME/caliper-api}"
export VENV="${VENV:-$HOME/caliper-venv}"
INTERVAL="${UPDATE_INTERVAL:-120}"
cd "$APP_DIR" || { echo "no $APP_DIR"; exit 1; }
mkdir -p artifacts
LOG="$APP_DIR/artifacts/auto_update.log"
# a commit whose smoke failed isn't tried again until main moves past it
SKIP="$APP_DIR/artifacts/auto_update.skip"

log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }
env_value() { grep -s "^$1=" .env | tail -n 1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^["'\'']//' -e 's/["'\'']$//'; }

# says why the API isn't idle, or nothing when it is (a live run or a review would be cut off by a restart)
busy() {
  local port status
  port="$(env_value API_PORT)"
  status="$(curl -s -m 5 "localhost:${port:-8080}/status")" || { echo "the API isn't answering"; return; }
  echo "$status" | python3 -c '
import json, sys
s = json.load(sys.stdin)
if s.get("live_run"): print("a live run (" + s["live_run"] + ") is going")
elif s.get("review"): print("a review (" + s["review"] + ") is running")
' 2>/dev/null || echo "can't read /status"
}

smoke() {
  if [ -f scripts/smoke.sh ]; then
    timeout 600 bash scripts/smoke.sh
  else
    timeout 600 "$VENV/bin/python" -m pytest -q -x tests/test_api.py
  fi
}

restart_api() {
  tmux kill-session -t =api 2>/dev/null
  local port="$(env_value API_PORT)"
  for _ in $(seq 1 20); do curl -s -m 1 -o /dev/null "localhost:${port:-8080}/status" || break; sleep 0.5; done
  bash scripts/start_api.sh
}

check() {
  [ "$(env_value AUTO_UPDATE)" = "1" ] || return 0
  git fetch -q origin main 2>>"$LOG" || { log "SKIP  git fetch failed"; return 0; }
  local old new why
  old="$(git rev-parse HEAD)"
  new="$(git rev-parse origin/main)"
  [ "$old" = "$new" ] && return 0
  [ "$(cat "$SKIP" 2>/dev/null)" = "$new" ] && return 0
  if ! git merge-base --is-ancestor HEAD origin/main; then
    log "SKIP  HEAD ${old:0:7} isn't behind origin/main ${new:0:7} (commits made here?); not updating"
    return 0
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    log "SKIP  edited tracked files in $APP_DIR; not updating"
    return 0
  fi
  why="$(busy)"
  if [ -n "$why" ]; then
    log "WAIT  origin/main is at ${new:0:7} but $why"
    return 0
  fi

  log "PULL  ${old:0:7} -> ${new:0:7}"
  git pull -q --ff-only origin main >>"$LOG" 2>&1 || { log "FAIL  git pull --ff-only; staying on ${old:0:7}"; return 0; }
  if ! git diff --quiet "$old" HEAD -- requirements.txt; then
    log "PIP   requirements.txt changed"
    if ! "$VENV/bin/pip" install -q -r requirements.txt >>"$LOG" 2>&1; then
      log "FAIL  pip install; back to ${old:0:7}"
      git reset -q --keep "$old" && echo "$new" > "$SKIP"
      return 0
    fi
  fi
  if smoke >>"$LOG" 2>&1; then
    log "PASS  smoke at ${new:0:7}; restarting api"
    restart_api >>"$LOG" 2>&1 && log "DONE  api restarted on ${new:0:7}" || log "FAIL  api restart; see ~/caliper-api.log"
  else
    # the old process is still serving; the checkout goes back so a later restart doesn't pick up the bad code
    log "FAIL  smoke at ${new:0:7} (lines above); back to ${old:0:7}, api not restarted"
    git reset -q --keep "$old" && echo "$new" > "$SKIP"
  fi
}

if [ "$1" = "--once" ]; then
  check
  exit 0
fi
log "START auto-update every ${INTERVAL} s (AUTO_UPDATE=$(env_value AUTO_UPDATE))"
while true; do
  check
  sleep "$INTERVAL"
done
