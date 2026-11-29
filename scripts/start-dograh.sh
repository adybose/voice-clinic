#!/usr/bin/env bash
# Starts Dograh from infra/dograh (runbook step 4a). First run writes infra/dograh/.env.
set -euo pipefail
cd "$(dirname "$0")/../infra/dograh"
if [ -z "$(docker compose ps -q api 2>/dev/null)" ]; then
for p in 55432 56379 8000 3010 9000 2000; do
  if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $p is already in use on this Mac; Dograh needs it. Stop that service and re-run."; exit 1
  fi
done
fi
echo "Dograh runs in the foreground in this terminal (logs stream here). Leave it open; use a new terminal for other steps."
echo "When it is up: UI http://localhost:3010   API http://localhost:8000"
ENABLE_TELEMETRY=false ./start_docker.sh
