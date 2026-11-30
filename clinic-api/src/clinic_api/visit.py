"""End of visit (FR-P3): the written prescription in plain words in the patient's
language, an independent English back-translation for the doctor to check, a
short visit summary in both languages, and the prescription audio.

Safety: the prescription text is made only from what the doctor wrote; the
back-translation sees only the patient text; the summary only restates the
complaint, the conversation and the prescription.
"""

import asyncio
import io
import logging
import wave
from dataclasses import dataclass
from pathlib import Path

from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.glossary import glossary_text
from clinic_api.ai.lang import ENGLISH, ODIA, detect_script, lang_name
from clinic_api.ai.sarvam import SarvamClient

log = logging.getLogger(__name__)

TTS_MAX_CHARS = 2400  # bulbul:v3 accepts 2500 characters per request


class VisitTextError(RuntimeError):
    """The patient-language prescription could not be made (or failed its checks)."""


@dataclass
class TranscriptLine:
    role: str  # doctor | patient
    english: str  # the English side of the turn
    original: str


def _respectful(lang: str) -> str:
    return "ଆପଣ" if lang == ODIA else "आप"


def patient_prompt(lang: str) -> str:
    name = lang_name(lang)
    terms = glossary_text(ENGLISH, lang)
    return (
        f"You write a doctor's prescription in plain spoken {name} for a patient with little schooling. "
        "It will be read aloud to the patient and played back on the phone. "
        "Use only the lines given: never add a medicine, dose, timing, warning or advice, and never leave one out. "
        "Write one short sentence per medicine: the medicine name written in "
        f"{name} script, how much, when, with or without food, and for how long. Then the advice, then the "
        f"follow-up visit. Use the respectful form ({_respectful(lang)}), no English words, numbers as words. "
        f"Begin by addressing the patient by name. Put each sentence on its own line. Use these fixed terms:\n{terms}"
    )


def back_translation_prompt(lang: str) -> str:
    return (
        f"Translate this {lang_name(lang)} text into plain English, sentence by sentence, exactly as written. "
        "Add nothing, correct nothing and explain nothing. Keep one line per sentence."
    )


def summary_prompt(lang: str) -> str:
    name = lang_name(lang)
    return (
        "Write a short summary (3 to 5 sentences) of this outpatient visit for the patient's record, "
        f"once in English and once in plain spoken {name} with the respectful form ({_respectful(lang)}) and no "
        "English words. Use only what the complaint, the conversation and the prescription say. Do not add any "
        "diagnosis, advice, warning or reassurance that the doctor did not say."
    )


async def make_patient_text(lines: list[str], patient_name: str, follow_up: str | None, lang: str,
                            gemini: GeminiClient) -> str:
    body = "Patient's name: " + patient_name + "\nPrescription lines (from the doctor):\n" + "\n".join(lines)
    if follow_up:
        body += f"\nFollow-up visit, already in {lang_name(lang)}: {follow_up}"
    res = await gemini.generate_json(
        body, system=patient_prompt(lang),
        schema={"type": "object", "properties": {"patient_text": {"type": "string"}}, "required": ["patient_text"]},
    )
    text = str((res.data or {}).get("patient_text") or "").strip()
    if not text or detect_script(text) != lang:
        raise VisitTextError(f"the prescription did not come back in {lang_name(lang)}")
    return text


async def make_back_translation(patient_text: str, lang: str, gemini: GeminiClient) -> str:
    res = await gemini.generate_json(
        patient_text, system=back_translation_prompt(lang),
        schema={"type": "object", "properties": {"english": {"type": "string"}}, "required": ["english"]},
    )
    english = str((res.data or {}).get("english") or "").strip()
    if not english:
        raise VisitTextError("no back-translation")
    return english


async def make_summary(complaint_en: str | None, transcript: list[TranscriptLine], lines: list[str], lang: str,
                       gemini: GeminiClient) -> tuple[str, str]:
    parts = [f"Complaint: {complaint_en or 'not recorded'}"]
    if transcript:
        parts.append("Conversation (English side):")
        parts += [f"{t.role.capitalize()}: {t.english}" for t in transcript]
    parts.append("Prescription:")
    parts += lines
    res = await gemini.generate_json(
        "\n".join(parts), system=summary_prompt(lang),
        schema={"type": "object", "properties": {"summary_en": {"type": "string"},
                                                 "summary_patient_lang": {"type": "string"}},
                "required": ["summary_en", "summary_patient_lang"]},
    )
    data = res.data or {}
    en, local = str(data.get("summary_en") or "").strip(), str(data.get("summary_patient_lang") or "").strip()
    if not en or not local:
        raise VisitTextError("no visit summary")
    return en, local


def tts_chunks(text: str, limit: int = TTS_MAX_CHARS) -> list[str]:
    """Split at line ends so each request stays under the TTS limit."""
    chunks, current = [], ""
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()]:
        while len(line) > limit:  # a single very long line: hard split
            chunks.append(line[:limit])
            line = line[limit:]
        if current and len(current) + 1 + len(line) > limit:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def join_wavs(parts: list[bytes]) -> bytes:
    out = io.BytesIO()
    params = None
    with wave.open(out, "wb") as w:
        for part in parts:
            with wave.open(io.BytesIO(part), "rb") as r:
                if params is None:
                    params = r.getparams()
                    w.setparams(params)
                w.writeframes(r.readframes(r.getnframes()))
    return out.getvalue()


async def make_audio(text: str, lang: str, voice: str | None, sarvam: SarvamClient, path: Path) -> Path:
    parts = []
    for chunk in tts_chunks(text):
        parts.append(await sarvam.tts(chunk, lang, codec="wav", speaker=voice))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(join_wavs(parts) if len(parts) > 1 else parts[0])
    return path


async def build_texts(*, lines: list[str], patient_name: str, follow_up: str | None, complaint_en: str | None,
                      transcript: list[TranscriptLine], lang: str, gemini: GeminiClient) -> dict:
    patient_task = asyncio.create_task(make_patient_text(lines, patient_name, follow_up, lang, gemini))
    summary_task = asyncio.create_task(make_summary(complaint_en, transcript, lines, lang, gemini))
    try:
        patient_text = await patient_task
        back = await make_back_translation(patient_text, lang, gemini)
        summary_en, summary_local = await summary_task
    finally:
        for t in (patient_task, summary_task):
            if not t.done():
                t.cancel()
    return {"patient_text": patient_text, "back_translation": back,
            "summary_en": summary_en, "summary_patient_lang": summary_local}
