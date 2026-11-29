"""Red-flag check and department mapping for a complaint (FR-B3, FR-B4, FR-B6).

A complaint is an emergency if a keyword list matches OR Gemini flags it; a
keyword hit can never be overruled. One Gemini call also picks the department
(fixed list, default General Medicine) and gives the English complaint. The
result is cached per complaint so check_red_flags and book_appointment share
one call.
"""

import logging
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field

from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.lang import ENGLISH, lang_name
from clinic_api.ai.sarvam import SarvamClient, SarvamError
from clinic_api.models import Department

log = logging.getLogger(__name__)

RED_FLAGS = (
    "chest pain",
    "breathlessness",
    "unconsciousness",
    "heavy bleeding",
    "seizure",
    "bleeding in pregnancy",
)

# Hindi (Devanagari and romanised), Odia and English phrases. Matched after
# normalisation: lower case, nukta removed, chandrabindu → anusvara.
KEYWORDS: dict[str, list[str]] = {
    "chest pain": [
        "chest pain", "pain in chest", "pain in my chest",
        "सीने में दर्द", "सीने मे दर्द", "छाती में दर्द", "छाती मे दर्द", "सीने में दबाव", "छाती में दबाव", "सीने में जलन और दर्द",
        "seene mein dard", "seene me dard", "chhati mein dard", "chhati me dard", "chati me dard",
        "ଛାତି ଯନ୍ତ୍ରଣା", "ଛାତିରେ ଯନ୍ତ୍ରଣା", "ଛାତି ବିନ୍ଧା", "ଛାତିରେ ବିନ୍ଧା", "ଛାତି ବିନ୍ଧୁଛି",
    ],
    "breathlessness": [
        "breathless", "can't breathe", "cannot breathe", "shortness of breath", "difficulty breathing", "trouble breathing",
        "सांस नहीं", "सांस फूल", "सांस लेने में", "दम घुट", "दम फूल",
        "saans nahi", "sans nahi", "saans phool", "saans lene mein", "sans lene me",
        "ନିଶ୍ୱାସ ନେବାରେ", "ନିଶ୍ୱାସ ନେଇ ପାରୁ", "ନିଶ୍ୱାସ ନେଇପାରୁ", "ଶ୍ୱାସ କଷ୍ଟ", "ଶ୍ୱାସକଷ୍ଟ", "ନିଶ୍ୱାସ ରୁନ୍ଧି",
    ],
    "unconsciousness": [
        "unconscious", "fainted", "passed out", "not responding",
        "बेहोश", "होश नहीं", "होश में नहीं",
        "behosh", "hosh nahi",
        "ବେହୋସ", "ଚେତା ନାହିଁ", "ଚେତାଶୂନ୍ୟ", "ଚେତା ହରାଇ",
    ],
    "heavy bleeding": [
        "heavy bleeding", "bleeding a lot", "lot of blood", "bleeding heavily", "won't stop bleeding",
        "बहुत खून", "ज्यादा खून", "खून बह रहा", "खून नहीं रुक", "खून बंद नहीं",
        "bahut khoon", "khoon beh", "khoon nahi ruk",
        "ବହୁତ ରକ୍ତ", "ରକ୍ତ ବନ୍ଦ ହେଉନି", "ରକ୍ତ ବନ୍ଦ ହେଉ ନାହିଁ", "ରକ୍ତସ୍ରାବ",
    ],
    "seizure": [
        "seizure", "fits", "convulsion",
        "दौरा पड़", "दौरे पड़", "दौरा आ", "मिर्गी", "झटके आ",
        "daura pad", "daure pad", "mirgi",
        "ମୃଗୀ", "ମିର୍ଗି", "ଝଟକା",
    ],
}
# Bleeding in pregnancy = a pregnancy word AND a bleeding word anywhere in the complaint.
PREGNANCY_WORDS = ["pregnan", "गर्भ", "पेट से हूं", "पेट से है", "प्रेगनेंट", "garbh", "ଗର୍ଭ", "ପେଟରେ ପିଲା"]
BLEEDING_WORDS = ["bleed", "blood", "खून", "रक्त", "khoon", "ରକ୍ତ"]

