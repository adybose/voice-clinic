---
name: dograh-agents
description: Use when creating or editing the Dograh phone agent (clinic-inbound workflow), its HTTP tools that call the Clinic API, or the Twilio wiring, for tasks M2, M3 and M7.
---

# Dograh agents

Dograh runs locally (`bash scripts/start-dograh.sh`, UI http://localhost:3010, API http://localhost:8000). Claude Code reaches it through the `dograh` MCP server: inspect agents, search docs, fetch node schemas, create workflows, save drafts. Publishing a draft and assigning it to a phone number happen in the Dograh UI: ask the user (`[HUMAN]`).

## Facts from the docs (29 Nov 2026)
- HTTP tools: name, description, full URL (with http:// or https://), method, headers, parameters (name, type, description, required). JSON body by default. The agent receives `status_code` and parsed body as `data`; `status` is "success" below 400.
- Templates use `{{double_braces}}`: `{{field}}` in prompts, `{{initial_context.field}}` / `{{gathered_context.field}}` in webhook payloads; `{{initial_context.workflow_run_id}}` gives the run ID.
- Test-call context variables include `caller_number` and `called_number`; the production inbound variable name is not documented. Confirm it through the MCP (node schemas, docs search) before relying on it, and record it in `specs/design.md`.
- Workflows can be created from a JSON definition and fetched as JSON (Get Agent). Keep `dograh/workflows/clinic-inbound.json` in sync after every change.
- Twilio inbound webhook: `https://<dograh public url>/api/v1/telephony/inbound/run` (POST). The public URL is the quick tunnel and changes on restart: run `scripts/update-twilio-webhook.sh`. Do not set `PUBLIC_BASE_URL`.

## Clinic tools (Clinic API, from inside Docker)
Base `http://host.docker.internal:8100/api/tools/`: `lookup_patient`, `check_red_flags`, `book_appointment`, `get_prescription`, `ask_doctor`. Keep responses short and speakable: include a ready-to-say `say` field in the caller's language next to the structured data.

## Agent rules
- Model config `clinic-hindi` (Sarvam STT/TTS, `gemini-3.6-flash`).
- Short sentences, respectful form, no English words, one question at a time, filler line before tool calls.
- Red-flag check always runs before booking; emergency ends the call with advice to go to the nearest emergency or call 108.
- No diagnosis or advice; post-visit answers only from `get_prescription`.
