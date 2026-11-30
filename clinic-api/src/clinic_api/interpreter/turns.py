"""Who spoke, and to whom the translation goes (FR-C5, FR-C9).

The doctor speaks first; after that speakers are assumed to alternate. The
language detected in each utterance (STT language code, else the transcript's
script) overrides that guess when it clearly matches one party's language.
"""

from dataclasses import dataclass

import re

from clinic_api.ai.lang import ENGLISH, HINDI, INDIAN_LANGS, KANNADA, ODIA, detect_script, normalise_lang
from clinic_api.names import name_key, same_person

DOCTOR, PATIENT = "doctor", "patient"
FOLLOW_ON_WORDS = 3  # a quick follow-on this short stays with the previous speaker
CONFIDENT = 0.75  # Sarvam language_probability at or above this counts as "spoke"
# Said after the patient's name only by someone else (the doctor): "Aditya ji", "Mr. Aditya".
HONORIFICS = {"ji", "jee", "babu", "sahab", "saheb", "mr", "mrs", "shri", "sri", "जी", "बाबू", "साहब", "श्री", "ଜୀ", "ବାବୁ"}
TITLES_BEFORE = {"mr", "mrs", "shri", "sri", "श्री"}
# Said to the doctor, so only by the patient ("Thank you, doctor", "डॉक्टर साहब, …").
DOCTOR_ADDRESS = {
    "doctor", "doc", "sir", "ma'am", "maam", "madam",
    "डॉक्टर", "डाक्टर", "डॉक्टरजी", "सर", "मैडम",
    "ଡାକ୍ତର", "ଡକ୍ଟର", "ଡାକ୍ତରବାବୁ", "ସାର୍", "ମ୍ୟାଡାମ୍",
}
ADDRESS_HONORIFICS = {"sahab", "saheb", "ji", "babu", "साहब", "जी", "बाबू", "ବାବୁ"}
NOT_VOCATIVE = {"the", "a", "your", "my", "this", "that", "our", "उस", "इस", "आपके", "मेरे"}  # "the doctor will…"
ADDRESS_MAX_WORDS = 8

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
    role_source: str  # first_turn | name | language_check | other_language | alternation
    detected_lang: str | None
    speaker_lang: str
    listener_lang: str
    language_guessed: bool = False
    language_probability: float | None = None

    @property
    def listener(self) -> str:
        return other(self.role)


def heard_language(text: str, stt_language: str | None, probability: float | None) -> tuple[str | None, bool]:
    """(language, guessed). The written script decides when it disagrees with Sarvam's
    code (e.g. code hi-IN, Bengali text); a low probability also makes it a guess."""
    code, script = normalise_lang(stt_language), detect_script(text)
    if code and script and code != script:
        return script, True
    lang = code or script
    guessed = code is None or (probability is not None and probability < CONFIDENT)
    return lang, guessed


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[\s,.!?।॥:;\"'()-]+", text) if w]


class TurnState:
    def __init__(self, doctor_lang: str, patient_lang: str, patient_names: tuple[str, ...] = ()) -> None:
        self.doctor_lang = doctor_lang
        self.patient_lang = patient_lang
        self.expected = DOCTOR
        self.turns_seen = 0
        self._name_keys = [k for k in (name_key(n) for n in patient_names if n) if k]

    @staticmethod
    def addresses_doctor(text: str) -> bool:
        """'Thank you, doctor.', 'Okay doctor, thank you.', 'डॉक्टर साहब, धन्यवाद।': a short
        utterance that begins or ends by addressing the doctor."""
        words = [w.lower() for w in re.split(r"[\s,.!?।॥:;\"()-]+", text) if w]
        if not words or len(words) > ADDRESS_MAX_WORDS:
            return False
        while len(words) > 1 and words[-1] in ADDRESS_HONORIFICS:
            words.pop()
        for i in {0, 1, len(words) - 2, len(words) - 1}:
            if 0 <= i < len(words) and words[i] in DOCTOR_ADDRESS:
                if i > 0 and words[i - 1] in NOT_VOCATIVE:
                    continue
                return True
        return False

    def addresses_patient(self, text: str) -> bool:
        """'Aditya ji', 'आदित्य जी', 'Mr. Aditya', 'Aditya babu': the patient's name with an honorific."""
        if not self._name_keys:
            return False
        words = _words(text)
        for i, w in enumerate(words):
            if not any(same_person(name_key(w), k) for k in self._name_keys):
                continue
            after = words[i + 1].lower() if i + 1 < len(words) else ""
            before = words[i - 1].lower() if i > 0 else ""
            if after in HONORIFICS or before in TITLES_BEFORE:
                return True
        return False

    def lang_of(self, role: str) -> str:
        return self.doctor_lang if role == DOCTOR else self.patient_lang

    def decide(self, transcript: str, stt_language: str | None, probability: float | None = None,
               follow_on: str | None = None) -> TurnDecision:
        """Who spoke (FR-C5):
        1. the first utterance of a session is the doctor's (they are told to speak first);
        2. the patient's name with an honorific ("Aditya ji") is the doctor addressing them;
        3. the doctor's language → doctor; the patient's → patient; any other Indian
           language → patient (a patient may slip into Odia or Bengali);
        4. otherwise alternation.
        A patient's words are translated from the language actually heard."""
        detected, guessed = heard_language(transcript, stt_language, probability)
        role, source = self.expected, "alternation"
        if self.turns_seen == 0:
            role, source = DOCTOR, "first_turn"
        elif self.addresses_patient(transcript):
            role, source = DOCTOR, "name"
        elif self.addresses_doctor(transcript):
            role, source = PATIENT, "addresses_doctor"
        elif (follow_on in (DOCTOR, PATIENT) and len(transcript.split()) <= FOLLOW_ON_WORDS
              and (follow_on == PATIENT or detected in (None, self.doctor_lang))):
            # Started before the previous turn's translation was played: the same person
            # continuing. A patient adds English ("ठीक है डॉक्टर।" … "Thank you."); but a lone
            # word in the patient's language right after the doctor is the patient reacting.
            role, source = follow_on, "follow_on"
        elif detected and self.doctor_lang != self.patient_lang:
            if detected == self.doctor_lang:
                role = DOCTOR
            elif detected == self.patient_lang:
                role = PATIENT
            elif detected in INDIAN_LANGS:
                role = PATIENT
                source = "other_language"
            if role != self.expected and source == "alternation":
                source = "language_check"
        self.turns_seen += 1
        speaker_lang = self.lang_of(role)
        if role == PATIENT and detected in INDIAN_LANGS and detected != self.doctor_lang:
            speaker_lang = detected
        elif role == PATIENT and detected == self.doctor_lang:
            speaker_lang = detected  # the patient said it in the doctor's language (e.g. "Thank you")
        return TurnDecision(role, source, detected, speaker_lang, self.lang_of(other(role)), guessed, probability)

    def complete(self, decision: TurnDecision, unsure: bool) -> None:
        """After a relayed turn the other person is expected; after a repeat
        request the same speaker is."""
        self.expected = decision.role if unsure else decision.listener

    def spoken_lang(self, decision: TurnDecision) -> str:
        """The language to speak *to* this speaker: theirs if we have a voice and lines
        for it, else their session language (e.g. Bengali speech → Hindi reply)."""
        lang = decision.speaker_lang
        return lang if lang in REPEAT_LINE else self.lang_of(decision.role)

    def repeat_line(self, decision: TurnDecision) -> str:
        return REPEAT_LINE[self.spoken_lang(decision)]
