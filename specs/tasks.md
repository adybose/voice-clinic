# Voice Clinic: tasks

Work top to bottom. For each task: implement, run its **Check**, tick the box, commit (no Claude attribution). `[HUMAN]` = stop and ask the user. Requirement IDs refer to `specs/requirements.md`.

## M0 Setup (done by the user)
- [x] Tools, accounts, `.env`, Dograh running, Sarvam + Gemini providers in Dograh, Twilio number reaching Dograh, Dograh MCP connected.
- [ ] [HUMAN] Apply for an Indian number (Exotel, Vobiz or Plivo) for the judges' inbound demo calls.

## M1 Clinic API foundation
- [x] **T1.1 Project skeleton.** `clinic_api` package: `main.py` (FastAPI app, CORS for the doctor app), `config.py` (settings from root `.env`), `db.py` (SQLite via SQLModel or SQLAlchemy), `GET /api/health`. **Check:** `uv run pytest -q` passes a health test; server starts on 8100.
- [x] **T1.2 Data model.** Tables from `specs/design.md` (patients, doctors, slots, appointments, sessions, turns, prescriptions, visit_summaries, doctor_questions, event_log) with created/updated timestamps. **Check:** tests create and read each table.
- [x] **T1.3 Seed and reset.** 7 doctors, one per department plus a second General Medicine doctor (General Medicine/English, General Medicine/Kannada, Paediatrics, Gynaecology, Orthopaedics/Kannada, Dermatology, ENT), 6 departments, 15-minute slots 09:00–13:00 for today and the next 2 days (Asia/Kolkata); `python -m clinic_api.seed` and `POST /api/admin/reset` (also deletes stored audio). **Check:** after reset, slot count = 7 doctors × 16 × 3 days (336).
- [x] **T1.4 AI clients.** `ai/gemini.py` (JSON-mode call, thinking level, retry once on 503/429/timeout then fallback model), `ai/sarvam.py` (translate, TTS to WAV/MP3 file, STT for files), `ai/glossary.py` (medical terms per language), `ai/lang.py` (script detection). **Check:** unit tests with mocked HTTP; one opt-in live test marked `@pytest.mark.live` (skipped by default).

## M2 Booking agent
- [x] **T2.1 Dograh tool endpoints** under `/api/tools/`: `lookup_patient`, `check_red_flags`, `book_appointment`, `get_prescription`, `ask_doctor`. Red flags = keyword lists (en/hi/od) OR a Gemini JSON classification; any hit = emergency. Department mapping via Gemini JSON with the fixed enum, default General Medicine. `book_appointment` picks the earliest open slot, assigns a token, stores complaint original + English, logs, and triggers SMS (T3.2). FR-B3..B6. **Check:** pytest covers emergency, normal booking, repeat caller, no slots.
- [x] **T2.2 Confirm Dograh specifics via MCP:** caller-number variable name, how HTTP tools pass parameters and read responses, how a workflow branches on a tool result, export format. Record findings in `specs/design.md` → Implementation decisions. **Check:** findings written.
- [x] **T2.3 Build `clinic-inbound` workflow via the Dograh MCP** (draft): greeting + notice in Hindi, language follow, lookup_patient branch (known patient with prescription → post-visit path, built in M7; else booking), complaint + up to 4 follow-ups, check_red_flags (emergency → advice + end), book_appointment, read-back, end. Tools point at `http://host.docker.internal:8100/api/tools/...`. Model config `clinic-hindi`. Export to `dograh/workflows/clinic-inbound.json`. FR-B1..B6.
- [x] **T2.4 [HUMAN]** Publish the draft in the Dograh UI and assign `clinic-inbound` to the phone number. Test by browser call in Hindi and Odia, including one red-flag complaint. **Check:** appointment rows created; emergency call creates no booking.

