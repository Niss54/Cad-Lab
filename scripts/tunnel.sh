#!/usr/bin/env bash
# the public HTTPS tunnel to the API, in tmux session "tunnel": ngrok on NGROK_DOMAIN when that is set up,
# else a cloudflared quick tunnel (no account; its *.trycloudflare.com URL changes on every start)
# usage: bash scripts/tunnel.sh start|stop|status
APP_DIR="${APP_DIR:-$HOME/caliper-api}"
BIN="${TUNNEL_BIN:-$HOME/bin}"
LOG="$APP_DIR/artifacts/tunnel.log"
URL_FILE="$APP_DIR/artifacts/tunnel_url.txt"
cd "$APP_DIR" 2>/dev/null || { echo "FAIL  $APP_DIR not found"; exit 1; }
mkdir -p artifacts

# one value from .env, without printing it
env_value() { grep -s "^$1=" .env | tail -n 1 | cut -d= -f2- | tr -d '\r' | sed -e 's/^["'\'']//' -e 's/["'\'']$//'; }

PORT="$(env_value API_PORT)"
PORT="${PORT:-8080}"
NGROK_DOMAIN="$(env_value NGROK_DOMAIN)"

ngrok_ready() {
  [ -n "$NGROK_DOMAIN" ] && [ -x "$BIN/ngrok" ] && "$BIN/ngrok" config check >/dev/null 2>&1 \
    && grep -qs "authtoken" "$HOME/.config/ngrok/ngrok.yml"
}

# what /status says through the tunnel, in one line; fails if it doesn't answer
probe() {
  curl -s -m 8 "$1/status" | python3 -c '
import json, sys
s = json.load(sys.stdin)
print("host=%s machine=%s call_allowed=%s live_run=%s review=%s" % tuple(s.get(k) for k in ("host", "machine", "call_allowed", "live_run", "review")))
' 2>/dev/null
}

start() {
  echo "NOTE  anyone who opens the site can start a run. The API starts one run per visitor"
  echo "      every 30 s and 20 an hour, and does one job at a time."
  if tmux has-session -t =tunnel 2>/dev/null; then
    echo "tmux session 'tunnel' is already running"
    status
    exit $?
  fi
  if ! curl -s -m 3 -o /dev/null "localhost:$PORT/status"; then
    echo "FAIL  the API isn't answering on :$PORT (bash scripts/start_api.sh)"
    exit 1
  fi
  : > "$LOG"
  if ngrok_ready; then
    tmux new -d -s tunnel "exec '$BIN/ngrok' http --domain='$NGROK_DOMAIN' $PORT --log stdout --log-format logfmt >> '$LOG' 2>&1"
    echo "https://$NGROK_DOMAIN" > "$URL_FILE"
  else
    [ -x "$BIN/cloudflared" ] || { echo "FAIL  no $BIN/cloudflared and no ngrok setup"; exit 1; }
    # no-autoupdate: the binary stays the one whose checksum was checked
    tmux new -d -s tunnel "exec '$BIN/cloudflared' tunnel --no-autoupdate --url http://127.0.0.1:$PORT >> '$LOG' 2>&1"
    rm -f "$URL_FILE"
    for _ in $(seq 1 40); do
      url="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG" | head -n 1)"
      [ -n "$url" ] && break
      tmux has-session -t =tunnel 2>/dev/null || { echo "FAIL  cloudflared exited:"; tail -n 15 "$LOG"; exit 1; }
      sleep 1
    done
    [ -n "$url" ] || { echo "FAIL  no tunnel URL after 40 s:"; tail -n 15 "$LOG"; exit 1; }
    echo "$url" > "$URL_FILE"
    # the name only answers once cloudflared has registered the tunnel
    for _ in $(seq 1 30); do grep -q "Registered tunnel connection" "$LOG" && break; sleep 1; done
    echo "NOTE  a quick tunnel gets a new URL on every start. If it changed, point the Vercel site at it:"
    echo "      bash scripts/vercel_api_url.sh $url   (on the laptop, where the vercel CLI is logged in)"
  fi
  # a new public name can take a while to resolve
  for _ in $(seq 1 60); do
    line="$(probe "$(cat "$URL_FILE")")" && { echo "PASS  tunnel up: $(cat "$URL_FILE")  ($line)"; exit 0; }
    sleep 2
  done
  echo "FAIL  $(cat "$URL_FILE") doesn't answer /status yet (tmux attach -t tunnel, log: $LOG)"
  exit 1
}

stop() {
  tmux kill-session -t =tunnel 2>/dev/null && echo "stopped tmux session 'tunnel'" || echo "no tmux session 'tunnel'"
  # anything left over from an earlier start, ours only
  pkill -u "$USER" -f "$BIN/cloudflared tunnel" 2>/dev/null
  pkill -u "$USER" -f "$BIN/ngrok http" 2>/dev/null
  rm -f "$URL_FILE"
  if pgrep -u "$USER" -f "$BIN/(cloudflared|ngrok)" >/dev/null; then
    echo "FAIL  a tunnel process is still running: pgrep -af '$BIN/(cloudflared|ngrok)'"
    exit 1
  fi
  echo "PASS  the tunnel is off: the API is reachable only on the local network again"
}

status() {
  if ! tmux has-session -t =tunnel 2>/dev/null; then
    echo "OFF   no tmux session 'tunnel'"
    return 1
  fi
  url="$(cat "$URL_FILE" 2>/dev/null)"
  [ -n "$url" ] || { echo "FAIL  tunnel session running but no URL in $URL_FILE (log: $LOG)"; return 1; }
  if line="$(probe "$url")"; then
    echo "PASS  $url answers  ($line)"
  else
    echo "FAIL  $url doesn't answer /status (log: $LOG)"
    return 1
  fi
}

case "$1" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *) echo "usage: bash scripts/tunnel.sh start|stop|status"; exit 2 ;;
esac
