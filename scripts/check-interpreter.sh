#!/usr/bin/env bash
# End-to-end interpreter check without a human: starts a second Clinic API on port 8199
# with a temporary copy of the database, connects over WebRTC like the doctor app, speaks
# an English question and a Hindi answer, and prints each turn with its timings.
# Your running API and data/clinic.db are not touched. Uses Sarvam + Gemini (a few calls).
# Usage: bash scripts/check-interpreter.sh [appointment_id] [doctor_email]
#        (defaults: appointment 1 and its doctor; password = DOCTOR_DEMO_PASSWORD)
set -euo pipefail
cd "$(dirname "$0")/../clinic-api"
APPT="${1:-1}"
EMAIL="${2:-$(sqlite3 ../data/clinic.db "select d.email from appointments a join slots s on s.id=a.slot_id join doctors d on d.id=s.doctor_id where a.id=$APPT")}"
[ -n "$EMAIL" ] || { echo "Appointment $APPT not found"; exit 1; }
PASSWORD="$(uv run python -c 'from clinic_api.config import get_settings; print(get_settings().doctor_demo_password)')"
tmp=$(mktemp -d)
cp ../data/clinic.db "$tmp/clinic.db"
CLINIC_DB_PATH="$tmp/clinic.db" AUDIO_DIR="$tmp/audio" uv run uvicorn clinic_api.main:app --port 8199 >"$tmp/api.log" 2>&1 &
api=$!
cleanup() { pkill -f "uvicorn clinic_api.main:app --port 8199" 2>/dev/null || true; kill $api 2>/dev/null || true; rm -rf "$tmp"; }
trap cleanup EXIT
for _ in $(seq 30); do curl -s -o /dev/null http://127.0.0.1:8199/api/health && break; sleep 1; done
uv run python -m clinic_api.interpreter.e2e_check http://127.0.0.1:8199 "$EMAIL" "$PASSWORD" "$APPT" 2>&1 | grep -vE "DEBUG|INFO|Warning|warn\(" || { echo "--- API log (errors):"; grep -iE "error|exception" "$tmp/api.log" | head -20; exit 1; }
