# Voice Clinic Interpreter

Voice-first OPD booking, in-room doctor-patient interpretation and prescription read-back for migrant workers.

- `clinic-api/` FastAPI + SQLite + Pipecat interpreter
- `doctor-app/` React + Vite PWA
- `infra/dograh/` Dograh (phone agents) compose files
- `dograh/workflows/` exported Dograh agents
- `specs/` design, setup runbook, requirements, tasks

Setup: follow `specs/setup-runbook.md`. Mac tools and Python env: `scripts/setup-mac.sh`. Dograh: `scripts/start-dograh.sh`.
