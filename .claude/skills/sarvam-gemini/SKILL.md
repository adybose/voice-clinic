---
name: sarvam-gemini
description: Use when calling Sarvam (STT, TTS, translate) or Gemini from clinic-api: translation prompts, JSON outputs, model fallback, thinking settings, glossary and language codes.
---

# Sarvam and Gemini

## Settings (root .env)
`SARVAM_API_KEY`, `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL`, `GEMINI_LIVE_FALLBACK_MODEL`, `GEMINI_LIVE_THINKING_LEVEL`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL`. Never hard-code model names.

## Gemini
- REST: `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`, header `x-goog-api-key`. Streaming: `:streamGenerateContent?alt=sse`. The `google-genai` SDK (installed via `pipecat-ai[google]`) is fine too.
- Thinking: `generationConfig.thinkingConfig.thinkingLevel = "minimal"` for live turns (default thinking takes 4–8 s). Use `responseMimeType: application/json` with a response schema for structured output.
- Errors: 503 (overloaded), 429 (quota), timeouts. Retry once after ~300 ms, then the fallback model, then (live translation only) Sarvam Translate. Timeout live calls at 4 s.

## Sarvam
- Auth header `api-subscription-key: <key>`. 403 `invalid_api_key_error` = bad key.
- Translate: `POST https://api.sarvam.ai/translate` `{input, source_language_code, target_language_code, mode}`; use `mode: "formal"` (colloquial mixes English words). Max 1000 chars (mayura).
- Language codes: `hi-IN`, `od-IN`, `kn-IN`, `en-IN`.
- STT/TTS in the live pipeline go through Pipecat services (see `pipecat-interpreter`); for files (prescription audio) call the REST APIs directly.

## Live translation prompt (keep it short)
System: "You are a medical interpreter between a doctor and a patient. Translate the speaker's words from {src} to {dst}. Use simple spoken {dst} for a person with little schooling, respectful form, no English words, numbers as words when natural. Use these fixed terms: {glossary}. Never add, answer, advise or explain. If the input is unclear or you are not confident, set unsure=true." Output JSON `{"translation": str, "unsure": bool, "reason": str}`.

## Glossary
`clinic_api/ai/glossary.py`: per language, fixed words for tablet, capsule, syrup, injection, before/after food, morning/afternoon/night, days, dizziness, fever, pain, blood pressure, sugar, follow-up. Hindi and Odia first; ask the user to review the Odia list.

## Measured (29 Nov 2026, billing on)
`gemini-3.6-flash` minimal thinking ~1.1 s Hindi / ~1.5 s Odia; `gemini-3.1-flash-lite` ~1.2–1.4 s; Sarvam translate ~0.9 s. `gemini-3.5-flash-lite` put a Spanish word into Odia: do not use.
