#!/usr/bin/env bash
# Prints the public URL of Dograh's built-in Cloudflare quick tunnel and the Twilio webhook to use.
# The URL changes every time Dograh restarts.
set -euo pipefail
url=$(curl -s --max-time 5 http://localhost:2000/quicktunnel | sed -n 's/.*"hostname":"\([^"]*\)".*/\1/p')
if [ -z "$url" ]; then
  url=$(cd "$(dirname "$0")/../infra/dograh" && docker compose logs cloudflared 2>/dev/null | grep -oE '[a-z0-9-]+\.trycloudflare\.com' | tail -1)
fi
[ -n "$url" ] || { echo "Tunnel URL not found. Is Dograh running (scripts/start-dograh.sh)?"; exit 1; }
echo "Dograh public URL:    https://$url"
echo "Twilio voice webhook: https://$url/api/v1/telephony/inbound/run  (HTTP POST)"
