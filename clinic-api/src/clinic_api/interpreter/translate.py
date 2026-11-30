"""Turn translation for the interpreter (FR-C8, FR-C9, FR-C10).

One Gemini live JSON call ({translation, unsure, reason}) with the medical
glossary. The model only translates; a translation that is not in the
listener's script (an answer, or the wrong language) counts as unsure, so the
speaker is asked to repeat instead. Sarvam translate is the fallback.
"""

import logging
import time
from dataclasses import dataclass

from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.glossary import glossary_text
from clinic_api.ai.lang import detect_script, lang_name
from clinic_api.ai.sarvam import SarvamClient, SarvamError

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {
        "translation": {"type": "string"},
        "unsure": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["translation", "unsure", "reason"],
}


def system_prompt(src: str, dst: str) -> str:
    s, d = lang_name(src), lang_name(dst)
    return (
        f"You are a medical interpreter between a doctor and a patient. Translate the speaker's words from {s} to {d}. "
        f"Use simple spoken {d} for a person with little schooling, respectful form, no English words "
        f"(unless {d} is English), numbers as words when natural. Use these fixed terms:\n{glossary_text(src, dst)}\n"
        "Never add, answer, advise or explain: output only the translation of what was said. "
        "If the input is unclear, cut off or you are not confident, set unsure=true and give the reason."
    )


@dataclass
class Translation:
    text: str
    unsure: bool
    reason: str
    source: str  # gemini | sarvam | none
    latency_ms: int


def _letters(text: str) -> int:
    return sum(ch.isalpha() for ch in text)


def _in_script(text: str, lang: str) -> bool:
    detected = detect_script(text)
    return detected is None or detected == lang  # digits-only text has no script


async def translate_turn(text: str, src: str, dst: str, gemini: GeminiClient, sarvam: SarvamClient) -> Translation:
    t0 = time.monotonic()

    def done(out: str, unsure: bool, reason: str, source: str) -> Translation:
        return Translation(out, unsure, reason, source, int((time.monotonic() - t0) * 1000))

    if _letters(text) < 2:
        return done("", True, "too short to translate", "none")
    try:
        res = await gemini.generate_json(text, system=system_prompt(src, dst), schema=SCHEMA, live=True)
        data = res.data if isinstance(res.data, dict) else {}
        out = str(data.get("translation") or "").strip()
        unsure = bool(data.get("unsure")) or not out
        reason = str(data.get("reason") or "")
        if out and not _in_script(out, dst):
            return done(out, True, f"translation not in {lang_name(dst)}", "gemini")
        return done(out, unsure, reason, "gemini")
    except GeminiUnavailable as e:
        log.warning("interpreter translation falling back to Sarvam: %s", e)
    try:
        out = await sarvam.translate(text[:1000], src, dst, mode="formal", timeout=4.0)
        return done(out, not out.strip(), "", "sarvam")
    except (SarvamError, ValueError) as e:
        log.warning("Sarvam translate failed: %s", e)
        return done("", True, "translation unavailable", "none")
