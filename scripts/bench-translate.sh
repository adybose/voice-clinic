#!/usr/bin/env bash
# Translation latency benchmark on your recorded interpreter turns (read-only DB access).
# Usage: bash scripts/bench-translate.sh [turns=20] [repeats=2]   (~5 calls per turn per run)
set -euo pipefail
cd "$(dirname "$0")/../clinic-api"
uv run python -m clinic_api.interpreter.bench "${1:-20}" "${2:-2}" 2>&1 | grep -vE "DEBUG|INFO"
