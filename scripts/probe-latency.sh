#!/usr/bin/env bash
# Times translation options for the live interpreter. 3 runs each; prints every run and the median.
# Usage: bash scripts/probe-latency.sh [lang-code] [model]   (defaults: hi-IN, $GEMINI_MODEL)
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
CODE="${1:-hi-IN}"
[ -n "${2:-}" ] && GEMINI_MODEL="$2"
case "$CODE" in hi-IN) LANG_NAME=Hindi ;; od-IN) LANG_NAME=Odia ;; kn-IN) LANG_NAME=Kannada ;; bn-IN) LANG_NAME=Bengali ;; *) LANG_NAME="$CODE" ;; esac
SRC="Take one tablet after dinner for five days. If you feel dizzy, stop the medicine and come back to the hospital."
PROMPT="Translate into simple, spoken $LANG_NAME for a patient with little schooling. Reply with the translation only: $SRC"
OUT=/tmp/vc_lat.json

median() { sort -n | awk '{a[NR]=$1} END{print a[int((NR+1)/2)]}'; }

run_gemini() { # $1 model, $2 thinking JSON ('' for none)
  local body
  if [ -n "$2" ]; then body=$(jq -n --arg t "$PROMPT" --argjson c "$2" '{contents:[{parts:[{text:$t}]}], generationConfig:{thinkingConfig:$c}}')
  else body=$(jq -n --arg t "$PROMPT" '{contents:[{parts:[{text:$t}]}]}'); fi
  curl -s --connect-timeout 10 --max-time 40 -o $OUT -w '%{http_code} %{time_total}' \
    "https://generativelanguage.googleapis.com/v1beta/models/$1:generateContent" \
    -H "x-goog-api-key: $GEMINI_API_KEY" -H "Content-Type: application/json" -d "$body"
}
run_sarvam() { # $1 mode
  jq -n --arg i "$SRC" --arg t "$CODE" --arg m "$1" '{input:$i, source_language_code:"en-IN", target_language_code:$t, mode:$m}' \
  | curl -s --connect-timeout 10 --max-time 40 -o $OUT -w '%{http_code} %{time_total}' https://api.sarvam.ai/translate \
      -H "api-subscription-key: $SARVAM_API_KEY" -H "Content-Type: application/json" -d @-
}
reply() { jq -r '(.translated_text // .candidates[0].content.parts[0].text // ("ERROR: " + (.error.message // "no response")))' $OUT 2>/dev/null | tr '\n' ' ' | cut -c1-110; }

try() { # label, then the command and its args
  local label=$1; shift; local times="" last=""
  for i in 1 2 3; do
    read -r code secs < <("$@"); ms=$(awk -v s="$secs" 'BEGIN{printf "%d", s*1000}')
    times="$times $ms"; last="$code"
    [ "$code" = 200 ] || break
  done
  med=$(echo $times | tr ' ' '\n' | median)
  printf "%-44s HTTP %s  runs(ms):%-20s median %5s ms\n    %s\n" "$label" "$last" "$times" "$med" "$(reply)"
}

echo "Language: $LANG_NAME ($CODE)"
try "Sarvam translate (formal)"            run_sarvam formal
try "Sarvam translate (modern-colloquial)" run_sarvam modern-colloquial
try "$GEMINI_MODEL default"                run_gemini "$GEMINI_MODEL" ''
try "$GEMINI_MODEL thinkingLevel=minimal"  run_gemini "$GEMINI_MODEL" '{"thinkingLevel":"minimal"}'
try "$GEMINI_MODEL thinkingLevel=low"      run_gemini "$GEMINI_MODEL" '{"thinkingLevel":"low"}'
try "$GEMINI_MODEL thinkingBudget=0"       run_gemini "$GEMINI_MODEL" '{"thinkingBudget":0}'
for m in gemini-3.5-flash-lite gemini-3.1-flash-lite; do
  try "$m thinkingLevel=minimal"           run_gemini "$m" '{"thinkingLevel":"minimal"}'
done
rm -f $OUT
