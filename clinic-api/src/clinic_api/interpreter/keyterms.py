"""Recognition hints for Sarvam STT (saaras:v4 accepts at most 50 key terms):
common symptoms, body parts and medicine words a clinic conversation uses."""

import re

KEYTERMS_LIMIT = 50

EN_TERMS = [
    "pain", "fever", "cough", "cold", "throat", "sore throat", "stomach", "stomach ache", "headache", "chest",
    "vomiting", "loose motion", "diarrhoea", "dizziness", "swelling", "inflammation", "tonsils", "infection",
    "tablet", "capsule", "syrup", "injection", "blood pressure", "sugar", "probiotic", "antibiotic",
    "before food", "after food", "twice daily", "three times a day",
]
HI_TERMS = [
    "दर्द", "बुखार", "खांसी", "जुकाम", "गला", "गले में दर्द", "पेट", "पेट दर्द", "सिरदर्द", "छाती",
    "उल्टी", "दस्त", "चक्कर", "सूजन", "गोली", "दवा", "खाना खाने के बाद", "खाना खाने से पहले",
]
OD_TERMS = [
    "ଯନ୍ତ୍ରଣା", "ଜ୍ୱର", "କାଶ", "ଗଳା", "ପେଟ", "ମୁଣ୍ଡ ବିନ୍ଧା", "ବାନ୍ତି", "ଝାଡ଼ା", "ଫୁଲା", "ବଟିକା", "ଔଷଧ",
    "ଖାଇବା ପରେ", "ଖାଇବା ଆଗରୁ",
]
BY_LANG = {"en-IN": EN_TERMS, "hi-IN": HI_TERMS, "od-IN": OD_TERMS}

# Kept for callers that want everything (not sent to STT: hints in another
# language bias recognition into that script, e.g. Hindi fever -> ଜ୍ୱର).
KEYTERMS = EN_TERMS + HI_TERMS + OD_TERMS


def keyterms_for(*langs: str) -> list[str]:
    """Hints only for the languages spoken in this session, at most 50."""
    out: list[str] = []
    for lang in dict.fromkeys(langs):
        out += [t for t in BY_LANG.get(lang, []) if t not in out]
    return out[:KEYTERMS_LIMIT]


def echoes_keyterms(text: str, terms: list[str], min_pieces: int = 3, share: float = 0.6) -> bool:
    """With no words in the audio (a long "aaaa"), the recogniser can read back its
    hint list: "खांसी, जुकाम, गले में दर्द, पेट, …". Such a transcript is a list of our
    terms, not speech."""
    pieces = [p.strip().lower() for p in re.split(r"[,،।.!?]+", text) if p.strip()]
    if len(pieces) < min_pieces:
        return False
    known = {t.lower() for t in terms}
    return sum(p in known for p in pieces) / len(pieces) >= share
