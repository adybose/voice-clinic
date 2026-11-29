# Voice Clinic

Voice-first clinic assistant for migrant workers in Indian cities. Patients use only a phone number, by voice, in their own language (Hindi, Odia; Bhojpuri via Hindi). Doctors (English, Kannada) use a web app with a hands-free in-room interpreter.

Read before any work: `specs/requirements.md`, `specs/design.md` (its "Implementation decisions" section overrides older text), `specs/tasks.md`. Skills in `.claude/skills/` cover Pipecat, Dograh and the Sarvam + Gemini calls.

## Layout
- `clinic-api/` Python 3.12, uv project: FastAPI + SQLite, Dograh tool endpoints, Pipecat interpreter. Code in `clinic-api/src/clinic_api/`, tests in `clinic-api/tests/`.
- `doctor-app/` React + Vite + TypeScript PWA.
- `infra/dograh/` Dograh docker compose (do not edit `docker-compose.yaml`; local changes go in `docker-compose.override.yaml`).
- `dograh/workflows/` exported Dograh agent definitions (JSON), kept in sync with what is in Dograh.
- `scripts/` setup and run scripts. `specs/` requirements, design, tasks.

## Ports (local Mac)
Clinic API 8100 · doctor app 5173 · Dograh UI 3010 · Dograh API 8000 · Dograh Postgres 55432 · Redis 56379 · MinIO 9000 · Dograh tunnel metrics 2000.
Dograh containers reach the Clinic API at `http://host.docker.internal:8100`.

## Commands
- API: `cd clinic-api && uv run uvicorn clinic_api.main:app --port 8100 --reload`
- API tests: `cd clinic-api && uv run pytest -q`
- Seed / reset demo data: `cd clinic-api && uv run python -m clinic_api.seed` (also `POST /api/admin/reset`)
- Doctor app: `cd doctor-app && npm run dev` · tests `npm test` · build `npm run build`
- Dograh: `bash scripts/start-dograh.sh` (foreground). After any Dograh restart: `bash scripts/update-twilio-webhook.sh`.
- Key and model checks: `bash scripts/check-keys.sh`, `bash scripts/probe-latency.sh [lang] [model]`.

## Configuration
All settings come from the root `.env` (see `.env.example`), loaded with python-dotenv from the repo root. Never hard-code keys, numbers, model names or URLs.

## Rules
- Never read, print or commit `.env` or `infra/dograh/.env`. Add new settings to `.env.example` with a comment and tell the user to fill them.
- Commits: small, one per task, conventional style (`feat(api): ...`). No `Co-Authored-By` or any Claude attribution lines in commit messages or PR descriptions.
- Medical safety: the system never diagnoses or advises. The interpreter only relays. Prescription content comes only from what the doctor wrote. Post-visit answers come only from the saved prescription; anything else goes to the doctor inbox. Emergency red flags always win over booking.
- Patient-facing language: simple spoken words, respectful form (आप / ଆପଣ), no English words, consistent glossary terms.
- Phone calls: inbound is the main path. Place outbound test calls only to numbers the user has given you.
- Before relying on a Pipecat, Dograh or Sarvam API, check it against the installed version or the official docs; library APIs move. Note any deviation from the design in `specs/design.md` under "Implementation decisions".
- Steps marked `[HUMAN]` in `specs/tasks.md` need the user (UI clicks, keys, phone calls). Stop and ask; do not work around them.
- After each task: run its checks, tick it in `specs/tasks.md`, commit.
