# Voice Clinic

A voice-first clinic assistant for migrant workers in Indian cities.

Patients need only a phone number. They book, hear their prescription and ask questions **by voice, in their own language**: Hindi or Odia, with Bhojpuri speakers served through Hindi. No app, no data plan, no reading. Doctors, who speak English or Kannada, use a web app with a **hands-free interpreter** in the consultation room. The prescription the doctor writes is explained and read back to the patient in their language.

This is a working prototype. The goal is one end-to-end visit in under five minutes.

## What it does

1. **Book by phone.** The patient calls the clinic number and describes the problem in their own words. The phone agent asks up to four follow-ups (name, age, since when, current medicines) and checks the complaint for emergency red flags. It then picks a department, books the earliest open slot and reads back the doctor, date, time and token. An SMS confirmation follows in the patient's script.
2. **Emergencies come first.** Chest pain, breathlessness, unconsciousness, heavy bleeding, seizures or bleeding in pregnancy are never booked. The caller is told to go to the nearest emergency department or call 108.
3. **Consultation with a hands-free interpreter.** The doctor sees the day's appointments with the complaint already in English. One **Start** tap opens the microphone: the doctor and patient just talk, and each turn is transcribed, translated and spoken in the other language, with a live two-language transcript. **Stop** ends it.
4. **Prescription in the patient's language.** The doctor fills a short form (medicine, dose, timing, food relation, duration, advice, follow-up). They then explain it through the interpreter. Ending the visit produces a plain-words version in the patient's language, with audio and an English back-translation for the doctor to check first.
5. **Call back any time.** A returning caller is greeted by name and can hear the prescription again or ask a question. Questions are answered only from the saved prescription; anything else goes to the doctor's inbox.
6. **The doctor replies.** The doctor writes a reply in English, reviews the patient-language text and its back-translation, and confirms. The patient gets a phone call with the reply, then the same text by SMS.

Households sharing one phone are supported: a patient is identified by phone number plus name.

## How it works

```
 Patient's phone ── Twilio ── Dograh phone agents ──── HTTP tools ────┐
                              (Sarvam speech + Gemini)                 │
                                                                       ▼
 Doctor app (React PWA) ── /api ─────────────────────────────▶ Clinic API (FastAPI + SQLite)
        │                                                              │
        └──── WebRTC audio ──▶ Pipecat interpreter (inside the Clinic API)
                               Silero VAD → Sarvam STT → Gemini translate → Sarvam TTS
```

- **Dograh** (self-hosted, Docker) runs the phone agents: inbound booking and post-visit calls (one Hindi and one Odia agent, with a hand-off between them) and outbound doctor-reply calls. The agents call the Clinic API for every decision; spoken confirmations and SMS texts are fixed templates, not generated.
- **Clinic API** (`clinic-api/`, Python 3.12, FastAPI, SQLModel/SQLite) holds patients, doctors, slots, appointments, transcripts, prescriptions and the event log. It exposes the Dograh tool endpoints and the doctor app API, and runs the interpreter.
- **Interpreter** is a Pipecat pipeline per session over SmallWebRTC. Speakers alternate starting with the doctor, and the detected language confirms or corrects who is speaking. Microphone input is ignored while translated audio plays. Unclear turns ask the same speaker to repeat. Gemini translates with a medical glossary, with a fallback model and Sarvam Translate as last resort.
- **Doctor app** (`doctor-app/`, React + Vite + TypeScript PWA) has a daily roster, provider login, appointment detail, interpreter controls, prescription form, event log and inbox. It runs on a tablet, phone or laptop browser.

## Safety and privacy

- The system never diagnoses or advises. The interpreter only relays what was said.
- Prescription content comes only from what the doctor wrote.
- Post-visit answers come only from the saved prescription and visit summary. Anything else goes to the doctor.
- Emergency red flags always win over booking. A keyword match can't be overruled by the model.
- Every call starts with a data-use notice. Data stays in a local SQLite file. The doctor app sees masked phone numbers only. Secrets live only in `.env`.

## Repository layout

| Path | What's in it |
| --- | --- |
| `clinic-api/` | FastAPI app, Dograh tool endpoints, Pipecat interpreter, tests (`uv` project) |
| `doctor-app/` | React + Vite + TypeScript PWA for doctors |
| `dograh/workflows/` | Phone agents: `.ts` SDK source, `.json` manifest, `.api.json` Dograh export |
| `infra/dograh/` | Dograh Docker Compose setup (local changes go in `docker-compose.override.yaml`) |
| `scripts/` | Setup, start, tunnel, webhook and probe scripts |
| `specs/` | Requirements, system design, setup runbook, task list |