_LATIN = re.compile(r"[a-z]")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return text.replace("़", "").replace("ँ", "ं")


def _contains(haystack: str, phrase: str) -> bool:
    phrase = normalise(phrase)
    if _LATIN.search(phrase):
        return re.search(r"\b" + re.escape(phrase), haystack) is not None
    return phrase in haystack


def keyword_flags(complaint: str) -> list[str]:
    text = normalise(complaint)
    hits = [flag for flag, phrases in KEYWORDS.items() if any(_contains(text, p) for p in phrases)]
    if any(_contains(text, w) for w in PREGNANCY_WORDS) and any(_contains(text, w) for w in BLEEDING_WORDS):
        hits.append("bleeding in pregnancy")
    return hits


@dataclass
class Triage:
    is_emergency: bool
    reason: str
    department: str
    complaint_en: str | None
    keyword_hits: list[str] = field(default_factory=list)
    source: str = "gemini"  # gemini | keywords
    latency_ms: int | None = None


SCHEMA = {
    "type": "object",
    "properties": {
        "is_emergency": {"type": "boolean"},
        "reason": {"type": "string"},
        "department": {"type": "string", "enum": [d.value for d in Department]},
        "complaint_en": {"type": "string"},
    },
    "required": ["is_emergency", "reason", "department", "complaint_en"],
}

SYSTEM = (
    "You sort patient complaints for a hospital phone booking line. You never diagnose or advise. "
    "is_emergency is true only if the complaint describes one of: " + ", ".join(RED_FLAGS) + ". "
    "reason: the matching red flag in a few English words, or empty. "
    "department: the one department that should see the patient; General Medicine when unsure, "
    "Paediatrics when the patient is a child. "
    "complaint_en: a faithful English translation of the complaint, adding nothing."
)

_CACHE: OrderedDict[tuple[str, str], Triage] = OrderedDict()
_CACHE_SIZE = 256


def clear_cache() -> None:
    _CACHE.clear()


async def classify(complaint: str, language: str, gemini: GeminiClient, sarvam: SarvamClient) -> Triage:
    key = (normalise(complaint).strip(), language)
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return _CACHE[key]

    hits = keyword_flags(complaint)
    try:
        res = await gemini.generate_json(
            f"Complaint in {lang_name(language)}: {complaint}", system=SYSTEM, schema=SCHEMA, live=True
        )
        data = res.data if isinstance(res.data, dict) else {}
        dept = data.get("department")
        triage = Triage(
            is_emergency=bool(hits) or bool(data.get("is_emergency")),
            reason=", ".join(hits) if hits else str(data.get("reason") or ""),
            department=dept if dept in {d.value for d in Department} else Department.GENERAL_MEDICINE.value,
            complaint_en=(data.get("complaint_en") or None),
            keyword_hits=hits,
            latency_ms=res.latency_ms,
        )
    except GeminiUnavailable as e:
        log.warning("triage falling back to keywords: %s", e)
        triage = Triage(
            is_emergency=bool(hits),
            reason=", ".join(hits),
            department=Department.GENERAL_MEDICINE.value,
            complaint_en=await translate_or_none(complaint, language, sarvam),
            keyword_hits=hits,
            source="keywords",
        )
        return triage  # not cached: retry Gemini next time

    _CACHE[key] = triage
    if len(_CACHE) > _CACHE_SIZE:
        _CACHE.popitem(last=False)
    return triage


async def translate_or_none(text: str | None, language: str, sarvam: SarvamClient) -> str | None:
    if not text or not text.strip():
        return None
    if language == ENGLISH:
        return text
    try:
        return await sarvam.translate(text[:1000], language, ENGLISH)
    except (SarvamError, ValueError) as e:
        log.warning("sarvam translate failed: %s", e)
        return None
