"""English versions of the booking answers for the doctor (who reads only English):
the patient's name in Latin letters and the 'since when' and 'current medicines'
answers translated with their question as context. One Gemini live call; Sarvam
transliterate and translate as fallbacks."""

import logging
from dataclasses import dataclass

from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.lang import ENGLISH, detect_script, lang_name
from clinic_api.ai.sarvam import SarvamClient, SarvamError
from clinic_api.triage import translate_or_none

log = logging.getLogger(__name__)


@dataclass
class EnglishDetails:
    name_en: str | None
    since_when_en: str | None
    current_medicines_en: str | None
    source: str = "gemini"
    gender: str | None = None  # female | male, guessed from the name


SCHEMA = {
    "type": "object",
    "properties": {
        "name_en": {"type": "string"},
        "since_when_en": {"type": "string"},
        "current_medicines_en": {"type": "string"},
        "gender": {"type": "string", "enum": ["female", "male", "unknown"]},
    },
    "required": ["name_en", "since_when_en", "current_medicines_en", "gender"],
}

SYSTEM = (
    "You prepare a hospital booking for a doctor who reads only English. "
    "name_en: the patient's name written in Latin letters (transliterate, never translate the meaning), "
    "with each word capitalised. "
    "since_when_en: the patient's answer to 'Since when has this problem been there?', translated to short plain English. "
    "current_medicines_en: the patient's answer to 'Are you taking any medicines now?', translated to short plain English; "
    "in Hindi and Odia people say they 'eat' a medicine (दवा खाना, ଔଷଧ ଖାଇବା), which means taking it. "
    "gender: the patient's likely gender judged only from the name (female, male, or unknown if the name does not tell). "
    "Translate faithfully, add nothing, and return an empty string for an empty field."
)


def _latin(name: str) -> bool:
    return detect_script(name) == ENGLISH


def _clean(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


async def english_details(
    name: str | None,
    since_when: str | None,
    current_medicines: str | None,
    language: str,
    gemini: GeminiClient,
    sarvam: SarvamClient,
) -> EnglishDetails:
    name = (name or "").strip()
    latin_name = name if name and _latin(name) else None
    if not any([name, since_when, current_medicines]):
        return EnglishDetails(None, None, None, source="none")
    prompt = (
        f"Language: {lang_name(language)}\n"
        f"Patient's name: {name}\n"
        f"Since when: {since_when or ''}\n"
        f"Current medicines: {current_medicines or ''}"
    )
    try:
        res = await gemini.generate_json(prompt, system=SYSTEM, schema=SCHEMA, live=True)
        data = res.data if isinstance(res.data, dict) else {}
        gender = data.get("gender")
        return EnglishDetails(
            latin_name or _clean(data.get("name_en")),
            _clean(data.get("since_when_en")) if since_when else None,
            _clean(data.get("current_medicines_en")) if current_medicines else None,
            gender=gender if gender in ("female", "male") else None,
        )
    except GeminiUnavailable as e:
        log.warning("english details falling back to Sarvam: %s", e)
    name_en = latin_name
    if name and not latin_name:
        try:
            name_en = (await sarvam.transliterate(name, language)).title()
        except SarvamError as e:
            log.warning("sarvam transliterate failed: %s", e)
    return EnglishDetails(
        name_en,
        await translate_or_none(since_when, language, sarvam),
        await translate_or_none(current_medicines, language, sarvam),
        source="sarvam",
    )
