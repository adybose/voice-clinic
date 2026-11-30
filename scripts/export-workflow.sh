#!/usr/bin/env bash
# Exports a Dograh agent as JSON (Dograh's own format) into dograh/workflows/<name>.api.json.
# Usage: bash scripts/export-workflow.sh <workflow_id> <name>
#   e.g. bash scripts/export-workflow.sh 5 clinic-inbound
# Test context variable values (e.g. caller_number) are redacted: they can hold real phone numbers.
# Needs DOGRAH_API_URL and DOGRAH_API_KEY in .env. The editable source of each agent
# is dograh/workflows/<name>.ts (SDK code saved through the Dograh MCP).
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -eq 2 ] || { echo "Usage: $0 <workflow_id> <name>"; exit 1; }
set -a; source .env; set +a
out="dograh/workflows/$2.api.json"
curl -sf --max-time 15 -H "X-API-Key: ${DOGRAH_API_KEY:?DOGRAH_API_KEY is empty}" \
  "${DOGRAH_API_URL:-http://localhost:8000}/api/v1/workflow/fetch/$1" \
  | jq '{id, name, status, workflow_definition, workflow_configurations,
        template_context_variables: ((.template_context_variables // {}) | with_entries(.value = "<set in Dograh UI>"))}' > "$out.tmp"
mv "$out.tmp" "$out"
echo "Wrote $out ($(jq '.workflow_definition.nodes | length' "$out") nodes, $(jq '.workflow_definition.edges | length' "$out") edges)"
