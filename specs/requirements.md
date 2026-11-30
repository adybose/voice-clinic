# Voice Clinic: requirements

Prototype goal: one end-to-end visit in under 5 minutes. A Hindi or Odia speaker books by phone, consults a doctor who speaks English or Kannada through a hands-free interpreter, hears the prescription in his own language, and can call back later to hear it again.

## Users and languages
| User | Touchpoint | Languages | Device |
| --- | --- | --- | --- |
| Patient (migrant worker) | Phone number (inbound calls), in-room audio from the doctor's device, SMS | Hindi `hi-IN`, Odia `od-IN` (Bhojpuri via Hindi) | Any phone, no data |
| Doctor | Doctor app (PWA) | English `en-IN`, Kannada `kn-IN` | Tablet, phone or laptop browser |
| Admin | Seed data only | English | Laptop |

## Functional requirements

### Booking (inbound phone call, Dograh agent)
- **FR-B1** Answer inbound calls with a short greeting and recording/data-use notice in Hindi; detect the caller's language from his first sentence and continue in it.
- **FR-B2** Capture the chief complaint in the caller's words, then ask at most four follow-ups: name, age, since when, current medicines.
- **FR-B3** Check every complaint against emergency red flags (chest pain, breathlessness, unconsciousness, heavy bleeding, seizure, bleeding in pregnancy). On a match: tell him to go to the nearest emergency or call 108, log it, do not book.
- **FR-B4** Map the complaint to one department: General Medicine, Paediatrics, Gynaecology, Orthopaedics, Dermatology, ENT. Default to General Medicine.
- **FR-B5** Book the earliest open slot in that department; create or update the patient keyed by caller phone; read back doctor, date, time and token.
- **FR-B6** Store the complaint in the original language and in English on the appointment.
- **FR-B7** After the call, send an SMS with token, time, doctor and hospital in the patient's language and script. If sending fails (trial account, DLT), log the SMS text to the event log and show it in the doctor app.

### Consultation (doctor app, in the room)
- **FR-C1** The doctor sees today's appointments: token, patient name, age, language, translated complaint.
- **FR-C2** Starting a session fixes the language pair: doctor language from the doctor profile, patient language from the booking (doctor can override).
- **FR-C3** One button runs a hands-free session: Start opens the microphone, Stop ends it. No per-turn presses.
- **FR-C4** Turn-taking is automatic: end of utterance after about 0.8 s of silence, then transcribe, translate, speak in the other language, listen again.
- **FR-C5** The first speaker in every session is the doctor; speakers are then assumed to alternate. The detected language (STT language code, else the script of the transcript) confirms or corrects the role.
- **FR-C6** Microphone input is ignored while translated audio plays.
- **FR-C7** A live transcript shows every turn in both languages with its speaker, plus a status line: listening to doctor, translating, speaking to patient, listening to patient.
- **FR-C8** Medical terms use a glossary and plain words.
- **FR-C9** When the transcript is unclear or the translation is uncertain, ask that same speaker to repeat, in their language, and mark the turn.
- **FR-C10** The interpreter never answers, adds or advises.

### Prescription
- **FR-P1** After Stop, the doctor writes the prescription in a form: medicine, dose, timing, food relation, duration, plus advice and follow-up date. The written prescription is the record.
- **FR-P2** Tapping Start again opens an explanation session with the same hands-free loop until Stop.
- **FR-P3** Ending the visit saves both transcripts and generates a plain-words prescription in the patient's language with audio, and a short visit summary in both languages. The doctor sees the patient-language text with an English back-translation before ending.

### Post-visit (inbound phone call)
- **FR-V1** When a known caller rings, greet him by name and offer: hear the prescription again, ask a question, or book a new visit.
- **FR-V2** "Hear prescription" plays the latest finalised prescription in his language.
- **FR-V3** Answer only from the saved prescription and summary; log anything else to the doctor inbox.
- **FR-V4** The doctor can reply to a logged question in the app. After reviewing the patient-language text and its back-translation, the patient is called with the reply in their language, and the same reply is sent by SMS (after the call, or at once if the call is not answered or fails; no second call). *(Added 30 Nov 2026; outbound calls use the demo Twilio number. A real deployment needs a TRAI 160-series/DLT number.)*

## Non-functional requirements
| Area | Requirement |
| --- | --- |
| Latency, interpreter | Translated audio starts within 2.5 s of the speaker finishing (includes ~0.8 s end-of-turn silence). Log per-turn timings. |
| Latency, phone agent | Reply starts within ~1.5 s; a short filler line before tool calls. |
| Resilience | On HTTP 503/429/timeout: retry once, then the fallback model, then Sarvam Translate (live turns). |
| Safety | No diagnosis or advice; red-flag gate before booking; prescription only from the doctor; post-visit answers only from saved data. |
| Privacy | Data-use notice at call start (DPDP); minimal fields; all data local in SQLite; audio deleted on reset; secrets only in `.env`. |
| Reliability | Every phone flow also works through Dograh's in-browser test call (demo fallback). |
| Observability | Calls, turns, tool calls, SMS and emergencies in `event_log` with timestamps and latency. |

## Demo script (judges call in)
1. A judge calls the clinic number and says "3 दिन से पेट में दर्द है, बुखार भी है". The agent asks age, duration and medicines, books General Medicine, reads back token and time; the SMS text appears (phone or event log).
2. The doctor app shows the appointment with the complaint in English.
3. The doctor taps Start, asks "What is the problem?"; the judge hears Hindi and answers in Hindi; the doctor hears English. Back and forth, then Stop.
4. The doctor fills the prescription, taps Start and explains it; the judge asks one question; Stop; End visit.
5. The judge calls again; the agent greets him by name and replays the prescription in Hindi.

Fallbacks: Dograh browser test call if the phone line fails; doctor app on the Mac's own browser if the tablet's WebRTC fails.

## Out of scope
WhatsApp (phase 2), outbound reminder calls (phase 2, needs TRAI 160-series/DLT), native Bhojpuri model, real HMIS/ABDM integration, doctor login (pick from a list), payments, labs.
