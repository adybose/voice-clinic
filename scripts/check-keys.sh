#!/usr/bin/env bash
# Checks the keys in .env against each service. Never prints the keys themselves.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
pass() { printf "\033[0;32m  PASS\033[0m %s\n" "$*"; }
fail() { printf "\033[0;31m  FAIL\033[0m %s\n" "$*"; }

echo "Sarvam"
code=$(curl -s --connect-timeout 10 --max-time 30 -o /tmp/vc_sarvam.json -w '%{http_code}' https://api.sarvam.ai/translate \
  -H "api-subscription-key: ${SARVAM_API_KEY:-}" -H "Content-Type: application/json" \
  -d '{"input":"Take one tablet before breakfast.","source_language_code":"en-IN","target_language_code":"hi-IN"}')
[ "$code" = 200 ] && pass "translate -> $(jq -r '.translated_text // empty' /tmp/vc_sarvam.json)" || fail "HTTP $code $(head -c 200 /tmp/vc_sarvam.json)"

echo "Gemini"
echo "  Flash models available to your key:"
curl -s --connect-timeout 10 --max-time 30 "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200" -H "x-goog-api-key: ${GEMINI_API_KEY:-}" \
  | jq -r '.models[]?.name' | sed 's#models/##' | grep -i flash | sed 's/^/    /'
gemini_try() {
  curl -s --connect-timeout 10 --max-time 30 -o /tmp/vc_gemini.json -w '%{http_code}' \
    "https://generativelanguage.googleapis.com/v1beta/models/$1:generateContent" \
    -H "x-goog-api-key: ${GEMINI_API_KEY:-}" -H "Content-Type: application/json" \
    -d '{"contents":[{"parts":[{"text":"Translate into simple spoken Hindi: Take one tablet before breakfast for five days."}]}]}'
}
for m in ${GEMINI_MODEL:-} ${GEMINI_FALLBACK_MODEL:-}; do
  code=000
  for attempt in 1 2 3; do
    printf "  trying %s (attempt %s)... " "$m" "$attempt"
    t0=$(date +%s); code=$(gemini_try "$m"); t1=$(date +%s)
    [ "$code" = 000 ] && echo "timed out after $((t1-t0))s" || echo "HTTP $code in $((t1-t0))s"
    [ "$code" = 503 ] || [ "$code" = 000 ] || break; sleep 3
  done
  [ "$code" = 200 ] && pass "$m -> $(jq -r '.candidates[0].content.parts[0].text' /tmp/vc_gemini.json | head -2)" || fail "$m HTTP $code $(jq -r '.error.message // empty' /tmp/vc_gemini.json 2>/dev/null | head -c 160)"
done
[ -n "${GEMINI_MODEL:-}" ] || fail "GEMINI_MODEL is empty: pick one of the Flash models listed above"

echo "Twilio"
code=$(curl -s --connect-timeout 10 --max-time 30 -o /tmp/vc_twilio.json -w '%{http_code}' -u "${TWILIO_ACCOUNT_SID:-}:${TWILIO_AUTH_TOKEN:-}" \
  "https://api.twilio.com/2010-04-01/Accounts/${TWILIO_ACCOUNT_SID:-x}.json")
[ "$code" = 200 ] && pass "account status: $(jq -r .status /tmp/vc_twilio.json), type: $(jq -r .type /tmp/vc_twilio.json)" || fail "HTTP $code"
code=$(curl -s --connect-timeout 10 --max-time 30 -o /tmp/vc_twnum.json -w '%{http_code}' -u "${TWILIO_ACCOUNT_SID:-}:${TWILIO_AUTH_TOKEN:-}" \
  "https://api.twilio.com/2010-04-01/Accounts/${TWILIO_ACCOUNT_SID:-x}/IncomingPhoneNumbers.json?PhoneNumber=${TWILIO_PHONE_NUMBER//+/%2B}")
n=$(jq -r '.incoming_phone_numbers | length' /tmp/vc_twnum.json 2>/dev/null || echo 0)
[ "$code" = 200 ] && [ "$n" -ge 1 ] && pass "number $TWILIO_PHONE_NUMBER is on this account (voice: $(jq -r '.incoming_phone_numbers[0].capabilities.voice' /tmp/vc_twnum.json), sms: $(jq -r '.incoming_phone_numbers[0].capabilities.sms' /tmp/vc_twnum.json))" || fail "number ${TWILIO_PHONE_NUMBER:-<empty>} not found on the account"

echo "ngrok"
ngrok config check >/dev/null 2>&1 && pass "authtoken configured" || fail "run: ngrok config add-authtoken <token>"
[ -n "${NGROK_DOMAIN:-}" ] && pass "NGROK_DOMAIN set" || fail "NGROK_DOMAIN is empty"
rm -f /tmp/vc_*.json
