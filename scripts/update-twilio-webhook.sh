#!/usr/bin/env bash
# Points the Twilio number's incoming-call webhook at Dograh's current tunnel URL.
# Run after every Dograh restart (the quick-tunnel URL changes each time).
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
host=$(curl -s --max-time 5 http://localhost:2000/quicktunnel | sed -n 's/.*"hostname":"\([^"]*\)".*/\1/p')
[ -n "$host" ] || host=$(cd infra/dograh && docker compose logs cloudflared 2>/dev/null | grep -oE '[a-z0-9-]+\.trycloudflare\.com' | tail -1)
[ -n "$host" ] || { echo "Tunnel URL not found. Is Dograh running?"; exit 1; }
hook="https://$host/api/v1/telephony/inbound/run"
api="https://api.twilio.com/2010-04-01/Accounts/$TWILIO_ACCOUNT_SID"
sid=$(curl -s --max-time 15 -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
  "$api/IncomingPhoneNumbers.json?PhoneNumber=${TWILIO_PHONE_NUMBER//+/%2B}" | jq -r '.incoming_phone_numbers[0].sid // empty')
[ -n "$sid" ] || { echo "Number $TWILIO_PHONE_NUMBER not found on the Twilio account"; exit 1; }
now=$(curl -s --max-time 15 -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" "$api/IncomingPhoneNumbers/$sid.json" | jq -r .voice_url)
if [ "$now" = "$hook" ]; then echo "Already up to date: $hook"; exit 0; fi
curl -s --max-time 15 -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" -X POST "$api/IncomingPhoneNumbers/$sid.json" \
  --data-urlencode "VoiceUrl=$hook" --data-urlencode "VoiceMethod=POST" | jq -r '"Updated \(.phone_number) voice webhook -> \(.voice_url)"'
echo "(was: $now)"
