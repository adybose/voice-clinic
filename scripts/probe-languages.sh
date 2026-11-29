#!/usr/bin/env bash
# Compares Gemini and Sarvam on one medical instruction per language, with a Sarvam back-translation of Gemini's output.
# Usage: bash scripts/probe-languages.sh [model]   (default: $GEMINI_MODEL)
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
MODEL="${1:-$GEMINI_MODEL}"
SRC="Take one tablet after dinner for five days. If you feel dizzy, stop the medicine and come back to the hospital."
lang_name() { # macOS ships bash 3.2, which has no associative arrays
  case "$1" in
    hi-IN) echo Hindi ;; od-IN) echo Odia ;; bn-IN) echo Bengali ;; kn-IN) echo Kannada ;;
    ta-IN) echo Tamil ;; te-IN) echo Telugu ;; mr-IN) echo Marathi ;; *) echo "$1" ;;
  esac
}

gemini() { # $1 = language name
  jq -n --arg t "Translate into simple, spoken $1 for a patient with little schooling. Reply with the translation only, in $1 script: $SRC" \
    '{contents:[{parts:[{text:$t}]}]}' \
  | curl -s --connect-timeout 10 --max-time 30 "https://generativelanguage.googleapis.com/v1beta/models/$MODEL:generateContent" \
      -H "x-goog-api-key: $GEMINI_API_KEY" -H "Content-Type: application/json" -d @- \
  | jq -r '.candidates[0].content.parts[0].text // ("ERROR: " + (.error.message // "no response"))' | tr '\n' ' '
}
sarvam() { # $1 text, $2 source code, $3 target code
  jq -n --arg i "$1" --arg s "$2" --arg t "$3" '{input:$i, source_language_code:$s, target_language_code:$t}' \
  | curl -s --connect-timeout 10 --max-time 30 https://api.sarvam.ai/translate \
      -H "api-subscription-key: $SARVAM_API_KEY" -H "Content-Type: application/json" -d @- \
  | jq -r '.translated_text // ("ERROR: " + (.error.message // "no response"))' | tr '\n' ' '
}

echo "Source: $SRC"
echo "Gemini model: $MODEL"
for code in hi-IN od-IN bn-IN kn-IN ta-IN te-IN mr-IN; do
  n=$(lang_name "$code")
  t0=$(date +%s); g=$(gemini "$n"); t1=$(date +%s)
  echo; echo "== $n ($code)  Gemini $((t1-t0))s"
  echo "  Gemini : $g"
  echo "  Sarvam : $(sarvam "$SRC" en-IN "$code")"
  echo "  Gemini back to English (via Sarvam): $(sarvam "$g" "$code" en-IN)"
done
