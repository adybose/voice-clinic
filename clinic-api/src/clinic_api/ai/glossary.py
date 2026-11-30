"""Fixed medical terms per language, used in translation prompts (FR-C8).

Plain spoken words a patient with little schooling uses. Hindi first; the Odia
and Kannada lists need review by a native speaker before the demo.
"""

from clinic_api.ai.lang import ENGLISH, HINDI, KANNADA, ODIA

TERMS: dict[str, dict[str, str]] = {
    "tablet": {ENGLISH: "tablet", HINDI: "गोली", ODIA: "ବଟିକା", KANNADA: "ಮಾತ್ರೆ"},
    "capsule": {ENGLISH: "capsule", HINDI: "कैप्सूल", ODIA: "କ୍ୟାପସୁଲ", KANNADA: "ಕ್ಯಾಪ್ಸೂಲ್"},
    "syrup": {ENGLISH: "syrup", HINDI: "पीने वाली दवा", ODIA: "ପିଇବା ଔଷଧ", KANNADA: "ಕುಡಿಯುವ ಔಷಧಿ"},
    "injection": {ENGLISH: "injection", HINDI: "सुई", ODIA: "ଛୁଞ୍ଚି", KANNADA: "ಸೂಜಿ ಮದ್ದು"},
    "before food": {ENGLISH: "before food", HINDI: "खाना खाने से पहले", ODIA: "ଖାଇବା ଆଗରୁ", KANNADA: "ಊಟಕ್ಕೆ ಮೊದಲು"},
    "after food": {ENGLISH: "after food", HINDI: "खाना खाने के बाद", ODIA: "ଖାଇବା ପରେ", KANNADA: "ಊಟದ ನಂತರ"},
    "morning": {ENGLISH: "morning", HINDI: "सुबह", ODIA: "ସକାଳ", KANNADA: "ಬೆಳಿಗ್ಗೆ"},
    "afternoon": {ENGLISH: "afternoon", HINDI: "दोपहर", ODIA: "ମଧ୍ୟାହ୍ନ", KANNADA: "ಮಧ್ಯಾಹ್ನ"},
    "night": {ENGLISH: "night", HINDI: "रात", ODIA: "ରାତି", KANNADA: "ರಾತ್ರಿ"},
    "days": {ENGLISH: "days", HINDI: "दिन", ODIA: "ଦିନ", KANNADA: "ದಿನ"},
    "dizziness": {ENGLISH: "dizziness", HINDI: "चक्कर आना", ODIA: "ମୁଣ୍ଡ ବୁଲାଇବା", KANNADA: "ತಲೆ ಸುತ್ತು"},
    "fever": {ENGLISH: "fever", HINDI: "बुखार", ODIA: "ଜ୍ୱର", KANNADA: "ಜ್ವರ"},
    "pain": {ENGLISH: "pain", HINDI: "दर्द", ODIA: "ଯନ୍ତ୍ରଣା", KANNADA: "ನೋವು"},
    "blood pressure": {ENGLISH: "blood pressure", HINDI: "बीपी", ODIA: "ରକ୍ତଚାପ", KANNADA: "ರಕ್ತದೊತ್ತಡ"},
    "blood pressure medicine": {ENGLISH: "blood pressure medicine", HINDI: "बीपी की दवा", ODIA: "ରକ୍ତଚାପ ଔଷଧ", KANNADA: "ರಕ್ತದೊತ್ತಡದ ಮಾತ್ರೆ"},
    "sugar (diabetes)": {ENGLISH: "sugar (diabetes)", HINDI: "शुगर की बीमारी", ODIA: "ମଧୁମେହ", KANNADA: "ಸಕ್ಕರೆ ಕಾಯಿಲೆ"},
    "follow-up visit": {ENGLISH: "follow-up visit", HINDI: "दोबारा दिखाने आना", ODIA: "ପୁଣି ଦେଖାଇବାକୁ ଆସିବା", KANNADA: "ಮತ್ತೆ ತೋರಿಸಲು ಬರುವುದು"},
}

LANGUAGES = (ENGLISH, HINDI, ODIA, KANNADA)


def terms_for(lang: str) -> dict[str, str]:
    """English key → term in `lang`."""
    return {key: forms[lang] for key, forms in TERMS.items() if lang in forms}


def glossary_text(source: str, target: str, text: str | None = None) -> str:
    """One 'source = target' line per term, for a translation prompt. With `text`,
    only the terms that occur in it (shorter prompts, faster live translation)."""
    haystack = text.lower() if text is not None else None
    lines = []
    for forms in TERMS.values():
        if source in forms and target in forms:
            if haystack is not None and forms[source].lower() not in haystack:
                continue
            lines.append(f"{forms[source]} = {forms[target]}")
    return "\n".join(lines)
