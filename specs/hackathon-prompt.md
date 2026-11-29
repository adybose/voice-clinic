Build a working prototype of "Voice Clinic", a voice-first clinic assistant for migrant workers in Indian cities who cannot speak the local language. Patients use only a phone number, on any phone, with no app or internet. Doctors use a web app. Everything the patient does happens by voice, in his own language.

Languages: patients speak Hindi or Odia (Bhojpuri speakers are served through Hindi); doctors speak English or Kannada.

Stack (one repository): Python FastAPI + SQLite "Clinic API" that owns all data; a Pipecat pipeline inside it for the in-room interpreter; a React + Vite PWA for the doctor; self-hosted Dograh (open-source voice agents built on Pipecat) for phone calls, on an Indian phone number (Exotel, Vobiz or Plivo; Twilio for development). Speech: Sarvam STT with language detection and Sarvam Bulbul TTS. Translation and reasoning: Gemini Flash with thinking set to minimal, falling back to a Flash-Lite model and then to Sarvam Translate.

Flow 1, booking call (Dograh inbound agent):
1. Greet with a short recording and data-use notice, detect the caller's language from his first sentence, and continue in it.
2. He describes the problem, e.g. "3 दिन से पेट में दर्द है, बुखार भी है". Ask at most four follow-ups: name, age, since when, current medicines.
3. Check for emergency red flags (chest pain, breathlessness, unconsciousness, heavy bleeding, seizure, bleeding in pregnancy). If found, tell him to go to the nearest emergency or call 108, and do not book.
4. Map the complaint to one of six departments, defaulting to General Medicine, call the Clinic API to book the earliest slot, and read back doctor, time and token number. Send an SMS in his own script.

Flow 2, consultation (doctor app on a tablet):
1. The doctor sees today's patients with each complaint already translated into English.
2. One Start button opens a hands-free session. The doctor speaks first, e.g. "What is the problem?". The system detects the end of each sentence from about 0.8 seconds of silence, transcribes it, translates it into plain, respectful spoken words using a medical glossary and no English words, and plays it aloud in the other person's language, then listens again.
3. Speakers are assumed to alternate (doctor, patient, doctor); the detected language confirms or corrects who spoke. The microphone is ignored while translated audio plays.
4. If speech or translation is uncertain, the system asks that speaker to repeat instead of guessing. It never answers, adds or advises; it only relays.
5. A live two-language transcript and a status line show who is speaking. A Stop button ends the session.

Flow 3, prescription:
1. The doctor fills a form: medicine, dose, timing, before or after food, duration, advice and follow-up date.
2. He taps Start again and explains it aloud; the patient hears it in his language and his questions come back in the doctor's language.
3. Ending the visit generates a plain-words prescription in the patient's language, with audio, and a short visit summary in both languages. The doctor checks an English back-translation before finishing.

Flow 4, post-visit call: when the patient calls the same number again, recognise him by caller number, greet him by name and replay his latest prescription in his language. Answer only from the saved prescription; log any other question to the doctor's inbox.

Dograh calls the Clinic API through HTTP tools: lookup_patient, check_red_flags, book_appointment, get_prescription, ask_doctor. Data: patients, doctors, slots, appointments, sessions, turns, prescriptions, visit summaries, doctor questions, event log.

Requirements: translated audio starts within 2.5 seconds of a speaker finishing; stream model output into TTS; retry an overloaded model once, then fall back; log latency for every turn. No diagnosis or medical advice anywhere. Keep data local.

Deliver seed data (3 doctors, slots for 3 days), a reset endpoint, a README, and a demo script: a judge calls the number in Hindi and books, the doctor consults through the app and explains the prescription, then the judge calls again and hears the prescription read back in Hindi.
