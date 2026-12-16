#!/usr/bin/env bash
# before recording the live demo: checks the GX10 and prints each check, then GO or NO-GO
# usage, on the GX10: bash scripts/preflight.sh   (exit code 0 = GO)
# it only reads: it never starts, stops or restarts anything
APP_DIR="${APP_DIR:-$HOME/caliper-api}"
VENV="${VENV:-$HOME/caliper-venv}"
cd "$APP_DIR" 2>/dev/null || { echo "NO-GO: $APP_DIR not found"; exit 1; }

# the same settings the API and llama-server use
env_value() { grep -s "^$1=" .env | tail -1 | cut -d= -f2- | tr -d '\r'; }
LLM="${LLM_URL:-$(env_value LLM_URL)}"
LLM="${LLM:-http://127.0.0.1:8001}"
LLM="${LLM%/}"
LLM="${LLM%/v1}"
PORT="$(env_value API_PORT)"
PORT="${PORT:-8080}"

fails=0
ok() { printf '  OK    %s\n' "$1"; }
# something to say out loud that doesn't stop the demo
warn() { printf '  WARN  %s\n' "$1"; }
bad() { printf '  FAIL  %s\n' "$1"; fails=$((fails + 1)); }

echo "Caliper preflight ($APP_DIR)"

# 1. Qwen answers and nothing else is using it
if slots=$(curl -sf -m 5 "$LLM/slots"); then
  busy=$(printf '%s' "$slots" | python3 -c 'import json, sys; s = json.load(sys.stdin); print(sum(x["is_processing"] for x in s), len(s))' 2>/dev/null)
  if [ -z "$busy" ]; then
    bad "llama-server at $LLM answered /slots, but not with a slot list"
  else
    set -- $busy
    if [ "$1" = 0 ]; then
      ok "llama-server answers at $LLM, 0 of $2 slots busy"
    else
      bad "llama-server has $1 of $2 slots busy: another job is using Qwen"
    fi
  fi
else
  bad "llama-server doesn't answer at $LLM (start it: bash scripts/start_qwen.sh)"
fi

# 2. no eval jobs competing for Qwen and the CPU (the session has been called both)
evals=$(tmux ls -F '#S' 2>/dev/null | grep -E '^evals?$' | tr '\n' ' ')
if [ -z "$evals" ]; then
  ok "no eval tmux session running"
else
  bad "tmux session running: ${evals% } (evals share Qwen's slots and the CPU; ask its owner to stop it)"
fi

# 3. the device twin: measured, estimated (a warning) or still the placeholder (twins/accuracy.py decides)
IFS=$'\t' read -r accuracy name <<<"$(python3 -m twins.accuracy twins/library/zenscreen.json 2>/dev/null)"
if [ -z "$name" ]; then
  bad "twins/library/zenscreen.json is missing or unreadable"
elif [ "$accuracy" = placeholder ]; then
  bad "the ZenScreen twin is still a placeholder: \"$name\" (run scripts/set_twin.py with the measurements)"
elif [ "$accuracy" = estimated ]; then
  # the demo can run, but nothing made from it may be called measured
  warn "twin: spec size, USB-C estimated ($name)"
else
  ok "ZenScreen twin is measured: $name"
fi

# 4. the API answers, is live (not replay) and isn't in the middle of a run
if ! curl -sf -m 5 -o /dev/null "localhost:$PORT/twins"; then
  bad "the API doesn't answer on :$PORT (start it: bash scripts/start_api.sh)"
elif ! status=$(curl -sf -m 5 "localhost:$PORT/status"); then
  bad "the API answers on :$PORT but has no /status: it's running old code (restart it: tmux kill-session -t api; bash scripts/start_api.sh)"
else
  read -r running mode demo <<<"$(printf '%s' "$status" | python3 -c 'import json, sys
s = json.load(sys.stdin)
d = s["demo"]
print(s["live_run"] or "-", "replay" if s["replay"] else "live",
      "%d designers, %d iterations, %g s budget" % (d["n"], d["max_iters"], d["budget_s"]))')"
  if [ "$running" != "-" ]; then
    bad "a live run is in progress on :$PORT ($running); wait for it to finish"
  elif [ "$mode" = "replay" ]; then
    bad "the API is in replay mode (REPLAY=true in .env); recording needs it live"
  else
    ok "the API answers on :$PORT, live, no run in progress ($demo)"
  fi
fi

# 5. the tests pass on this checkout
echo "  ...   running the tests (about a minute)"
if out=$("$VENV/bin/python" -m pytest -q 2>&1); then
  ok "tests: $(printf '%s' "$out" | tail -1)"
else
  bad "tests: $(printf '%s' "$out" | tail -1)"
fi

echo
if [ "$fails" -eq 0 ]; then
  echo "GO"
  exit 0
fi
echo "NO-GO ($fails check(s) failed)"
exit 1