## Getting started (macOS)

The full walkthrough, including accounts, Dograh providers and the Twilio number, is in [`specs/setup-runbook.md`](specs/setup-runbook.md). The short version follows.

**1. Tools.** `bash scripts/setup-mac.sh` installs Homebrew packages (git, uv, Node, jq, cloudflared), Docker Desktop and Python 3.12, and sets up the Python environment.

**2. Accounts and settings.** You need API keys for Sarvam and Gemini (Google AI Studio), and a Twilio account with a phone number.

```bash
cp .env.example .env    # then fill in the values; every setting is commented
bash scripts/check-keys.sh
```

All settings (keys, model names, Dograh agent IDs, hospital name, ports, interpreter tuning) come from the root `.env`. Nothing is hard-coded.

**3. Run it.** Use one terminal per service:

```bash
# Dograh (phone agents), in the foreground
bash scripts/start-dograh.sh
bash scripts/update-twilio-webhook.sh       # after every Dograh restart: its tunnel URL changes

# Clinic API
cd clinic-api
uv run python -m clinic_api.seed            # first run: create tables and demo data
uv run uvicorn clinic_api.main:app --port 8100 --reload

# Doctor app
cd doctor-app && npm install && npm run dev # http://localhost:5173

# HTTPS for a tablet or phone (the microphone needs HTTPS)
bash scripts/start-doctor-tunnel.sh
```

**4. Phone agents.** Load the agents from `dograh/workflows/` into Dograh (the `.ts` files are the editable source), publish them and assign the inbound agent to your number in the Dograh UI (http://localhost:3010). Put the reply agents' IDs in `.env`.

| Service | Port |
| --- | --- |
| Clinic API | 8100 |
| Doctor app | 5173 |
| Dograh UI / API | 3010 / 8000 |
| Dograh Postgres / Redis / MinIO | 55432 / 56379 / 9000 |

Dograh's containers reach the Clinic API at `http://host.docker.internal:8100`.

## Demo data

The seed creates six departments and seven doctors, with 15-minute slots from 09:00 to 13:00 for today and the next two days (Asia/Kolkata). Doctors log in with their seeded email and the password set in `DOCTOR_DEMO_PASSWORD`.

To reset everything, run `uv run python -m clinic_api.seed` or call `POST /api/admin/reset`. This drops and recreates all tables, doctors included, and deletes stored audio.

## Tests and checks

```bash
cd clinic-api && uv run pytest -q           # API tests (live AI tests are opt-in)
cd doctor-app && npm test && npm run build  # app tests and type-checked build

bash scripts/check-keys.sh                  # keys and models reachable
bash scripts/probe-latency.sh hi-IN         # translation latency per language/model
bash scripts/check-interpreter.sh           # end-to-end interpreter run on a copy of the DB
```

## Demo script

1. Call the clinic number and say *"3 दिन से पेट में दर्द है, बुखार भी है"*. The agent asks age, duration and medicines, books General Medicine and reads back the token and time. The SMS arrives, or its text appears in the event log.
2. The doctor app shows the appointment with the complaint in English.
3. The doctor taps **Start** and asks "What is the problem?". The patient hears Hindi and answers in Hindi; the doctor hears English. They talk back and forth, then **Stop**.
4. The doctor fills in the prescription, taps **Start** and explains it. The patient asks one question. **Stop**, then **End visit**.
5. Call again. The agent greets the caller by name and replays the prescription in Hindi.

Fallbacks: Dograh's in-browser test call if the phone line fails, and the doctor app in the laptop's own browser if the tablet's WebRTC connection fails.

## Status and limits

- Prototype for a single clinic, with seeded doctors and slots.
- The development phone line is a Twilio trial number: only verified numbers can call it, a trial message plays first, and custom SMS text may be blocked. Public inbound calls need an Indian number from a Dograh-supported provider such as Exotel, Vobiz or Plivo.
- Outbound reply calls use the demo number. A real deployment needs a TRAI 160-series/DLT number.
- Not built: WhatsApp, appointment reminders, a native Bhojpuri model, HMIS/ABDM integration, payments, labs.

## Documentation

- [`specs/requirements.md`](specs/requirements.md): functional and non-functional requirements
- [`specs/design.md`](specs/design.md): architecture and the implementation decisions (these override older text)
- [`specs/setup-runbook.md`](specs/setup-runbook.md): step-by-step setup
- [`specs/tasks.md`](specs/tasks.md): build plan and progress

## License

[MIT](LICENSE)
