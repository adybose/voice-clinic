#!/usr/bin/env bash
# Tries each general-purpose Flash model with a short Hindi translation and prints status and latency.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
models=$(curl -s --connect-timeout 10 --max-time 30 "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200" \
  -H "x-goog-api-key: ${GEMINI_API_KEY:-}" | jq -r '.models[]?.name' | sed 's#models/##' \
  | grep -i flash | grep -viE 'lite|tts|image|audio|live|omni|latest')
printf "%-26s %-8s %-8s %s\n" MODEL STATUS SECONDS REPLY
for m in $models; do
  t0=$(python3 -c 'import time;print(time.time())')
  code=$(curl -s --connect-timeout 10 --max-time 30 -o /tmp/vc_probe.json -w '%{http_code}' \
    "https://generativelanguage.googleapis.com/v1beta/models/$m:generateContent" \
    -H "x-goog-api-key: ${GEMINI_API_KEY:-}" -H "Content-Type: application/json" \
    -d '{"contents":[{"parts":[{"text":"Translate into simple spoken Hindi, reply with the translation only: Take one tablet before breakfast for five days."}]}]}')
  t1=$(python3 -c 'import time;print(time.time())')
  secs=$(python3 -c "print(f'{$t1-$t0:.1f}')")
  if [ "$code" = 200 ]; then reply=$(jq -r '.candidates[0].content.parts[0].text' /tmp/vc_probe.json | head -1 | cut -c1-60)
  else reply=$(jq -r '.error.message // "no response"' /tmp/vc_probe.json 2>/dev/null | cut -c1-60); fi
  printf "%-26s %-8s %-8s %s\n" "$m" "$code" "$secs" "$reply"
done
rm -f /tmp/vc_probe.json