## M3 Phone line and SMS
- [x] **T3.1 [HUMAN]** Restart check: after `start-dograh.sh`, run `scripts/update-twilio-webhook.sh`; place a real call (inbound if possible, otherwise an outbound test call to the user's verified mobile).
- [x] **T3.2 SMS.** `notify/sms.py` sends through Twilio REST in the patient's script; on failure logs the full text to `event_log` (kind `sms`). FR-B7. **Check:** test with mocked Twilio for success and failure paths.

## M4 Doctor app shell
- [x] **T4.1 Scaffold** Vite + React + TypeScript PWA in `doctor-app/`: proxy `/api` to 8100, `server.allowedHosts` for `*.trycloudflare.com`, manifest, large touch targets, works on a tablet. **Check:** `npm run build` passes.
- [x] **T4.2 Screens:** pick doctor → today's appointments (token, name, age, language, translated complaint) → appointment detail with session controls, prescription form and event log panel (shows SMS fallback text). FR-C1, C2. **Check:** component tests with mocked API; manual check against seeded data.
- [x] **T4.3 HTTPS for the tablet:** `scripts/start-doctor-tunnel.sh` runs `cloudflared tunnel --url http://localhost:5173` and prints the URL. **Check [HUMAN]:** the tablet opens the app on the same Wi-Fi.

## M5 Hands-free interpreter
- [x] **T5.1 Session API:** `POST /api/appointments/{id}/sessions` (kind consultation|prescription, WebRTC offer → answer), `POST /api/sessions/{id}/stop`. One pipeline per session.
- [x] **T5.2 Pipeline:** SmallWebRTC transport → echo gate → Silero VAD (~0.8 s) → Sarvam STT (auto language) → turn router → translator → Sarvam TTS (listener language) → output; per-turn timings; RTVI events to the client. FR-C3..C10. **Check:** unit tests for the turn router (alternation, language override, unsure → repeat prompt, no answering) and the translator prompt/JSON parsing.
- [x] **T5.3 Client:** one Start/Stop button, status line, live two-language transcript with speaker labels and unsure markers, latency badge per turn. **Check [HUMAN]:** a real Hindi ↔ English conversation; turns show total latency ≤ 2.5 s for Hindi in most turns.
- [x] **T5.4 Latency tuning:** stream translation into TTS sentence by sentence; measure; record results in `specs/design.md`. Optional switch `INTERPRETER_MODE=gemini_live` to try a Gemini Live model; keep only if it beats the cascade and never answers on its own.

## M6 Prescription
- [x] **T6.1 Form + save:** `PUT /api/appointments/{id}/prescription` with items (medicine, dose, timing, food relation, duration), advice, follow-up date. FR-P1.
- [x] **T6.2 Explanation session** reuses M5 with kind `prescription`. FR-P2.
- [x] **T6.3 End visit:** `POST /api/appointments/{id}/end` builds the plain-words patient-language prescription (Gemini, glossary, respectful form), its audio (Sarvam TTS), an English back-translation for the doctor, and the visit summary in both languages; the doctor confirms before finishing. FR-P3. **Check:** tests with mocked AI; manual check of the Hindi text. *Done 30 Nov 2026: the user ran write → explain → end → confirm live; the Hindi patient text reads well; the ~20 s End-visit wait is accepted for the demo.*

## M7 Post-visit calls
- [x] **T7.1** Complete the `clinic-inbound` post-visit branch: greet by name, menu (hear prescription, ask a question, book), `get_prescription` read-back, `ask_doctor` logging; answer only from saved data. Export the workflow JSON again. FR-V1..V3. *Done 30 Nov 2026: Clinic API tools + drafts v4 of workflows 5 and 4 (publish in the Dograh UI, then re-run the export).* 
- [x] **T7.2** Doctor inbox for post-visit questions in the doctor app. **Check [HUMAN]:** call again after a finished visit and hear the prescription in Hindi. *Done 30 Nov 2026: the user called back, heard the prescription, and the question reached the inbox.*
- [ ] **T7.3 Doctor reply by call and SMS (added by the user):** reply in English in the inbox → review the patient-language text and back-translation → Confirm → the clinic-reply agent calls the patient with it; SMS after the call (or at once if not answered or failed); no second call. FR-V4. **Check [HUMAN]:** set the agents' model configs and the UUIDs in `.env`, reply from the app, hear the call, get the SMS.

## M8 Demo hardening
- [ ] **T8.1** `scripts/dev.sh` starts the Clinic API and doctor app; README with setup, run, reset and the demo script from `specs/requirements.md`.
- [ ] **T8.2** Event log view and per-turn latency summary in the doctor app.
- [ ] **T8.3 [HUMAN]** Full rehearsal of the demo script twice, including both fallbacks (browser test call, doctor app on the Mac). Run `scripts/probe-latency.sh hi-IN` and `od-IN` the day before.
