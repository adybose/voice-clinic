"""Who spoke, and to whom the translation goes (FR-C5, FR-C9).

The doctor speaks first; after that speakers are assumed to alternate. The
language detected in each utterance (STT language code, else the transcript's
script) overrides that guess when it clearly matches one party's language.
"""

from dataclasses import dataclass

from clinic_api.ai.lang import ENGLISH, HINDI, KANNADA, ODIA, detect_script, normalise_lang

DOCTOR, PATIENT = "doctor", "patient"
INDIAN_LANGS = {HINDI, ODIA, KANNADA}

# Fixed "please repeat" lines, spoken to the same speaker in their own language.
REPEAT_LINE = {
    HINDI: "माफ़ कीजिए, कृपया फिर से बोलिए।",
    ODIA: "କ୍ଷମା କରିବେ, ଦୟାକରି ପୁଣି କୁହନ୍ତୁ।",
    ENGLISH: "Sorry, could you please say that again?",
    KANNADA: "ಕ್ಷಮಿಸಿ, ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.",
}


def other(role: str) -> str:
    return PATIENT if role == DOCTOR else DOCTOR


@dataclass(frozen=True)
class TurnDecision:
    role: str  # who spoke
    role_source: str  # alternation | language_check
    detected_lang: str | None
    speaker_lang: str
    listener_lang: str

    @property
    def listener(self) -> str:
        return other(self.role)


class TurnState:
    def __init__(self, doctor_lang: str, patient_lang: str) -> None:
        self.doctor_lang = doctor_lang
        self.patient_lang = patient_lang
        self.expected = DOCTOR

    def lang_of(self, role: str) -> str:
        return self.doctor_lang if role == DOCTOR else self.patient_lang

    def decide(self, transcript: str, stt_language: str | None) -> TurnDecision:
        """The doctor's language → doctor; the patient's → patient; any other Indian
        language → patient (a patient may slip into another language, e.g. Odia in a
        Hindi visit), translated from the language actually heard."""
        detected = normalise_lang(stt_language) or detect_script(transcript)
        role, source = self.expected, "alternation"
        if detected and self.doctor_lang != self.patient_lang:
            if detected == self.doctor_lang:
                role = DOCTOR
            elif detected == self.patient_lang:
                role = PATIENT
            elif detected in INDIAN_LANGS:
                role = PATIENT
                source = "other_language"
            if role != self.expected and source == "alternation":
                source = "language_check"
        speaker_lang = self.lang_of(role)
        if role == PATIENT and detected in INDIAN_LANGS and detected != self.doctor_lang:
            speaker_lang = detected
        return TurnDecision(role, source, detected, speaker_lang, self.lang_of(other(role)))

    def complete(self, decision: TurnDecision, unsure: bool) -> None:
        """After a relayed turn the other person is expected; after a repeat
        request the same speaker is."""
        self.expected = decision.role if unsure else decision.listener

    def repeat_line(self, decision: TurnDecision) -> str:
        return REPEAT_LINE.get(decision.speaker_lang, REPEAT_LINE[ENGLISH])
