# Voice Clinic Interpreter — Prototype Requirements & System Design

Nov 29, 2026 · @Aditya B

## Summary

The prototype must prove one end-to-end visit in under 5 minutes: a Hindi or Odia speaker books by phone, consults a doctor who speaks English or Kannada, hears his prescription in his own language, and can call back later. Phone calls run on Dograh (local) with Sarvam speech and Gemini Flash; the consultation and prescription run in a doctor web app backed by our own Clinic API.

**Demo storyline (what judges see)**

1. A judge calls the number and says *"3 दिन से पेट में दर्द है, बुखार भी है"*. The agent asks age, duration and medicines, books the earliest General Medicine slot, reads back token and time, and an SMS arrives.
2. The doctor's app shows the appointment with the complaint already in English.
3. The doctor taps **Start** once and asks "What is the problem?". The patient hears it in Hindi and answers in Hindi; the doctor hears English. They talk back and forth hands-free, with a live two-language transcript, until the doctor taps **Stop**.
4. The doctor types the prescription into a short form, taps **Start** again and explains it aloud. The patient hears the explanation in Hindi and asks a follow-up; the doctor hears it in English and answers. The doctor taps **Stop** and ends the visit.
5. The judge calls the number again. The agent recognises the caller and replays the prescription in Hindi.

## Users and languages

The prototype supports two patient languages and two doctor languages, all available in Sarvam's speech and translation APIs. Bhojpuri speakers are served through Hindi for now.

| User | Touchpoint | Languages in prototype | Device |
| --- | --- | --- | --- |
| Patient (migrant worker) | Phone number, in-room audio from the doctor's device, SMS | Hindi (hi-IN), Odia (od-IN) | Any phone, no data needed |
| Doctor | Doctor web app (PWA) | English (en-IN), Kannada (kn-IN) | Phone or tablet browser |
| Clinic admin | Seed data only: doctors, departments, slots | English | Laptop |

## Functional requirements

There are 23 requirements across four stages. IDs are stable so specs and tasks can refer to them.

**Booking (phone call, Dograh agent)**

- **FR-B1** Answer inbound calls with a short greeting and a recording/data-use notice in Hindi, then detect the caller's language from his first sentence and continue in it.
- **FR-B2** Capture the chief complaint in the caller's words, then ask at most four follow-ups: name, age, since when, current medicines.
- **FR-B3** Check every complaint against an emergency red-flag list (chest pain, breathlessness, unconsciousness, heavy bleeding, seizure, bleeding in pregnancy). On a match, tell him to go to the nearest emergency or call 108, log it, and do not book.
- **FR-B4** Map the complaint to one department from a fixed list (General Medicine, Paediatrics, Gynaecology, Orthopaedics, Dermatology, ENT). Default to General Medicine when unsure.
- **FR-B5** Book the earliest open slot in that department, create or update the patient record keyed by caller phone, and read back doctor name, date, time and token number.
- **FR-B6** Store the complaint in the original language and as an English translation on the appointment.
- **FR-B7** After the call, send an SMS with token, time, doctor and hospital in the patient's language and script.

**Consultation (doctor web app, in the room)**

- **FR-C1** The doctor sees today's appointments with token, patient name, age, language and the translated complaint.
- **FR-C2** Starting a session fixes the language pair: doctor language from the doctor's profile, patient language from the booking (doctor can override).
- **FR-C3** One button runs a hands-free interpreter session: **Start** opens the microphone, **Stop** ends the session. There are no per-turn button presses.
- **FR-C4** Turn-taking is automatic. The system detects the end of each utterance from a short silence, translates it, speaks it in the other person's language, then listens for the next speaker.
- **FR-C5** The first speaker in every session is the doctor; after that, speakers are assumed to alternate. The language detected in each utterance confirms or corrects the role, so a doctor speaking twice in a row is still treated as the doctor.
- **FR-C6** The microphone input is ignored while translated audio is playing, so the device never translates its own voice.
- **FR-C7** A live transcript shows every turn in both languages with its speaker, plus a status line: listening to doctor, translating, speaking to patient, listening to patient.
- **FR-C8** Medical terms are translated using a glossary and plain words ("BP ki dawai", not a drug class name).
- **FR-C9** When the transcript is unclear or the translation is uncertain, the system asks that same speaker to repeat, in their language, instead of guessing, and marks the turn.
- **FR-C10** The interpreter never answers, adds or advises. It only relays what was said.

**Prescription**

- **FR-P1** After **Stop**, the doctor writes the prescription in a form: medicine, dose, timing, food relation, duration, plus advice and follow-up date. The written prescription is the record.
- **FR-P2** Tapping **Start** again opens an explanation session with the same hands-free turn-taking: the doctor explains, the patient hears it in his language, and his questions come back in the doctor's language, until **Stop**.
- **FR-P3** Ending the visit saves both transcripts and generates a plain-words version of the written prescription in the patient's language, with audio, plus a short visit summary in both languages. The doctor sees the patient-language text with an English back-translation before ending.

**Post-visit (phone call)**

- **FR-V1** When a known caller rings, the agent greets him by name and offers: hear prescription again, ask a question, or book a new visit.
- **FR-V2** "Hear prescription" plays the latest confirmed prescription in his language.
- **FR-V3** Questions are answered only from the saved prescription and summary. Anything else is logged as a question for the doctor, shown in the doctor app's inbox.

## Non-functional requirements

Safety and a reliable demo matter more than scale for this prototype.

| Area | Requirement |
| --- | --- |
| Latency, phone agent | Reply starts within about 1.2 s of the caller finishing; filler line ("ek second…") before any tool call |
| Latency, interpreter turn | Translated audio starts within 2.5 s of the speaker finishing, including about 0.8 s of silence that marks the end of a turn |
| Safety | No diagnosis or medical advice anywhere; red-flag check on every booking; prescription content comes only from what the doctor wrote; post-visit answers only from the saved prescription |
| Privacy | Recording/data-use notice at call start (DPDP); minimal fields (name, age, phone, language, complaint); all data local in SQLite; audio files deleted on reset |
| Reliability | Every phone flow also runs through Dograh's in-browser test call, so the demo never depends on a carrier |
| Observability | Every call, turn and tool call logged with timestamps, original text, translation and latency |
| Cost | Roughly ₹2–2.5 per call minute on the chosen stack; stay inside Sarvam's free credit during development |

## Out of scope

These stay out of the prototype and move to later phases.

| Item | Phase |
| --- | --- |
| WhatsApp voice-note summary, WhatsApp chat and calls | Phase 2 |
| Outbound dose-reminder calls | Phase 2 (needs TRAI 160-series and DLT for real use) |
| Native Bhojpuri speech model | Phase 3 |
| Real hospital, HMIS or ABDM/ABHA integration | Phase 3 |
| Doctor login and multi-hospital setup | Phase 2 (prototype: pick doctor from a list) |
| Payments, lab reports, referrals | Not planned |

## System architecture

There are two paths into one Clinic API: phone calls go through Twilio and Dograh, and the in-room consultation goes through the doctor app. Both use the same Sarvam and Gemini services.

```
Phone path:   Patient phone <-> Twilio <-> Dograh (local) <-> AI services (Sarvam STT, Gemini Flash, Sarvam TTS)
                               ^ SMS          | webhook tools
                               |              v
In-room path: Doctor + patient <-> Doctor app (PWA) <-> Clinic API (FastAPI + SQLite + Pipecat interpreter) <-> AI services
```

Dograh never stores clinic data: every lookup, booking and question goes through the Clinic API's webhook tools, and the interpreter bypasses Dograh entirely.

**How each stage flows**

1. **Booking:** Twilio streams call audio to Dograh. Dograh runs Sarvam STT, a Gemini agent and Sarvam TTS, and calls `check_red_flags` and `book_appointment`. The Clinic API sends the SMS through Twilio.
2. **Consultation:** **Start** opens a WebRTC session from the doctor app to a Pipecat pipeline in the Clinic API. Silero VAD marks the end of each utterance; Sarvam STT transcribes it and detects its language; the turn step decides doctor or patient; Gemini translates; Sarvam TTS plays it on the device while the mic is muted. Transcript events stream back to the app until **Stop**.
3. **Prescription:** the doctor saves the written prescription, then a second session explains it the same way. Ending the visit turns the written prescription into plain words in the patient's language, with audio, and saves the summary.
4. **Post-visit:** Dograh calls `lookup_patient` with the caller's number, then `get_prescription` or `ask_doctor`.

## Key design decisions

