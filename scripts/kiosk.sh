#!/usr/bin/env bash
# opens Caliper full screen in the GX10's own browser, on its own screen (the demo kiosk)
# usage, on the GX10 (over ssh is fine):
#   bash scripts/kiosk.sh            open http://localhost:8080 full screen on the desktop
#   bash scripts/kiosk.sh --dry-run  print what it would run; opens nothing
#   bash scripts/kiosk.sh stop       close the kiosk window (only that one)
# kiosk mode ignores Esc and F11: close it with "stop", or Alt+F4 at the GX10's keyboard
# localhost on purpose: browsers only give the microphone (Caliper Voice) to https or localhost pages
URL="${URL:-http://localhost:8080}"
# a profile of its own, so the kiosk never touches anyone's normal browser window;
# snap Firefox can only see its own folder (not /tmp or hidden folders), so it lives there
FIREFOX_PROFILE="$HOME/snap/firefox/common/caliper-kiosk"
CHROME_PROFILE="$HOME/.cache/caliper-kiosk-chromium"
LOG="$HOME/caliper-kiosk.log"
mode="${1:-start}"

if [ "$mode" = "stop" ]; then
  # only processes started with the kiosk's own profile
  if pkill -f -- "$FIREFOX_PROFILE|$CHROME_PROFILE"; then
    echo "closed the kiosk"
  else
    echo "no kiosk window was open"
  fi
  exit 0
fi
if [ "$mode" != "start" ] && [ "$mode" != "--dry-run" ]; then
  echo "usage: bash scripts/kiosk.sh [--dry-run | stop]"
  exit 2
fi

# the logged-in desktop's own settings, read from its gnome-shell, so it works over ssh
session_env=()
pid=$(pgrep -u "$(id -u)" -x gnome-shell | head -1)
if [ -n "$pid" ]; then
  while IFS= read -r line; do
    session_env+=("$line")
  done < <(tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(DISPLAY|XAUTHORITY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=')
fi
if ! printf '%s\n' "${session_env[@]}" | grep -q '^DISPLAY='; then
  # no gnome-shell: fall back to the display `who` shows for this user
  display=$(who | grep -o '(:[0-9.]*)' | head -1 | tr -d '()')
  if [ -z "$display" ]; then
    echo "No desktop session found for $(whoami): log in on the GX10's screen first."
    exit 1
  fi
  session_env+=("DISPLAY=$display" "XDG_RUNTIME_DIR=/run/user/$(id -u)")
fi

# the first browser installed, Chromium-family first (its --app kiosk has no browser chrome at all)
cmd=()
for b in chromium chromium-browser google-chrome google-chrome-stable; do
  if command -v "$b" >/dev/null; then
    cmd=("$b" --kiosk "--app=$URL" "--user-data-dir=$CHROME_PROFILE" --no-first-run --noerrdialogs
      --disable-session-crashed-bubble --disable-infobars --password-store=basic)
    break
  fi
done
if [ ${#cmd[@]} -eq 0 ] && command -v firefox >/dev/null; then
  cmd=(firefox --kiosk --new-instance --profile "$FIREFOX_PROFILE" "$URL")
fi
if [ ${#cmd[@]} -eq 0 ]; then
  echo "No browser found (looked for chromium, chromium-browser, google-chrome, firefox)."
  exit 1
fi

echo "desktop: ${session_env[*]}"
echo "would run: env ${session_env[*]} ${cmd[*]}"
if [ "$mode" = "--dry-run" ]; then
  exit 0
fi

if pgrep -f -- "$FIREFOX_PROFILE|$CHROME_PROFILE" >/dev/null; then
  echo "The kiosk is already open (close it: bash scripts/kiosk.sh stop)"
  exit 0
fi
if ! curl -s -m 3 -o /dev/null "$URL/twins"; then
  echo "Caliper doesn't answer at $URL yet: start it first (bash scripts/start_api.sh)"
  exit 1
fi

if [ "${cmd[0]}" = "firefox" ]; then
  # skip the welcome pages, default-browser and crash-restore prompts on a fresh profile
  mkdir -p "$FIREFOX_PROFILE"
  cat > "$FIREFOX_PROFILE/user.js" <<'EOF'
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification", true);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("browser.translations.automaticallyPopup", false);
EOF
fi

# detached from this shell, so closing the ssh session leaves the kiosk up
env "${session_env[@]}" setsid nohup "${cmd[@]}" >>"$LOG" 2>&1 < /dev/null &
echo "Kiosk opening on the GX10's screen (close it: bash scripts/kiosk.sh stop; log: $LOG)"
# voice requests need a mic; narration and the phone call work without one
if command -v arecord >/dev/null && ! arecord -l 2>/dev/null | grep -q '^card'; then
  echo "No microphone on this machine: plug in a USB mic or headset for spoken requests (the first time, allow it on screen)."
fi
