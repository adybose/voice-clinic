---
name: pipecat-interpreter
description: Use when building or changing the in-room interpreter in clinic-api (Pipecat pipeline, SmallWebRTC session endpoints, turn router, echo gate, browser client) for tasks M5 and M6.
---

# Pipecat interpreter

Installed: `pipecat-ai[sarvam,google,webrtc]` (1.17.x, Python 3.12) in `clinic-api/.venv`. Check every import against the installed package before using it: `uv run python -c "import pipecat.<module> as m; help(m.<Name>)"` or read the source under `.venv/lib/python3.12/site-packages/pipecat/`. Official docs: https://docs.pipecat.ai (Sarvam STT/TTS, SmallWebRTC, user input muting pages).

## Known-good imports (verified in docs, 29 Nov 2026)
- `from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport`
- `from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection, IceServer`
- `from pipecat.services.sarvam.stt import SarvamSTTService` (WebSocket streaming, default model `saaras:v4`)
- `from pipecat.services.sarvam.tts import SarvamTTSService` (WebSocket, default `bulbul:v3`)
- `from pipecat.audio.vad.silero import SileroVADAnalyzer` (Silero is a core dependency)
- User muting while the bot speaks: `from pipecat.turns.user_mute import AlwaysUserMuteStrategy` on `LLMUserAggregatorParams`. Our pipeline has no LLM context aggregator, so a small gate processor is usually simpler: drop `InputAudioRawFrame` and transcription frames between `BotStartedSpeakingFrame` and `BotStoppedSpeakingFrame`.
- Browser: `@pipecat-ai/client-js` + `@pipecat-ai/small-webrtc-transport` (`new SmallWebRTCTransport({iceServers})`, connect to the session's offer endpoint).

## Pipeline shape
`transport.input()` → echo gate → STT (auto language) → `TurnRouter` → `TTS` → `transport.output()`, plus an RTVI processor for client events.

## TurnRouter rules (unit-test these)
1. State per session: `doctor_lang`, `patient_lang`, `expected` (starts `doctor`).
2. On a final transcription: detect language (STT language code if present, else Unicode script: U+0900–097F Hindi, U+0B00–0B7F Odia, U+0C80–0CFF Kannada, Latin English). If it clearly matches the other party's language, use that role; else use `expected`.
3. Translate to the listener's language (see the `sarvam-gemini` skill). If `unsure`, speak a short repeat request to the same speaker in their own language and keep `expected` unchanged.
4. Otherwise push the translation to TTS in the listener's language, emit an RTVI message `{type:"turn", role, source_text, translated_text, unsure, timings}`, flip `expected`.
5. Never generate content of its own: no answers, no advice, no summaries during a session.

## Latency
Budget 2.5 s from end of speech to first translated audio. Log stt_ms, translate_ms, tts_first_audio_ms, total_ms per turn into `turns`. VAD stop ~0.8 s; tune between 0.6 and 1.0 s. Stream translated sentences into TTS as they arrive.
