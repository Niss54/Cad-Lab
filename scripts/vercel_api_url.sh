#!/usr/bin/env bash
# points the Vercel site at the API's public URL (VITE_API_URL is baked in at build time, and a cloudflared quick
# tunnel gets a new URL on every start), then rebuilds production so the site uses it
# usage (on the laptop, where the vercel CLI is logged in): bash scripts/vercel_api_url.sh https://<name>.trycloudflare.com
set -e
# Git Bash on Windows would turn "/v10/..." into a Windows path
export MSYS_NO_PATHCONV=1
URL="${1%/}"
SCOPE="${VERCEL_SCOPE:-shikhar35sisodia35-6207s-projects}"
PROJECT="${VERCEL_PROJECT:-caliper}"
if ! [[ "$URL" =~ ^https://[A-Za-z0-9.-]+$ ]]; then
  echo "usage: bash scripts/vercel_api_url.sh https://<host>   (the URL bash scripts/tunnel.sh start printed)"
  exit 2
fi
if curl -s -m 10 "$URL/status" | grep -q '"machine"'; then
  echo "PASS  $URL/status answers"
else
  echo "WARN  $URL/status doesn't answer right now; setting it anyway"
fi

# the body goes in on stdin: a temp file's /tmp path means nothing to vercel on Windows
printf '{"key":"VITE_API_URL","value":"%s","type":"plain","target":["production","preview"]}' "$URL"   | vercel api "/v10/projects/$PROJECT/env?upsert=true" -X POST --input - --scope "$SCOPE" --silent
echo "PASS  VITE_API_URL=$URL for production and preview"

# the newest production deployment that is live (not a skipped or failed one), rebuilt with the new value
latest="$(vercel api "/v6/deployments?projectId=$PROJECT&target=production&state=READY&limit=1" --raw --scope "$SCOPE" \
  | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{const d=JSON.parse(s).deployments||[];process.stdout.write(d[0]?.uid||"")})')"
if [ -z "$latest" ]; then
  echo "NOTE  no production deployment yet: the next push to main builds with this URL"
  exit 0
fi
vercel redeploy "$latest" --target production --scope "$SCOPE"
echo "PASS  production rebuilt with the new API URL"
