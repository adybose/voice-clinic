#!/usr/bin/env bash
# Exposes Dograh's API (localhost:8000) on your static ngrok domain for Twilio. Runs in the foreground.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
DOMAIN="${NGROK_DOMAIN#https://}"; DOMAIN="${DOMAIN%/}"
[ -n "$DOMAIN" ] || { echo "NGROK_DOMAIN is empty in .env"; exit 1; }
echo "Public URL: https://$DOMAIN  ->  http://localhost:8000"
echo "Twilio voice webhook: https://$DOMAIN/api/v1/telephony/inbound/run (POST)"
exec ngrok http --url="$DOMAIN" 8000