Six decisions shape the build; each is a recommendation until you confirm it.

**D1. The consultation runs hands-free on the doctor's device with one Start/Stop button.** The doctor opens each session and always speaks first. The session then loops: listen until about 0.8 s of silence, transcribe, translate, speak the translation, listen again. Speakers are assumed to alternate (doctor, patient, doctor), and the language detected in each utterance confirms or corrects that guess. Because the two people speak different languages, the language check works as a speaker test without voice biometrics.

**D2. Dograh handles phone calls; the interpreter is a Pipecat pipeline inside the Clinic API.** Dograh is built for a caller talking to an AI agent; the consultation is two humans with the AI relaying. Pipecat, which Dograh is built on, gives the interpreter the same building blocks: browser audio over WebRTC, Silero voice-activity detection, streaming Sarvam STT and TTS, and muting the microphone while the bot speaks. One custom step in the pipeline holds the turn state and calls Gemini. Dograh still calls the Clinic API through webhook tools for bookings and lookups.

**D3. A cascaded pipeline by default, a realtime speech-to-speech model as an experiment.** The default chain is Sarvam STT with language detection, then Gemini Flash (translation, plain words, `unsure` flag, medical glossary), then Sarvam TTS. It gives exact transcripts, a log per turn, and a hard rule that the model only translates. A realtime model such as Gemini Live could cut latency, but it may reply instead of translating, and its Odia and Kannada support needs checking. Try it behind a switch in M5 and keep whichever demos better in Hindi.

**D4. Twilio is the development carrier, behind a tunnel.** Dograh runs on the Mac, so Twilio reaches it through ngrok or cloudflared. Twilio Indian numbers are restricted for domestic calls, so an Indian caller dialling a Twilio number pays international rates. Plan: build and demo on Dograh's web test call plus Twilio, and move to Vobiz, Plivo or Exotel once number KYC clears.

**D5. Department routing uses a fixed list and a red-flag gate.** The LLM picks one of six departments or General Medicine. Red flags short-circuit to emergency advice. This keeps "right specialty" from turning into diagnosis.

**D6. Python FastAPI + SQLite for the Clinic API; React + Vite PWA for the doctor app.** Python matches the Sarvam and Gemini SDKs and Dograh's Pipecat base. SQLite needs no setup and resets in one command for demos.

## Data model and API contract

The Clinic API owns all clinic data; Dograh and the doctor app only call it.

**Tables (SQLite)**

| Table | Key fields |
| --- | --- |
| patients | id, phone (unique), name, age, language |
| doctors | id, name, department, language |
| slots | id, doctor\_id, start\_at, status (open, booked) |
| appointments | id, patient\_id, slot\_id, token, complaint\_original, complaint\_en, department, status |
| sessions | id, appointment\_id, kind (consultation, prescription), doctor\_lang, patient\_lang, started\_at, ended\_at |
| turns | id, session\_id, role (doctor, patient), role\_source (alternation, language\_check), detected\_lang, source\_text, translated\_text, unsure, latency\_ms |
| prescriptions | id, appointment\_id, items (JSON), advice, follow\_up\_date, patient\_lang\_text, patient\_lang\_audio\_path, finalised\_at |
| visit\_summaries | id, appointment\_id, summary\_patient\_lang, summary\_en |
| doctor\_questions | id, patient\_id, appointment\_id, question\_original, question\_en, status |
| event\_log | id, kind (call, sms, tool, emergency), payload (JSON), created\_at |

**Dograh webhook tools** (Dograh to Clinic API, JSON over HTTP)

| Tool | Input | Returns |
| --- | --- | --- |
| `lookup_patient` | phone | patient, upcoming appointment, latest confirmed prescription |
| `check_red_flags` | complaint text, language | is\_emergency, reason |
| `book_appointment` | phone, name, age, language, complaint, department | doctor, date, time, token (also sends SMS) |
| `get_prescription` | phone | prescription lines in the patient's language |
| `ask_doctor` | phone, question, language | logged, confirmation text |

**Doctor app endpoints**

| Method and path | Purpose |
| --- | --- |
| `GET /api/doctors` and `GET /api/doctors/{id}/appointments?date=` | Pick doctor, list today's patients |
| `POST /api/appointments/{id}/sessions` | **Start**: opens a consultation or prescription session; takes the browser's WebRTC offer, returns the answer |
| `POST /api/sessions/{id}/stop` | **Stop**: closes the pipeline and saves the transcript |
| WebRTC data channel | Server pushes live events: status, each turn's role and two texts, repeat prompts |
| `PUT /api/appointments/{id}/prescription` | Save the written prescription |
| `POST /api/appointments/{id}/end` | Builds the patient-language prescription, its audio and the visit summary |
| `GET /api/doctor-questions` | Post-visit question inbox |
| `POST /api/admin/reset` | Reseed demo data |

## Local dev setup (Mac)

Three local services and two public tunnels. The tunnels are needed because Twilio must reach Dograh, and a phone or tablet browser only allows the microphone on HTTPS.

| Service | Local address | Public tunnel |
| --- | --- | --- |
| Dograh (docker compose) | UI on `localhost:3010` | Yes, for Twilio voice webhooks and media stream |
| Clinic API (FastAPI) | `localhost:8100`; Dograh reaches it at `host.docker.internal:8100` | Only if testing from outside the Mac |
| Doctor app (Vite PWA) | `localhost:5173` | Yes, so the tablet gets HTTPS for the mic |

**Environment keys** (one `.env` at the repo root, never committed)

- `SARVAM_API_KEY`, `GEMINI_API_KEY`
- `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`
- `CLINIC_API_BASE_URL`, `DOCTOR_APP_PUBLIC_URL`, `DOGRAH_PUBLIC_URL`
- `HOSPITAL_NAME`, `DEMO_TIMEZONE=Asia/Kolkata`

**Repo layout (proposed)**: `clinic-api/`, `doctor-app/`, `dograh/` (agent flow exports and setup notes), `specs/`, `scripts/` (seed, reset, tunnel start).

## Build order

Nine milestones, each ending in something you can demo; they become the task list for spec-driven development.

1. **M0 Accounts and keys:** Sarvam, Gemini, Twilio (upgraded from trial), ngrok or cloudflared; start Indian-number KYC in parallel.
2. **M1 Clinic API skeleton:** schema, seed data (3 doctors, 6 departments, slots for 3 days), reset script, health check.
3. **M2 Booking agent in Dograh:** flow with greeting, language detection, red-flag check, follow-ups, booking tool; tested by web call in Hindi and Odia. Covers FR-B1 to FR-B6.
4. **M3 Phone and SMS:** Twilio number routed to Dograh through the tunnel; SMS confirmation (FR-B7).
5. **M4 Doctor app shell:** pick doctor, today's list, patient card with translated complaint (FR-C1, FR-C2).
6. **M5 Hands-free interpreter:** Pipecat pipeline over WebRTC with VAD, streaming Sarvam STT and TTS, the turn step with language check, mic mute during playback, live transcript, one Start/Stop button (FR-C3 to FR-C10). Try Gemini Live behind a switch.
7. **M6 Prescription:** written form, explanation session reusing M5, end-of-visit generation (FR-P1 to FR-P3).
8. **M7 Post-visit calls:** caller recognised, replay prescription, questions to the doctor inbox (FR-V1 to FR-V3).
9. **M8 Demo hardening:** demo script, reset button, latency logging, fallback to web call.

## Risks and open decisions

| Risk | Fallback |
| --- | --- |
| Twilio Indian-number limits; callers in India dial an international number | Demo via Dograh web call; switch to Vobiz, Plivo or Exotel after KYC |
| Twilio SMS to Indian numbers may need DLT registration or get filtered | Test on day 1 with your own number; show the SMS text in the doctor app's event log |
| The device's own speaker leaks into its mic and gets translated again | Mute STT while TTS plays; browser echo cancellation; test on the actual tablet early |
| A pause mid-sentence ends the turn early, or a turn gets the wrong speaker | Tune the silence threshold (start at 0.8 s); language check corrects roles; transcript shows each turn's speaker |
| Odia speech or translation quality is weak on medical words | Demo in Hindi first; Sarvam Translate as fallback; extend the glossary |
| Interpreter turn latency over 2.5 s | Stream TTS sentence by sentence; shorter Gemini prompt; try the Gemini Live switch |
| Pipecat's Sarvam services or WebRTC transport differ from what this design assumes | Check versions in M5; fall back to a WebSocket with browser-side VAD |
| Dograh webhook tools or caller-ID variables behave differently than assumed | Check the Dograh docs and repo during M2 before wiring M7 |

