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
        "corrected_source": {"type": "string"},
        "unsure": {"type": "boolean"},
        "reason": {"type": "string"},
        "speaker": {"type": "string", "enum": ["doctor", "patient", "unclear"]},
    },
    "required": ["translation", "corrected_source", "unsure", "reason", "speaker"],
}
EXTRA_WORDS_ALLOWED = 1  # a correction swaps misheard words; it never completes a sentence


CONTEXT_CHARS = 200


def system_prompt(src: str, dst: str, text: str | None = None) -> str:
    """With `text`, the glossary lists only the terms used in it."""
    s, d = lang_name(src), lang_name(dst)
    glossary = glossary_text(src, dst, text)
    terms = f"Use these fixed terms:\n{glossary}\n" if glossary else ""
    return (
        f"You are a medical interpreter between a doctor and a patient. Translate the speaker's words from {s} to {d}. "
        "The words come from automatic speech recognition, so a word may be misheard. If a word is clearly a "
        "misrecognition given the conversation (for example 'pen' when the patient spoke about pain), translate the "
        "intended words and put the corrected sentence in corrected_source; otherwise leave corrected_source empty. "
        "A correction may only replace a misheard word with a similar-sounding one: never add words and never "
        "complete a cut-off sentence. If a sentence stops mid-way, translate the words that are there without "
        "completing them; set unsure=true with reason 'cut off' only if they are too few to carry meaning. "
        "In speaker, say who most likely said these words given the conversation: 'doctor' (questions, "
        "instructions such as 'open your mouth' or 'say aa', explanations), 'patient' (symptoms, answers), "
        "or 'unclear'. "
        "Use the earlier conversation only to understand the new words; translate only the new words. "
        f"Use simple spoken {d} for a person with little schooling, respectful form, no English words "
        f"(unless {d} is English), numbers as words when natural. {terms}"
        "Never add, answer, advise or explain: output only the translation of what was said. "
        "Set unsure=true only if you cannot tell what the speaker meant (words missing, garbled or "
        "contradictory) and give a short reason. Small grammar slips, stray punctuation, repeated or filler words "
        "and a sentence joined across a pause are not reasons: translate the meaning."
    )


@dataclass
class Translation:
    text: str
    unsure: bool
    reason: str
    source: str  # gemini | sarvam | none
    latency_ms: int
    corrected_source: str | None = None
    speaker: str | None = None  # who the translator thinks said it: doctor | patient | None


@dataclass
class ContextTurn:
    role: str
    text: str


PARTIAL_NOTE = ("These words were cut off by a pause: translate them exactly as they are, ending with '…'; "
                "do not complete them and do not mark them unsure for being incomplete.")


def build_input(
    text: str, role: str, context: list[ContextTurn], speaker_gender: str | None = None, background: str | None = None,
    partial: bool = False,
) -> str:
    lines = []
    if background:
        lines += [background + " (for understanding only; translate only the new words)", ""]
    if speaker_gender in ("female", "male"):
        person = "woman" if speaker_gender == "female" else "man"
        lines.append(f"The {role} speaking is a {person}: use the matching grammatical gender when they "
                     "speak about themselves (e.g. Hindi सकती/सकता, दूँगी/दूँगा).")
        lines.append("")
    if context:
        lines.append("Earlier conversation (for understanding only):")
        lines += [f"{t.role.capitalize()}: {t.text[:CONTEXT_CHARS]}" for t in context]
        lines.append("")
    lines.append(f"New words to translate (recognised as the {role}; it may be the other person):")
    lines.append(text)
    if partial:
        lines += ["", PARTIAL_NOTE]
    return "\n".join(lines)


def _letters(text: str) -> int:
    return sum(ch.isalpha() for ch in text)


def _in_script(text: str, lang: str) -> bool:
    detected = detect_script(text)
    return detected is None or detected == lang  # digits-only text has no script


async def translate_turn(
    text: str, src: str, dst: str, gemini: GeminiClient, sarvam: SarvamClient,
    *, role: str = "speaker", context: list[ContextTurn] | None = None, speaker_gender: str | None = None,
    background: str | None = None, partial: bool = False,
) -> Translation:
    t0 = time.monotonic()

    def done(out: str, unsure: bool, reason: str, source: str, corrected: str | None = None,
             speaker: str | None = None) -> Translation:
        return Translation(out, unsure, reason, source, int((time.monotonic() - t0) * 1000), corrected, speaker)

    if _letters(text) < 2:
        return done("", True, "too short to translate", "none")
    try:
        res = await gemini.generate_json(
            build_input(text, role, context or [], speaker_gender, background, partial),
            system=system_prompt(src, dst, text),
            schema=SCHEMA, live=True
        )
        data = res.data if isinstance(res.data, dict) else {}
        out = str(data.get("translation") or "").strip()
        unsure = bool(data.get("unsure")) or not out
        reason = str(data.get("reason") or "")
        corrected = str(data.get("corrected_source") or "").strip() or None
        speaker = data.get("speaker") if data.get("speaker") in ("doctor", "patient") else None
        if corrected and (corrected == text or not _in_script(corrected, src)):
            corrected = None  # only a same-language fix of the transcript counts
        if corrected and len(corrected.split()) > len(text.split()) + EXTRA_WORDS_ALLOWED:
            # "That." -> "That I can see.": made up from context, not heard.
            log.info("rejecting a correction that adds words: %r -> %r", text, corrected)
            return done("", True, "cut off", "gemini", None, speaker)
        if out and not _in_script(out, dst):
            return done(out, True, f"translation not in {lang_name(dst)}", "gemini", None, speaker)
        return done(out, unsure, reason, "gemini", corrected, speaker)
    except GeminiUnavailable as e:
        log.warning("interpreter translation falling back to Sarvam: %s", e)
    try:
        out = await sarvam.translate(text[:1000], src, dst, mode="formal", timeout=4.0)
        return done(out, not out.strip(), "", "sarvam")
    except (SarvamError, ValueError) as e:
        log.warning("Sarvam translate failed: %s", e)
        return done("", True, "translation unavailable", "none")
