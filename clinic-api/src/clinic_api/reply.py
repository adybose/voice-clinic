"""The doctor's reply to a post-visit question (T7.3).

1. Preview: the English reply is translated into the patient's language (translation
   only) with an independent English back-translation for the doctor to check.
2. Confirm: the reply is saved and the patient is called by a Dograh agent that reads
   it out; an SMS with the same text always follows - after the call ends, or at once
   when the call cannot be placed. No second call attempt.
"""

import asyncio
import logging
from datetime import UTC, datetime

from sqlmodel import Session, select

from clinic_api import speech
from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.glossary import glossary_text
from clinic_api.ai.lang import ENGLISH, ODIA, detect_script, lang_name
from clinic_api.config import Settings
from clinic_api.db import get_engine
from clinic_api.dograh import DograhClient, DograhError
from clinic_api.events import log_event
from clinic_api.models import DoctorQuestion, EventKind, EventLog, Patient, QuestionReply, ReplyStatus
from clinic_api.notify.sms import SmsSender, deliver_sms
from clinic_api.visit import VisitTextError, make_back_translation

log = logging.getLogger(__name__)
_pending: set[asyncio.Task] = set()  # SMS safety timers, kept alive until they finish

SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


def translate_prompt(lang: str) -> str:
    respectful = "ଆପଣ" if lang == ODIA else "आप"
    return (
        f"Translate a doctor's written reply to a patient's question into plain spoken {lang_name(lang)} for a "
        "person with little schooling. It will be read aloud on a phone call and sent by SMS. Translate only: keep "
        "every instruction, number and time exactly, never add advice, warnings, reassurance or explanation, never "
        f"leave anything out. Respectful form ({respectful}), no English words, numbers as words. Fixed terms:\n"
        f"{glossary_text(ENGLISH, lang)}"
    )


async def translate_reply(text_en: str, lang: str, gemini: GeminiClient) -> tuple[str, str]:
    """(patient-language text, English back-translation)."""
    try:
        res = await gemini.generate_json(text_en, system=translate_prompt(lang), schema=SCHEMA)
    except GeminiUnavailable as e:
        raise VisitTextError("translation unavailable") from e
    text = str((res.data or {}).get("text") or "").strip() if isinstance(res.data, dict) else ""
    if not text or detect_script(text) != lang:
        raise VisitTextError(f"the reply did not come back in {lang_name(lang)}")
    return text, await make_back_translation(text, lang, gemini)


def patient_lang(patient: Patient) -> str:
    return speech.speech_lang(patient.language)


def call_context(settings: Settings, q: DoctorQuestion, r: QuestionReply, patient: Patient) -> dict:
    hospital = settings.hospital_name_for(r.language)
    return {
        "question_id": q.id,
        "patient_name": patient.name or "",
        "hospital_name": hospital,
        "caller_number": patient.phone,  # ask_doctor's preset reads it, as on inbound calls
        "reply_text": r.text_patient,
        "reply_say": speech.reply_call_say(name=patient.name, hospital=hospital, question=q.question_original,
                                           reply=r.text_patient, lang=r.language),
        "household": patient.name or "",
    }


def _load(session: Session, reply_id: int) -> tuple[QuestionReply, DoctorQuestion, Patient]:
    r = session.get(QuestionReply, reply_id)
    q = session.get(DoctorQuestion, r.question_id)
    return r, q, session.get(Patient, q.patient_id)


async def place_call(reply_id: int, settings: Settings, dograh: DograhClient, sender: SmsSender | None) -> None:
    """Background: call the patient; on failure send the SMS at once; else wait for the
    call's webhook, with a safety timer that sends the SMS if it never comes."""
    with Session(get_engine()) as session:
        r, q, patient = _load(session, reply_id)
        agent = settings.dograh_reply_agent_od if r.language == ODIA else settings.dograh_reply_agent_hi
        context = call_context(settings, q, r, patient)
        phone = patient.phone
    try:
        run_id = await dograh.start_call(agent, phone, context)
    except DograhError as e:
        log.warning("reply call for question %s not placed: %s", r.question_id, e)
        with Session(get_engine()) as session:
            r = session.get(QuestionReply, reply_id)
            r.status, r.call_error, r.finished_at = ReplyStatus.CALL_FAILED, str(e)[:300], datetime.now(UTC)
            session.add(r)
            session.commit()
            log_event(session, EventKind.CALL, {"event": "reply_call_failed", "question_id": r.question_id,
                                                "appointment_id": q.appointment_id, "error": str(e)[:300]})
        send_sms(reply_id, settings, sender)
        return
    with Session(get_engine()) as session:
        r = session.get(QuestionReply, reply_id)
        r.status, r.call_run_id = ReplyStatus.CALLING, run_id
        session.add(r)
        session.commit()
        log_event(session, EventKind.CALL, {"event": "reply_call_placed", "question_id": r.question_id,
                                            "appointment_id": q.appointment_id, "workflow_run_id": run_id,
                                            "phone": phone})
    task = asyncio.create_task(_sms_safety_net(reply_id, settings, sender))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def _sms_safety_net(reply_id: int, settings: Settings, sender: SmsSender | None) -> None:
    await asyncio.sleep(settings.reply_sms_fallback_secs)
    with Session(get_engine()) as session:
        r = session.get(QuestionReply, reply_id)
        if r is None or r.status != ReplyStatus.CALLING:
            return
        r.status, r.finished_at = ReplyStatus.NOT_REACHED, datetime.now(UTC)
        r.call_error = "no report from the call"
        session.add(r)
        session.commit()
    send_sms(reply_id, settings, sender)


def call_finished(question_id: int, seconds: float | None, settings: Settings, sender: SmsSender | None) -> QuestionReply | None:
    """The reply call's webhook: answered if it lasted, then the SMS (once)."""
    with Session(get_engine()) as session:
        r = session.exec(select(QuestionReply).where(QuestionReply.question_id == question_id)).first()
        if r is None or r.status == ReplyStatus.DRAFT:
            return None
        if r.status == ReplyStatus.CALLING:
            r.call_seconds = int(seconds or 0)
            r.status = ReplyStatus.CALLED if (seconds or 0) > 0 else ReplyStatus.NOT_REACHED
            r.finished_at = datetime.now(UTC)
            session.add(r)
            session.commit()
        reply_id = r.id
    send_sms(reply_id, settings, sender)
    with Session(get_engine()) as session:
        return session.get(QuestionReply, reply_id)


def send_sms(reply_id: int, settings: Settings, sender: SmsSender | None) -> None:
    """The reply by SMS, at most once per reply."""
    with Session(get_engine()) as session:
        r, q, patient = _load(session, reply_id)
        if r.sms_status is not None:
            return
        text = speech.reply_sms(name=patient.name, hospital=settings.hospital_name_for(r.language),
                                reply=r.text_patient, lang=r.language)
        event = log_event(session, EventKind.SMS, {"to": patient.phone, "appointment_id": q.appointment_id,
                                                   "question_id": q.id, "language": r.language, "text": text,
                                                   "status": "queued", "kind": "doctor_reply"})
        r.sms_status = "queued"
        session.add(r)
        session.commit()
        event_id = event.id
    deliver_sms(event_id, sender)
    with Session(get_engine()) as session:
        status = session.get(EventLog, event_id).payload.get("status")
        r = session.get(QuestionReply, reply_id)
        r.sms_status = status
        session.add(r)
        session.commit()