**Decisions to confirm**

- [x] D1 confirmed: hands-free session with one Start/Stop button, doctor speaks first; WhatsApp out of scope
- [ ] D2: Pipecat pipeline in the Clinic API for the interpreter
- [ ] D3: Sarvam + Gemini cascade by default, Gemini Live as an experiment
- [ ] D4: Twilio for development, Indian provider for the real demo
- [ ] D6: FastAPI + SQLite and React + Vite PWA
- [ ] Demo languages: patient Hindi and Odia, doctor English and Kannada
- [ ] Hackathon prompt: the submitted 80–800 word prompt must stand alone, so it is written separately from the spec and task files used with Claude Code

## Implementation decisions (29 Nov 2026, override earlier text where they conflict)

### Telephony and tunnels
- Judges call **in** during the demo. Development uses the Twilio number (`TWILIO_PHONE_NUMBER`, a US number on a trial account: only verified numbers can call it, a trial message plays first, custom SMS text is blocked). The demo needs an Indian number (Exotel, Vobiz or Plivo, all supported by Dograh) so judges can call without international dialling. Until then: Dograh's browser test call, or an outbound call from Dograh to a verified mobile.
- Dograh's public URL is its built-in Cloudflare quick tunnel (started by `start_docker.sh`, profile `tunnel`). `PUBLIC_BASE_URL` must stay unset in `infra/dograh/.env`: setting it to an ngrok URL routes the Dograh UI's own browser requests through ngrok's warning page and breaks the UI. The quick-tunnel URL changes on every restart; `scripts/update-twilio-webhook.sh` re-points the Twilio number's voice webhook to `https://<tunnel>/api/v1/telephony/inbound/run`. ngrok is not used.
- Dograh's Postgres and Redis are on host ports 55432 and 56379 (`infra/dograh/docker-compose.override.yaml`) to avoid clashing with local services.
- One Dograh inbound workflow (`clinic-inbound`) serves the number: it first calls `lookup_patient` with the caller's number, then branches to post-visit (known patient with a finalised prescription) or booking. The caller-number variable name in Dograh must be confirmed through the Dograh MCP (node schemas, docs search) before building the branch.

### Models
| Use | Setting | Value | Measured |
| --- | --- | --- | --- |
| Live interpreter translation | `GEMINI_LIVE_MODEL`, thinking `GEMINI_LIVE_THINKING_LEVEL=minimal` | `gemini-3.6-flash` | ~1.1 s Hindi, ~1.5 s Odia |
| Live fallback | `GEMINI_LIVE_FALLBACK_MODEL` | `gemini-3.1-flash-lite` | ~1.2–1.4 s |
| Live last resort | Sarvam `POST /translate`, `mode=formal` | `mayura` | ~0.9 s, formal register |
| Non-live (prescription in plain words, summaries, department mapping) | `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` | `gemini-3.6-flash` / `gemini-3-flash-preview` | |
| Dograh phone agent LLM | set in Dograh model config `clinic-hindi` | `gemini-3.6-flash` (custom value) | |
- Rejected: `gemini-3.5-flash-lite` (inserted a Spanish word into Odia), Sarvam `modern-colloquial` mode (mixes English words), `gemini-2.5-flash` (closed to new users), `gemini-3.7/3.8-flash` (timeouts).
- Thinking is set through `generationConfig.thinkingConfig.thinkingLevel`. Keep prompts short; ask for JSON output.

