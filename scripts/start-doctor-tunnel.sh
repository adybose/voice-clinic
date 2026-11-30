#!/usr/bin/env bash
# Gives the doctor app an HTTPS address (needed for the microphone on a tablet or phone)
# through a Cloudflare quick tunnel to the Vite dev server on localhost:5173.
# Start the app first (cd doctor-app && npm run dev), then run this; Ctrl-C stops the tunnel.
# The address changes on every run. The app calls the API through the Vite proxy, so no
# CORS change is needed; DOCTOR_APP_PUBLIC_URL in .env is optional.
set -euo pipefail
command -v cloudflared >/dev/null || { echo "cloudflared is not installed (brew install cloudflared)"; exit 1; }
curl -s -o /dev/null --max-time 3 http://localhost:5173/ || {
  echo "Nothing on http://localhost:5173. Start the doctor app first: cd doctor-app && npm run dev"; exit 1; }

log=$(mktemp -t doctor-tunnel)
trap 'kill "$pid" 2>/dev/null || true; rm -f "$log"' EXIT INT TERM
cloudflared tunnel --no-autoupdate --url http://localhost:5173 >"$log" 2>&1 &
pid=$!

url=""
for _ in $(seq 60); do
  url=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$log" | head -1 || true)
  [ -n "$url" ] && break
  kill -0 "$pid" 2>/dev/null || { echo "cloudflared exited:"; cat "$log"; exit 1; }
  sleep 1
done
[ -n "$url" ] || { echo "No tunnel address after 60 s:"; tail -20 "$log"; exit 1; }

echo
echo "  Doctor app: $url"
echo "  Open it on the tablet (any network). Ctrl-C to stop."
echo
wait "$pid"
