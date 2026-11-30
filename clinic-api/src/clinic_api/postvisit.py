"""Post-visit questions on the phone line (FR-V3).

A question is answered only when the answer is written in the saved prescription
or the visit summary; the model may only restate it in plain words. Anything else
goes to the doctor's inbox. Red flags are checked first and always win.
"""

import logging
from dataclasses import dataclass

from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.glossary import glossary_text
from clinic_api.ai.lang import ENGLISH, ODIA, detect_script, lang_name
from clinic_api.models import Prescription, VisitSummary
from clinic_api.rx import prescription_lines

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {"answerable": {"type": "boolean"}, "answer": {"type": "string"}},
    "required": ["answerable", "answer"],
}


def system_prompt(lang: str) -> str:
    name = lang_name(lang)
    respectful = "ଆପଣ" if lang == ODIA else "आप"
    return (
        "You answer a patient's question on a hospital phone line using ONLY the saved records below: the "
        "prescription the doctor wrote, the same prescription as told to the patient, and the visit summary. "
        "answerable=true only if the exact answer is written in these records (which medicine, how much, when, "
        "with or before food, how many days, the advice, the follow-up date). Then put in answer one or two short "
        f"sentences in plain spoken {name}, respectful form ({respectful}), no English words, restating only what "
        "the records say. Never add a medicine, dose, timing, warning, advice, reassurance or explanation, never "
        "guess, never say whether something is serious or safe. For anything else (new symptoms, side effects, "
        "other medicines, food or drink not mentioned, whether to stop or change a medicine) set answerable=false "
        f"and answer empty. Fixed terms:\n{glossary_text(ENGLISH, lang)}"
    )


def record_text(rx: Prescription, summary: VisitSummary | None) -> str:
    parts = ["Prescription written by the doctor (English):", *prescription_lines(rx)]
    if rx.patient_lang_text:
        parts += ["", "The same prescription as told to the patient:", rx.patient_lang_text]
    if summary is not None:
        parts += ["", "Visit summary:", summary.summary_en, summary.summary_patient_lang]
    return "\n".join(parts)


@dataclass
class Answer:
    text: str | None  # None: not answerable from the record
    reason: str


async def answer_from_record(question: str, lang: str, rx: Prescription, summary: VisitSummary | None,
                             gemini: GeminiClient) -> Answer:
    try:
        res = await gemini.generate_json(
            f"{record_text(rx, summary)}\n\nThe patient's question ({lang_name(lang)}): {question}",
            system=system_prompt(lang), schema=SCHEMA, live=True,
        )
    except GeminiUnavailable as e:
        log.warning("post-visit answer unavailable: %s", e)
        return Answer(None, "answering unavailable")
    data = res.data if isinstance(res.data, dict) else {}
    answer = str(data.get("answer") or "").strip()
    if not data.get("answerable") or not answer:
        return Answer(None, "not in the prescription")
    if detect_script(answer) != lang:
        return Answer(None, f"answer not in {lang_name(lang)}")
    return Answer(answer, "")