### Interpreter pipeline (Pipecat in the Clinic API)
- Transport: `SmallWebRTCTransport` (`pipecat.transports.smallwebrtc.transport`), audio only; the browser client uses `@pipecat-ai/client-js` with `@pipecat-ai/small-webrtc-transport`. The Clinic API exposes the offer endpoint for a session.
- VAD: `SileroVADAnalyzer` (core dependency), stop threshold ~0.8 s.
- STT: `SarvamSTTService` (`pipecat.services.sarvam.stt`) with automatic language detection so both speakers are recognised.
- Turn router (custom `FrameProcessor`): on each final transcription decide the role. Expected role alternates starting with the doctor; the detected language (STT language code, else the Unicode script of the transcript: Devanagari = Hindi, Odia block = Odia, Kannada block = Kannada, Latin = English) overrides the expectation when it clearly matches the other party. Then call the translator and push the text to TTS in the listener's language.
- Translator: one Gemini call returning JSON `{translation, unsure, reason}` with the glossary and style rules; fallback chain from Models above. If `unsure`, speak a short "please repeat" line to the same speaker instead.
- TTS: `SarvamTTSService` (`pipecat.services.sarvam.tts`, `bulbul:v3`); switch language/voice per turn (settings update frame, or one TTS service per language behind the router). Verify the mechanism against the installed Pipecat.
- Echo guard: drop microphone audio and transcriptions between bot-started and bot-stopped speaking (a small gate processor, or Pipecat's user-mute strategies where they fit).
- Events to the app over the WebRTC data channel (RTVI server messages): status changes and each turn with role, both texts, unsure flag and latency.
- Persist every turn to `turns` with timings: stt_ms, translate_ms, tts_first_audio_ms, total_ms.

### Ports
Clinic API 8100 · doctor app 5173 · Dograh UI 3010 / API 8000 · Postgres 55432 · Redis 56379.

### Clinic API (M1, 30 Nov 2026)
- ORM: SQLModel 0.0.50 on SQLAlchemy 2.1. This SQLModel version requires timezone-aware datetimes: every datetime is stored as UTC and read back as aware UTC. Convert to `DEMO_TIMEZONE` only for display and read-back. SQLite foreign keys are switched on per connection.
- Extra table `departments` (the fixed six) beside the `Department` enum in `models.py`. The `sessions` table's model class is `InterpreterSession`, so it doesn't clash with the DB session.
- Extra columns beyond the table above: `turns.stt_ms/translate_ms/tts_first_audio_ms/total_ms`, `prescriptions.patient_lang_back_en` (FR-P3 back-translation), `appointments.status` (booked, in_consultation, completed, cancelled), `doctor_questions.status` (open, answered), and `created_at`/`updated_at` on every table (`event_log` has only `created_at`). One prescription and one visit summary per appointment.
- Seed (changed in M2 at the user's request): 7 doctors, one per department plus a second General Medicine doctor. Ananya Rao (General Medicine, en-IN), Suresh Gowda (General Medicine, kn-IN), Meera Iyer (Paediatrics), Kavita Patnaik (Gynaecology), Rahul Hegde (Orthopaedics, kn-IN), Farah Khan (Dermatology), Vikram Shetty (ENT); each has `name_hi` / `name_od` for read-back and SMS. 16 slots a day 09:00–12:45 IST, today + 2 days, including slots already past today. Reset drops and recreates every table and empties `AUDIO_DIR`.
- AI clients call the REST APIs directly with httpx (`ai/gemini.py`, `ai/sarvam.py`) instead of the `sarvamai` / `google-genai` SDKs; request shapes checked against the installed `sarvamai` 0.1.28 and `google-genai` 3.6.1. Gemini structured output uses `generationConfig.responseJsonSchema`. Retry policy: 429/5xx/timeout → one retry after 300 ms → fallback model; other errors (4xx, invalid JSON) skip straight to the fallback. Sarvam STT for files: `language_code=unknown` for auto-detect, returns `language_code` and `language_probability`. Sarvam TTS: `output_audio_codec` follows the file suffix (wav or mp3).
- Script detection (`ai/lang.py`) counts words, not letters, so code-mixed speech ("मुझे BP है") still reads as Hindi; a script needs ≥ 60% of the words.
- Live checks (`uv run pytest -m live`), 30 Nov: Gemini `gemini-3.6-flash` live JSON translation 1.85 s (first call, cold); Sarvam translate en→od 0.81 s; Sarvam TTS (bulbul, Hindi, WAV) 1.28 s; Sarvam STT (file, auto language) 0.59 s, detected `hi-IN` with probability 1.0.
- Glossary: Sarvam translate renders "tablet" in Odia as ଟାବଲେଟ୍ while the glossary uses ବଟିକା. The Odia and Kannada glossary lists need review by a native speaker.

### Dograh phone agent (M2, 30 Nov 2026; checked with the Dograh MCP and docs)
- **Caller number:** `caller_number` in the call's initial context (`called_number` = dialled number). Prompts use `{{caller_number}}`; tool presets use `{{initial_context.caller_number}}`. Web test calls have no number: set `caller_number` under the workflow's Settings → Context Variables.
- **Pre-call data fetch replaces the first `lookup_patient` tool call.** The Start Call node has `pre_call_fetch_mode: inbound` and `pre_call_fetch_url: http://host.docker.internal:8100/api/tools/pre_call`. Dograh POSTs `{event: "call_inbound", call_inbound: {agent_id, workflow_run_id, from_number, to_number}}` after connecting and before the greeting (10 s timeout; on failure the call continues without the context). The Clinic API returns `{initial_context: {hospital_name, caller_status: new|known|post_visit, caller_known, patient_name, patient_age, patient_language, upcoming_say}}`, used in prompts as `{{caller_status}}` etc. `POST /api/tools/lookup_patient` stays for the spec contract and manual checks. Measured: ~10 ms.
- **HTTP tools:** `category: http_api` with `config.method/url/parameters` (LLM-filled), `preset_parameters` (templated; `phone` ← `{{initial_context.caller_number}}`, `workflow_run_id` ← `{{initial_context.workflow_run_id}}`), `timeout_ms` (default 5000), and `messages` (spoken filler on `start`, optional `delayed` lines). The agent receives `{status, status_code, data}`, with `status = error` for ≥ 400, timeouts and connection failures. Each Clinic API tool answer carries a `say` line in the caller's language; prompts tell the agent to speak it word for word.
- **Branching:** agent-node edges have plain-language `condition`s that the LLM picks from, so tool results (e.g. `data.next == "emergency"`, `data.reason == "no_slots"`) reach the edges through the conversation. Extracted variables (`gathered_context`) are not available in later prompts, only in webhook payloads.
- **Departments are chosen server-side.** `book_appointment` takes no `department` (deviation from the tool table above). The Clinic API runs one Gemini live JSON call per complaint (`{is_emergency, reason, department, complaint_en}`) plus red-flag keyword lists (hi/od/en, script and romanised); a keyword hit cannot be overruled. Results are cached per complaint, so `check_red_flags` and `book_appointment` share the call. `book_appointment` re-checks red flags and refuses to book an emergency. Under-14 General Medicine complaints go to Paediatrics. When Gemini is down: keywords only, General Medicine, Sarvam translate for the English complaint. Measured: `check_red_flags` 1.1–1.4 s, `book_appointment` after it 0.8 s. `book_appointment` also takes `since_when` and `current_medicines` (stored as spoken, and appended in English to `complaint_en`). A caller who already has an upcoming booking **in the same department** gets it read back (`already_booked: true`) instead of a second booking; a different problem (another department) gets its own visit. Changed after the first test calls, where a repeat caller with a new problem could not book.
- **Spoken and SMS text is fixed, not generated:** read-back, emergency advice (nearest emergency / 108), no-slots and SMS lines are hand-written Hindi and Odia templates in `speech.py`, with doctor names stored in both scripts. Optional `HOSPITAL_NAME_HI` / `HOSPITAL_NAME_OD` give the hospital name in the patient's script. SMS (T3.2): the booking logs an `sms` event with status `queued` and the full patient-script text, and returns at once. A FastAPI background task then sends it with the Twilio REST client (`messages.create(to, from_=TWILIO_PHONE_NUMBER, body)`) and updates the same event to `sent` + `sid`, or to `failed` + `error` (Twilio code and message, or "Twilio is not configured"). A failed SMS never fails the booking, and the doctor app reads the text from the event (FR-B7 fallback). An `already_booked` read-back sends no second SMS.
- **Odia callers (user decision):** STT in model config `clinic-hindi` is set to automatic language detection. When the caller speaks Odia, `clinic-inbound` calls a `transfer_agent` tool to `clinic-inbound-odia`, whose model config `clinic-odia` uses the Sarvam od-IN voice. The transfer passes a labelled transcript of the conversation so far, and, with the same Sarvam STT connection, applies the destination's STT language. Greeting mode `introduce_and_continue` with a fixed Odia introduction; the handover message is empty. Each agent has its own tool set, so the spoken filler (`messages`) is in its language.
- **Creating vs drafting:** the MCP's `create_workflow` publishes version 1 at once, and `save_workflow` writes a draft. Each agent is created as a one-node starter (published, but not assigned to any number), then the full flow is saved as a draft for the user to review and publish. The model config is chosen per agent in its Settings (UI).
- **Export:** `dograh/workflows/<name>.ts` is each agent's SDK source as saved through the MCP (`get_workflow`); it is the editable, re-importable form (`save_workflow(id, source)`). `<name>.json` is a manifest: workflow id, model config, pre-call URL, tool UUIDs, URLs and filler lines. The full Dograh-format export (`GET /api/v1/workflow/fetch/{id}` with `X-API-Key`, keeping `workflow_definition`, `template_context_variables` and `workflow_configurations`) is written to `<name>.api.json` by `scripts/export-workflow.sh <id> <name>`. The user runs that script, because it reads the API key from `.env`.
- **Agents and tools (30 Nov):** `clinic-inbound` = workflow 5 and `clinic-inbound-odia` = workflow 4, each saved as draft v2 on top of a published one-node starter (v1). Tools: `check_red_flags`, `book_appointment`, `get_prescription`, `ask_doctor` (Hindi fillers), the same four with an `_odia` suffix (Odia fillers), and `transfer_to_odia_agent` (→ workflow 4). `get_prescription` / `ask_doctor` are created but not attached until M7.
- **Docker networking:** Dograh's `api` container reaches the Clinic API at `http://host.docker.internal:8100` even when uvicorn binds to 127.0.0.1 (Docker Desktop for Mac).
- **Households: one phone, many patients (30 Nov, after test calls 13–16).** Migrant families share one phone, so `patients.phone` is not unique; a person is phone + `name_key`.
  - `names.py` builds the key as a consonant skeleton that ignores script: Devanagari and Odia are romanised roughly, and vowels, `h` and `y` are dropped. Similar sounds are merged (v/w/b, sh/s, f/p, z/j, q/k) and true doubles collapse. "Aditya", "आदित्य" and "ଆଦିତ୍ୟ" all give `dt`. Matching uses the first name, so "Ruby" = "Ruby Sharma". This is a heuristic for the few people on one phone, not a general name matcher.
  - `book_appointment` requires `name` (the patient, who may not be the caller), resolves or adds that person on the phone, never renames anyone, and treats a booking as `already_booked` only for **the same patient in the same department**.
  - Read-back and SMS name the patient ("रूबी जी का नंबर लग गया है।"), and the response carries `patient_name`. Before this, the model invented whose booking it was.
  - Pre-call adds `household` ("Aditya (35), Ruby (60)"). `patient_name` / `patient_age` are filled only when one person uses the phone, and `upcoming_say` names each person.
  - `get_prescription` and `ask_doctor` take an optional `name`; without one they use the whole household (M7 refines this).
  - The schema change needs a reset (`python -m clinic_api.seed`).

### Doctor app (M4, 30 Nov 2026)
- Stack (latest at build time): React 19.3, react-router-dom 7.18, Vite 8.4, @vitejs/plugin-react 6.3, vite-plugin-pwa 2.0 (generateSW, auto-update), TypeScript 7.0 (`tsc -b` still works), Vitest 5.1 + Testing Library 16 + jsdom 31. `npm audit`: 0 vulnerabilities in runtime dependencies; 4 moderate in build-only `glob`/`minimatch` (via Workbox).
- `vite.config.ts` reads `CLINIC_API_BASE_URL` from the repo-root `.env` (`loadEnv`) and proxies `/api` to it, so the app always calls same-origin `/api/...` and needs no CORS, including through the tunnel. `server.allowedHosts: ['.trycloudflare.com']`.
- PWA icon: one SVG (`sizes: any`, maskable). No PNG set yet; add PNGs if an install prompt on the tablet needs them.
- Screens: `/` pick doctor (remembered in localStorage, with try/catch) → `/doctor/:id` day list with Today / Tomorrow / Day-after tabs → `/appointment/:id` detail. "Today" comes from the API (clinic time zone), not the tablet clock; bookings made after 12:30 land on the next day.
  - The detail has: complaint in English plus the original; since when and medicines; the language pair with a patient-language override (FR-C2); a Start button (disabled until M5); the prescription form (local state, Save disabled until T6.1); and the event log.
  - The event log shows SMS status, and for a failed SMS the error and the full text to read to the patient (FR-B7 fallback).
- API for the app (`routes/doctor.py`): `GET /api/doctors`, `GET /api/doctors/{id}/appointments?date=`, `GET /api/appointments/{id}`, `GET /api/events?appointment_id=&kind=&limit=`. The patient's phone never reaches the app in full: `phone_masked` (`••••1234`), and `phone` / `to` / `from_number` / `caller_number` are masked inside every event payload.
- Fixed in v2: Sarvam translated short Odia medicine answers literally (ଔଷଧ ଖାଇବା, "eat medicine" → "eat"). The answers are now translated by Gemini with the question as context (see Doctor app v2).

### Doctor app v2 (30 Nov 2026, after the first tablet review)
- **Landing:** a sticky top bar with the hospital name centred (`GET /api/clinic`, English `HOSPITAL_NAME`), the clinic-time-zone date and time on the right, and Provider Login (or the logged-in doctor's initials with a Profile / Logout menu). The hero is "Today's roster" (`GET /api/roster`: doctors with slots that day, hours, booked/free counts) with department filter chips, kept in `?dept=`. The DoctorPicker and the "remembered doctor" are gone.
- **Provider login:** `POST /api/auth/login {email, password}` returns an opaque token (`secrets.token_urlsafe`, 12 h) stored in the `auth_tokens` table; `GET /api/auth/me`; `POST /api/auth/logout`. Passwords are `scrypt` hashes (`scrypt$salt$hash`). Every seeded doctor gets `DOCTOR_DEMO_PASSWORD` (demo value `1234`); there is no signup. Emails use the reserved `.example` domain and mobiles are display-only demo numbers (`+91 90000 0000N`), never dialled or texted. The app keeps the token in localStorage and drops it on any 401.
- **Visibility:** `GET /api/doctors/{id}` (profile: specialty, languages, email, mobile) is public. `GET /api/doctors/{id}/appointments` is public but returns complaints and `can_open: true` only to that doctor; others see token, time, English name, age and language, with disabled rows. `GET /api/appointments/{id}` and `GET /api/events` need the owning doctor (401 / 403); `GET /api/appointments/{id}/owner` names the doctor for the login prompt without patient data.
- **English for the doctor:** `Patient.name_en`, `Appointment.since_when_en` and `current_medicines_en` come from one Gemini live JSON call at booking (`english.py`), in parallel with triage. The name is transliterated, not translated, and the two answers are translated with their questions as context. Fallbacks: Sarvam `/transliterate` and `/translate`. `complaint_en` is now the complaint alone. The appointment page shows English first, with the patient's words below, for complaint, since and medicines, and the English name with the original-script name under it.
- **Schema changes without losing data:** `db.migrate_add_columns()` (run by `init_db`) adds missing nullable columns and indexes to an existing SQLite file. `python -m clinic_api.backfill` fills doctor profiles and passwords and the English fields for existing bookings; it is idempotent.

### Interpreter (M5, 30 Nov 2026; checked against pipecat-ai 1.17)
- **Pipeline per session:** `transport.input()` → `EchoGate` → `VADProcessor(SileroVADAnalyzer(VADParams(stop_secs=INTERPRETER_VAD_STOP_SECS)))` → `SarvamHttpSTTService` → `TurnRouter` → `SarvamTTSService` → `TurnClock` → `transport.output()`. `PipelineTask` adds RTVI itself; any `RTVIServerMessageFrame` reaches the app.
  - STT is the segmented HTTP service: one REST call per VAD segment, `saaras:v4`, automatic language detection. The detected `language_code` comes back on each `TranscriptionFrame`.
  - `SARVAM_STT_MODEL=saarika:v2.5` is only for file STT; the streaming services accept `saaras:v3`/`v4`, so there is a separate optional `INTERPRETER_STT_MODEL`.
- **Signalling (deviation from the endpoint table):** `POST /api/appointments/{id}/sessions` (owning doctor, Bearer) creates the session and returns a per-session `connection_url` (`/api/sessions/{id}/offer?key=…`, random key checked with `hmac.compare_digest`). The browser transport POSTs its SDP offer there and PATCHes ICE candidates to the same URL, which Pipecat's `SmallWebRTCRequestHandler` handles. `POST /api/sessions/{id}/stop` and `GET /api/sessions/{id}/turns` need the owning doctor.
  - A new Start for the same appointment stops the previous session. The appointment becomes `in_consultation`.
  - `SessionManager` runs each `PipelineTask` with `PipelineRunner(handle_sigint=False)` and `add_workers()`, cancels it when the client disconnects, on Stop, or at shutdown.
  - `WEBRTC_ICE_SERVERS` is optional; on the same Wi-Fi, host candidates are enough.
- **Roles (FR-C5):** the doctor is expected first, then alternation. The detected language (STT code, else script) overrides when it equals one party's language (`role_source=language_check`).
- **Translation (FR-C8–C10):** one Gemini live JSON call with the glossary and a "never add, answer, advise or explain" rule. A translation not in the listener's script counts as unsure (this catches answers and wrong-language output). Sarvam formal is the fallback. Unsure or very short input → a fixed "please repeat" line in the speaker's language, and the same speaker stays expected.
- **Echo (FR-C6):** `EchoGate` drops mic audio, VAD and transcription frames from bot-started to bot-stopped speaking, plus a 300 ms tail.
- **Timings per turn** (`turns` table and `turn` / `turn_timing` messages):
  - `stt_ms`: VAD stop → transcript.
  - `translate_ms`.
  - `tts_first_audio_ms`: speak → first TTS audio.
  - `total_ms`: estimated end of speech (VAD stop − `stop_secs`) → first translated audio, i.e. including the end-of-turn silence, as in the 2.5 s budget.
- **Smoke test (30 Nov):** an aiortc client against a second API instance (copy of the DB): session created, SDP answer with an audio m-line, peer `connected`, pipeline linked in the order above, Stop clean.
- **Client (T5.3):** `@pipecat-ai/client-js` 1.18 + `@pipecat-ai/small-webrtc-transport` 1.11, `connect({webrtcRequestParams: {endpoint: connection_url}})`. The transport POSTs the offer and PATCHes ICE candidates (snake_case `pc_id`, `candidates[].sdp_mid`, `sdp_mline_index`) to the same URL. The bot's audio track plays through an `<audio>` element (`onTrackStarted`). The Pipecat client is lazy-loaded on the first Start (main bundle 285 kB, interpreter chunk 431 kB). The app shows the status line, a two-language transcript with speaker labels, an "Asked to repeat" marker, and a latency badge per turn (green ≤ 2.5 s). After Stop it reloads the stored turns with their final timings.
- **Network:** signalling goes through the Vite proxy (and the Cloudflare tunnel on the tablet). Media flows directly between the browser and the API's aiortc peer, so the tablet must be on the same Wi-Fi as the Mac unless `WEBRTC_ICE_SERVERS` adds a TURN server.
- **Fix (30 Nov): "Start" stuck on Connecting.** `WorkerRunner.add_workers()` is a coroutine; called without `await`, the runner started empty, so the browser's RTVI `client-ready` was never answered with `bot-ready`. It is now awaited. Pipecat's `SmallWebRTCRequestHandler` only logs exceptions from the start callback, so `SessionManager.offer` now records them and the offer endpoint returns HTTP 500 ("The interpreter could not start: …"). The app gives up after 20 s with the connection state instead of spinning forever.
- **End-to-end check:** `bash scripts/check-interpreter.sh [appointment]` starts a second API on port 8199 with a temporary copy of the database. It connects like the app (RTVI `client-ready` on the `chat` data channel), speaks a Sarvam-TTS English question and Hindi answer, and prints each turn, its timings and PASS/FAIL. First runs: bot-ready in 0.4–0.9 s; turns relayed both ways.

  | Turn | stt_ms | translate_ms | tts_first_audio_ms | total_ms |
  | --- | --- | --- | --- | --- |
  | English → Hindi, run 1 | 482 | 1829 | 241 | 3361 |
  | Hindi → English, run 1 | 466 | 1551 | 206 | 3039 |
  | English → Hindi, run 2 | 1017 | 1975 | 249 | 4060 |
  | Hindi → English, run 2 | 508 | 1181 | 350 | 2845 |

  `total_ms` includes the 0.8 s end-of-turn silence. Above the 2.5 s budget: translation is the largest part (T5.4).
- **No audio in the browser (fixed 30 Nov):** `@pipecat-ai/small-webrtc-transport` 1.11 calls `onTrackStarted(track)` for the remote (interpreter) audio with **no participant**; only the local mic comes with a local participant. The app now plays any audio track that isn't local, and calls `audio.play()` during the Start tap so autoplay rules can't block it.
- **Voices by speaker gender:** `Doctor.gender` (seed) and `Patient.gender` (guessed from the name by the booking's English-details Gemini call; backfilled; the doctor can switch Female/Male before Start, and the choice is saved on the patient). Each turn is spoken in the *speaker's* voice: `INTERPRETER_VOICE_FEMALE` (e.g. priya) or `INTERPRETER_VOICE_MALE` (e.g. rahul), set per turn with `TTSUpdateSettingsFrame(Settings(language, voice))`. A "please repeat" line uses the speaker's own voice. The app shows a translation when its audio starts (`turn_timing`).
- **First real conversation (session 5, 25 turns):** roles were correct, total 2.4–3.9 s. Four turns were needless "please repeat" prompts on fragments ("Okay, so", "And", "ये।") or noise ("0"), and one mishearing ("Where is your pen?" for pain) was translated literally. Changes:
  - Transcripts without letters are dropped.
  - A transcript of ≤ 2 words without a sentence end is held up to 4 s and joined to the next utterance.
  - A ≤ 2-word utterance the translator is unsure about is shown greyed "Not translated", with no prompt and no change of expected speaker.
  - The translator gets the last 4 turns as context and may return `corrected_source` for a clear speech-recognition mistake. It is stored in `turns.corrected_text` and shown with "heard: …", so the doctor still sees the raw transcript.
  - Sarvam STT gets ≤ 50 `keyterms` (symptoms, body parts, medicine words in English, Hindi and Odia; `interpreter/keyterms.py`).
- **E2E check with voices (Ruby, Odia booking):** doctor turn → Odia in voice rahul (195 audio frames played); patient turn → English in voice priya (179 frames).

  | Turn | stt_ms | translate_ms | tts_first_audio_ms | total_ms |
  | --- | --- | --- | --- | --- |
  | Doctor → Odia | 1040 | 2022 | 308 | 4179 |
  | Patient → English | 551 | 1759 | 210 | 3326 |

  Translation stays the largest part; this is T5.4.

### Interpreter latency (T5.4, 30 Nov 2026)
**Before.** Real sessions, relayed turns:

| Session | Turns | Total avg | Turns ≤ 2.5 s |
| --- | --- | --- | --- |
| 4 | 21 | 3.18 s | 3 |
| 5 | 19 | 2.74 s | 4 |
| 6 | 6 | 2.71 s | 1 |

The budget was ~0.8 s silence + ~0.55 s STT + ~1.2 s translation + ~0.21 s TTS.

**Translation benchmark** (`bash scripts/bench-translate.sh`: the user's last 20 utterances, 2 runs each):

| Option | Median | p90 |
| --- | --- | --- |
| A: gemini-3.6-flash, new connection per call, full glossary (old behaviour) | 1124 ms | 1515 ms |
| B: same with keep-alive | 1003 ms | 1346 ms |
| C: keep-alive + glossary trimmed to the terms in the utterance | 1002 ms | 1443 ms |
| D: gemini-3.1-flash-lite, keep-alive, trimmed | 911 ms | 1271 ms |
| E: Sarvam translate formal | 706 ms | 858 ms |

Decisions:
- Keep-alive: adopted. One `httpx.AsyncClient` per session, warmed with a `models/{model}` GET at pipeline start and closed when the pipeline finishes.
- Trimmed glossary: kept (shorter prompt, same speed).
- Model: stays gemini-3.6-flash. Flash-Lite is only ~90 ms faster (under the 250 ms bar) and slightly less natural.
- Sarvam: rejected for live turns. It gave a feminine first person for a male doctor (दूँगी), "गरगली करती हैं", "any other doctors?" and "टैबलेट". It stays the outage fallback only.
- The benchmark also showed Gemini defaulting to a male first person (सकता, दूँगा), so the translator now gets the speaker's gender ("The doctor speaking is a woman: …").
- **Streaming:** not done. Recorded turns are almost all one sentence (11–55 characters), so sentence-by-sentence streaming would save little for its complexity; revisit if long explanations (prescription sessions, M6) show long translate times.

**End-of-turn silence** (`scripts/check-interpreter.sh`, with an extra sentence spoken with a 0.5 s mid-sentence pause):

| VAD stop | Turn totals |
| --- | --- |
| 0.8 s | 2487, 2443, 2875, 2425 ms |
| 0.6 s | 3084 (slow first STT, 1.23 s), 2228, 2118, 2138 ms |

Translation is now 0.84–1.02 s. The paused sentence split into two complete instructions at both settings. Default: `INTERPRETER_VAD_STOP_SECS=0.6`.

**Real session 7** (VAD 0.6 s, 28 relayed turns): median total 2.51 s, 14 of 28 ≤ 2.5 s, max 3.35 s, STT avg 464 ms, translate avg 1266 ms.

The user reported a few early cut-offs, all at mid-sentence pauses ("You take this for" | "5 days.", "…complete the course and." | "Take rest."). The 0.8 s sessions split sentences too.

**Decision:** keep 0.6 s and hold *unfinished* sentences instead of lengthening the pause for every turn.
- A transcript is held when it has no sentence-ending punctuation (Sarvam punctuates finished sentences) or ends on a connector (and/to/for/the…, और/कि/के/में…, ଆଉ/କିନ୍ତୁ…).
- It is joined with the next utterance within `INTERPRETER_HOLD_SECS` (2.5 s), or relayed alone after that.
- An unfinished piece the translator is unsure about is skipped quietly, never answered with "please repeat".
- Pipecat's smart-turn model (intonation-based end of turn) was not adopted: a bigger integration with unverified Hindi/Odia support. Revisit if holding isn't enough.

**Follow-up e2e run** (after the change; network slower that run): 2567 / 2933 / 4002 / 3258 ms. STT 0.39–1.42 s and translate 1.05–1.76 s show that service variance, not the pipeline, now decides whether a turn makes 2.5 s.

**T5.4 status:** median at the target (2.51 s), so "most turns ≤ 2.5 s" is borderline.

### Prescription (M6, 30 Nov 2026)
- **T6.1:** `GET` and `PUT /api/appointments/{id}/prescription` (owning doctor only).
  - Validation: 1–10 items, each with a medicine; trimmed and length-limited fields; the follow-up date not in the past.
  - Saving clears any generated patient version, so a stale one can't be confirmed. 409 once the visit has ended.
  - Status: `draft` (saved), `ready` (patient version made, under review), `final` (confirmed).
- **T6.2:** sessions with `kind=prescription` need a saved prescription (409 otherwise). `SessionInfo.prescription_lines` (`rx.prescription_lines`, e.g. "Paracetamol 500 mg: 1 tablet, night, after food, 5 days") goes to the translator as background ("The doctor is explaining this written prescription: … for understanding only"), so names and doses come out consistently. The app has a Consultation | Explain prescription switch and keeps earlier session transcripts, labelled.
- **T6.3, in two steps** (deviation from the single `POST /end` in the task list: the doctor must review before anything is final):
  - `POST /api/appointments/{id}/end` builds the patient version (`visit.py`, `GEMINI_MODEL`, non-live) and stores it as `ready`:
    1. Plain-words prescription from **only** the saved lines, with the patient's name, the follow-up as `speech.date_phrase`, the full glossary, the respectful form and no English words. It is rejected (503) if not in the patient's script.
    2. An **independent** back-translation that sees only the patient text.
    3. A summary in both languages from the English complaint, the session transcripts (English side of each turn) and the prescription lines, with "Do not add any diagnosis, advice, warning or reassurance that the doctor did not say".
    4. Audio: Sarvam TTS in the doctor's-gender voice, split at line ends to stay under 2500 characters and joined, saved as `AUDIO_DIR/rx-{id}.wav` (removed on reset) and served owner-only at `GET /api/appointments/{id}/prescription/audio`. The app fetches it with the token as a blob.
    - A Gemini failure → 503 with nothing saved. A TTS failure → `ready` text without audio, plus a warning.
  - `POST /api/appointments/{id}/end/confirm` (status must be `ready`) sets `finalised_at` and `Appointment.status = completed`. From then on the phone line's `get_prescription` reads it.
- **Live check** (scratch DB, Aditya, 3 medicines + advice + follow-up):
  - `/end` took 20.4 s (the full Flash model with default thinking). Hindi text: one line per medicine, numbers as words, respectful form.
  - The back-translation matched the doctor's lines one for one.
  - The summary came from the real consultation transcript.
  - Audio 34.1 s; confirm → final; the phone tool found it.

### Interpreter: other-language speech (30 Nov 2026, sessions 8–10)
- **What happened:** in a Hindi visit, the patient briefly spoke **Odia** during the prescription explanation (confused by Odia text on screen). Those turns were attributed to the doctor, because Odia matched neither session language, so alternation applied, and one was translated into Hindi. Separately, Hindi words came out in Odia script (ज्वर → ଜ୍ୱର, धन्यवाद → ଧନ्यବାଦ). The cause was the Odia key-term hints sent to STT in every session (ଜ୍ୱର was one of them).
- **Role by language:** the doctor's language → doctor; the patient's → patient; **any other Indian language → patient** (`role_source="other_language"`), translated from the language actually heard to the doctor's. Replies to the patient stay in the session's patient language. A "please repeat" goes out in the language heard. The app marks such turns "Spoke Odia" and, after two in a row, suggests switching "Patient speaks". We do not force STT back into the booked language: that would garble genuine Odia, and Odia-script output of Hindi words still translated correctly.
- **Key terms per session:** English, Hindi and Odia lists; only the session's doctor and patient languages are sent (`keyterms_for`).
- **Fillers** (hmm, umm, हम्म, हूँ, …) are dropped like noise. Short answers (yes, हाँ, ହଁ) are kept.
- **Holding:** a held cut-off sentence is never joined with speech in another language (another speaker); it is relayed on its own first. A question or exclamation is always a finished sentence ("…help you with?").
- **`turns.skipped`** is stored and returned with the saved turns, so the reloaded transcript shows "Not translated", not "Asked to repeat". Saved turns also carry `source_lang` (the language heard).
- **Known limit:** a lone one-word reply (a doctor's "ya" heard as हाँ/ହଁ) carries too little signal to tell who spoke; it goes to that language's side.

### Interpreter: who opens, and spoke vs guessed languages (30 Nov 2026, sessions 11–12)
- **The doctor opens every session:** the first utterance is the doctor's whatever its language (`role_source="first_turn"`). In session 11 the doctor's "Haan, so Aditya ji" came back as Hindi and went to the patient.
- **Addressing the patient by name** with an honorific ("Aditya ji", "आदित्य जी", "Mr. Aditya", "Aditya babu") is the doctor (`role_source="name"`), using `names.name_key` against the patient's booked and English names.
- **More scripts:** Bengali, Gujarati, Gurmukhi, Tamil, Telugu and Malayalam are detected and normalised. Any Indian language other than the doctor's counts as the patient's side and is translated from that language. Replies and repeat requests go out in the heard language only if we have a voice and lines for it (hi/od/kn/en); otherwise in the session's patient language.
- **Spoke vs guessed:** Sarvam's language code and the written script are compared. When they disagree (session 12: code `hi-IN`, text "ধন্যবাদ ডক্টর।" in Bengali script), the script decides and the language is a **guess**. A Sarvam `language_probability` below 0.75 (read from `TranscriptionFrame.result`) also makes it a guess. Stored in `turns.lang_guessed` / `turns.lang_probability`. The app shows "Guessed Bengali" (muted) or "Spoke Odia". The "seems to be speaking X" hint counts only confident turns.

### Interpreter: hesitation sounds and paused speakers (30 Nov 2026, session 16)
- **Stretched sounds are fillers:** letters are collapsed before matching ("ummmmm"→"um", "aaaaa"→"a", "उम्म्म"→"उम्"). An utterance made only of such sounds is dropped. Leading sounds are stripped ("Hmm, it seems…" → "it seems…"). Trailing ones are stripped only after a comma, so "say ah." keeps its "ah"; "a"/"आ" are never stripped from a sentence's edges.
- **Dangling words:** a sentence ending on "just", "like", "some", "I'll", a preposition (Hindi मैं/कुछ/बहुत…, Odia ମୁଁ/କିଛି…), or, in sentences of 4+ words, an auxiliary ("…it seems like you have.") is treated as cut off and held for the same speaker's next words. Short answers ("Yes, you can.") are not.
- **Wait before "please repeat":** when the translator is unsure about a longer turn, it is held for the hold window (2.5 s) with its result. If the same speaker continues, the joined sentence is translated. If the other person speaks, the fragment is skipped quietly. Only after silence is "please repeat" spoken, in the speaker's own language (via `TurnState.spoken_lang`), reusing the stored result.
- **Known limit:** a patient's "Aaaaa" (after "say ah") may be recognised as a real word (हाँ); it can't be told apart and stays a quiet "Not translated".

### Interpreter: no invented completions; who said it from context (30 Nov 2026, session 18)
- **Corrections never add words:** the translator's `corrected_source` may only swap misheard words. A correction longer than the heard words by more than one word is rejected and the turn becomes unsure ("cut off"). Session 18: "That." had been "corrected" to "That I can see." and spoken.
- **Lone fragments:** a held cut-off of ≤2 words that nobody continued is saved as skipped without a translation call.
- **Who said it, from the conversation:** the translator also returns `speaker` (doctor/patient/unclear) in the same call. For short turns (≤5 words) whose role came from language or alternation (never the first turn or a name):
  - if it names the other side and the turn is unclear, the turn is relabelled (`role_source="context"`) and skipped. Session 18: the doctor's "say aa" was heard as Hindi "से आ।".
  - if the words are already in the new listener's language (the doctor speaking Hindi to a Hindi patient), the turn is relabelled, its translation shown, and nothing is spoken ("Not relayed").
- **Hesitations anywhere:** uh, um, er, hm, हम्म, उम्म are removed inside sentences too; "ah"/"a"/"आ" are kept (real words, "say ah").
- **Known limit:** words the recogniser drops ("…there is some inflammation" came back as "That.") can't be recovered; the doctor now sees "Not translated" instead of a wrong sentence being spoken.

### Interpreter: phantom transcripts from the hint list (30 Nov 2026, session 19)
- A patient's long "aaaaaa" came back from Sarvam as our own Hindi key-term list ("खांसी, जुकाम, गले में दर्द, …"), with `language_probability` 0.146. With no words in the audio, the recogniser read back its hints. `keyterms.echoes_keyterms` drops a transcript of 3 or more comma/danda-separated pieces when 60% or more of them are exact hint terms; there is no turn, no translation and nothing spoken.
- **Very low recognition confidence** (`language_probability` < 0.3) combined with an unsure translation is skipped quietly; it never asks to repeat.

### Interpreter: clean joins and a narrower "unsure" (30 Nov 2026, session 21)
- **Clean joins:** a held cut-off is joined without its trailing full stop, and an English next part is lower-cased (`join_fragments`). Session 21: "…5 days and." + "You'll be fine again." had become "…and. You'll be fine again.", which the translator flagged as unsure; the doctor was asked to repeat a clear sentence.
- **Unsure only when the meaning is unclear:** the prompt now says to set unsure only if the speaker's meaning can't be told (missing, garbled or contradictory words). Grammar slips, stray punctuation, repeated or filler words and pause joins are not reasons.
- **`turns.reason`** stores why a turn was unsure or skipped; it is returned with saved turns and shown as a tooltip on "Asked to repeat" / "Not translated".

### Interpreter: holding through a pause; English stays the doctor's (30 Nov 2026, 21:0x visit)
- **The hold waits while the speaker continues:** if speech starts (VAD) while words are held, the hold timer stops. When that speech ends, a grace of `STT_GRACE_SECS` (3 s) allows for its transcript, which joins the held words even past the 2.5 s window. Before this, "…inflammation in your" was flushed alone while "throat and some redness" was still being recognised.
- **Partial sentences are translated as far as they go**, without completing them. "Cut off" is only for words too few to carry meaning. The no-added-words guard and the ≤2-word fragment skip remain.
- **"Understood, don't relay" is one-way:** it applies only to the doctor speaking the patient's language. Clear English is never moved to the patient by the translator's hint ("Alright, thank you." had been).

### Interpreter: the doctor's English in Devanagari; quick follow-ons (30 Nov 2026, 21:2x visit)
- **The doctor's English written in the patient's script** ("Say aaaa" → "से आ।", "लेट्स सी"): when the translator says a short, clear turn in the patient's script is the doctor's, it becomes a normal doctor turn. It is shown as the translator's English ("Say ah.", heard: से आ।) and spoken to the patient in their language: the translator's corrected text, else what was heard. This replaces "already understood, not relayed", which wrongly assumed the patient understood English.
- **The patient's words in the doctor's language** (a patient's "Thank you") are shown on the patient side and not relayed; the doctor understood them.
- **Quick follow-on = same speaker:** a turn of ≤3 words whose speech started after the previous turn ended but before any translation audio played is the previous speaker continuing (`role_source="follow_on"`), whatever its language. Timestamps come from `VADUserStartedSpeakingFrame` and `BotStartedSpeakingFrame`, because the next speech often starts while the previous turn is still being translated. Session example: "ठीक है डॉक्टर।" … "Thank you."

### Interpreter: rejoining a cut-off after a long pause (30 Nov 2026, 21:4x visit)
- When a held cut-off is flushed and skipped (nothing spoken), the router keeps it for `REJOIN_SECS` (10 s). If the same speaker's next words (same language, nothing relayed in between) arrive in that time, they are joined with it and translated as one sentence. The skipped turn is deleted (`store.delete_turn`) and the app removes it (`turn_removed` message). Example: "Yeah, so I've written it this you just need to" … (pause longer than the hold) … "take it for 5 days, twice a day." Normal turns get no added delay.

### Interpreter: one-way follow-on, phantom words, partial sentences (30 Nov 2026, 21:5x visit)
- **Follow-on is one-way:** after a patient turn, a quick short follow-on stays the patient's in any language ("…थैंक यू"). After a doctor turn, it stays the doctor's only if the words are in the doctor's language; a lone Hindi "जी।" right after the doctor's English is the patient reacting.
- **Phantom words dropped:** an unclear turn of ≤2 words (not a cut-off) with recognition confidence < 0.8 is not saved or shown. A patient's "aaaa" came back as "जी।" (0.65). Real short answers score ~0.9–1.0.
- **Long cut-offs translated as far as they go:** a held sentence of ≥4 words that nobody continued is translated with `partial=True` (the input asks for the words exactly as they are, ending with "…", never unsure for being incomplete). Example: "And you'll be fine in." (the recogniser dropped "3-5 days").
- **App:** "heard: …" is shown only when it is in the same script as the shown words; otherwise it is a tooltip ("Recognised as: से आ।").

### Interpreter: words addressing the doctor (30 Nov 2026)
- A short utterance (≤8 words) that begins or ends by addressing the doctor ("Thank you, doctor.", "Okay doctor, …", "डॉक्टर साहब, …", "ଡକ୍ଟର ବାବୁ, …", "sir", "ma'am") is the patient's (`role_source="addresses_doctor"`), even after a long pause. It mirrors the doctor addressing the patient by name. "The doctor will…" (after an article/possessive) doesn't count, and the first turn is always the doctor's. In English the doctor understood it, so it is shown and not relayed. A plain "Thank you" / "You're welcome" follows the language rule.

### Post-visit line (M7, 30 Nov 2026)
- **Greeting by name with the menu (FR-V1):** `pre_call` returns `greeting_say`, fixed Hindi text built in `speech.greeting_say`. The Hindi agent's Start Call greeting is now just `{{greeting_say}}`.
  - New or known callers get the old greeting, naming the caller when one person uses the phone.
  - A `post_visit` caller hears whose prescription is ready ("आपकी" or "Ruby जी की"), then three choices: hear it, ask the doctor something, or book a new visit.
  - `pre_call` also returns `rx_patient_name`.
  - Dograh speaks a missing template variable out loud (docs: Start Call), as it already did for `{{hospital_name}}`, so the greeting depends on the pre-call fetch. That fetch is local and takes ~10 ms. The Odia agent keeps its own Start Call greeting, which is only used for direct calls; hand-offs use the introduction.
- **Read-back (FR-V2):** `get_prescription` takes an optional `name`.
  - Without a name: the only person on the phone with a finalised prescription. When several have one, it returns `needs_name: true` and asks "किसकी पर्ची सुननी है? Aditya, Ruby, किसकी?".
  - The intro names the patient only on a shared phone ("Ruby जी के लिए डॉक्टर ने यह लिखा है।").
  - The read-back text is the saved `patient_lang_text`, which already ends with the follow-up visit.
- **Questions (FR-V3), `ask_doctor` = answer or pass on (`postvisit.py`):**
  1. Red flags first (`triage.classify`, which also gives the English question). An emergency returns the fixed emergency advice with `next: emergency`, marks the question `urgent`, and logs an emergency event.
  2. With a finalised prescription, one Gemini live JSON call `{answerable, answer}`. It sees only the saved record: the doctor's English lines (`rx.prescription_lines`), the patient-language text, and the visit summary in both languages. It may answer only what the record states, in plain words, respectful form, never adding advice. The answer must be in the patient's script. It is spoken as "पर्ची में लिखा है: … और कुछ पूछना है?" and stored on the question (`status = answered`, `answer_given`), so the doctor sees what was said.
  3. Anything else (not in the record, wrong script, Gemini down, no prescription) is `open` for the doctor, with the existing "sent to the doctor" line.
  - New nullable columns `doctor_questions.answer_given` and `urgent`; new status `closed` (the doctor marked it done).
- **Dograh (drafts v4 of workflows 5 and 4):**
  - The Post-visit menu node has get_prescription and ask_doctor (`_odia` in the Odia agent). It calls ask_doctor for every question, and the global rules forbid answering from the model's own knowledge.
  - `next = emergency` goes to the Emergency node without speaking; that node's text is the same as `EMERGENCY_SAY`.
  - The tools were updated in place: optional `name`, ask_doctor timeout 9 s, plus a delayed waiting line after 3.5 s.
  - Expected time: the red-flag check (~1.2 s) plus the answer call (~1.5 s), about 3 s. Not yet measured on a live call.
- **Doctor inbox (T7.2):**
  - API: `GET /api/doctor-questions?status=open|answered|closed|all&appointment_id=`, `GET /api/doctor-questions/count` (`{open, urgent}`), `POST /api/doctor-questions/{id}/close`. Only the doctor whose slot the question's appointment is in can see or close it; urgent questions come first. Questions with no appointment (an unknown caller) are not shown to any doctor yet.
  - App:
    - `/inbox` lists open questions (with a "Mark done" button), then a collapsed list of answered and done ones showing what the phone line told the patient;
    - the avatar carries an open-count badge, refreshed every minute and after a close;
    - the profile menu has an "Inbox (n)" item;
    - the appointment page shows that visit's questions.

### Doctor reply by call and SMS (T7.3, 30 Nov 2026)
- **Deviation:** outbound calls were phase 2 (TRAI 160-series/DLT). For the demo they go out through Dograh's default outbound telephony configuration (the Twilio number); a real deployment needs a 160-series number.
- **Flow:**
  - `POST /api/doctor-questions/{id}/reply/preview {text}` (owner only) translates the English reply (Gemini JSON: translation only, plain spoken words, respectful form, glossary, script check). It also makes an independent back-translation with `visit.make_back_translation`, and saves a `question_replies` draft.
  - `POST …/reply/confirm` sets the question to `replied` and the reply to `calling`, then starts `reply.place_call` in the background.
- **Call:** `dograh.DograhClient.start_call` → `POST {DOGRAH_API_URL}/api/v1/public/agent/workflow/{DOGRAH_REPLY_AGENT_HI|OD}` with `{phone_number, initial_context}` (Dograh docs: runs/trigger-workflow; the agent must be published). The initial context:
  - `reply_say`, fixed framing from `speech.reply_call_say`: hospital, the patient's own question, then the doctor's reply;
  - `reply_text`, `question_id`, `patient_name`, `hospital_name`;
  - `caller_number`, so the reused `ask_doctor` tool's preset works on an outbound call.
- **Agents:** `clinic-reply` (workflow 6, Hindi) and `clinic-reply-odia` (7). Start Call greeting = `{{reply_say}}`. The agent repeats the reply word for word on request, logs new questions with `ask_doctor`, never explains, and has an Emergency end. A **Webhook node** posts `{question_id, workflow_run_id, duration}` to `/api/tools/reply_call_done` after the run.
- **SMS always follows, once** (`reply.send_sms`, guarded by `sms_status`):
  - webhook with duration > 0 → `called`; otherwise → `not_reached`;
  - the call can't be placed (not configured or Dograh error) → `call_failed`, SMS at once;
  - no webhook within `REPLY_SMS_FALLBACK_SECS` (180) → `not_reached`, SMS.
  - No second call attempt (user decision).
- **App:**
  - open questions get **Reply** (textarea → Preview: the patient-language text plus back-translation → Confirm / Edit);
  - status chips: "Calling the patient…", "Called (42 s) · SMS sent", "Not reached by phone · SMS sent", "Call failed · SMS sent";
  - the inbox refreshes every 10 s while a call is in progress.

