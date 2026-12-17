#!/usr/bin/env bash
# puts the Caliper Voice keys into the API's .env without printing them (input is hidden, only the last 4 characters show)
# usage, from a terminal of your own (not pasted into a chat):
#   ssh -t asus@169.233.72.176 'bash ~/caliper-api/scripts/voice_env.sh'         ask for every value
#   ssh -t asus@169.233.72.176 'bash ~/caliper-api/scripts/voice_env.sh --show'  what's set, masked
# press Enter at a prompt to keep the value that's already there
set -u
ENV_FILE="${ENV_FILE:-$HOME/caliper-api/.env}"
NAMES=(ELEVENLABS_API_KEY ELEVENLABS_VOICE_ID ELEVENLABS_AGENT_ID ELEVENLABS_PHONE_NUMBER_ID
  TWILIO_ACCOUNT_SID TWILIO_AUTH_TOKEN TWILIO_FROM_NUMBER CALIPER_NOTIFY_PHONE)

current() {
  [ -f "$ENV_FILE" ] || return 0
  grep -m1 "^$1=" "$ENV_FILE" | cut -d= -f2-
}

masked() {
  local v
  v=$(current "$1")
  if [ -z "$v" ]; then echo "(not set)"; else echo "...${v: -4}"; fi
}

set_line() {
  # rewrites the file without the old line, then adds the new one; printf is a shell builtin, so the value
  # never shows up in the process list
  local name=$1 value=$2 tmp
  tmp=$(mktemp "$ENV_FILE.XXXXXX") || exit 1
  chmod 600 "$tmp"
  [ -f "$ENV_FILE" ] && grep -v "^$name=" "$ENV_FILE" > "$tmp"
  printf '%s=%s\n' "$name" "$value" >> "$tmp"
  mv "$tmp" "$ENV_FILE"
}

if [ "${1:-}" = "--show" ]; then
  for name in "${NAMES[@]}"; do printf '%-27s %s\n' "$name" "$(masked "$name")"; done
  exit 0
fi
if [ -n "${1:-}" ]; then
  echo "usage: bash scripts/voice_env.sh [--show]"
  exit 2
fi

echo "Writing to $ENV_FILE (Enter keeps the current value)"
for name in "${NAMES[@]}"; do
  read -r -s -p "$name [$(masked "$name")]: " value
  echo
  # pasted values sometimes carry spaces or a Windows line ending
  value=$(printf '%s' "$value" | tr -d '[:space:]')
  if [ -n "$value" ]; then
    set_line "$name" "$value"
    echo "  saved ...${value: -4}"
  fi
done
chmod 600 "$ENV_FILE"
echo "Done. Restart the API (only when /status shows no live_run and no review) to use them."
