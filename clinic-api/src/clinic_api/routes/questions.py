"""Doctor inbox (T7.2, FR-V3): questions from the post-visit phone line.

Only the doctor whose patient asked sees a question. Open questions need the
doctor; answered ones show what the phone line told the patient from the saved
prescription; the doctor marks either kind done (closed).
"""

from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import object_session
from sqlmodel import Session, col, select

from clinic_api import reply as reply_flow
from clinic_api import speech
from clinic_api.ai.gemini import GeminiClient
from clinic_api.auth import current_doctor
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.deps import get_dograh, get_gemini, get_sms_sender
from clinic_api.dograh import DograhClient
from clinic_api.events import log_event
from clinic_api.models import (
    Appointment, Doctor, DoctorQuestion, EventKind, Patient, QuestionReply, QuestionStatus, ReplyStatus, Slot,
)
from clinic_api.notify.sms import SmsSender
from clinic_api.visit import VisitTextError

router = APIRouter(prefix="/api/doctor-questions", tags=["doctor-app"])

STATUSES = {"open": [QuestionStatus.OPEN], "answered": [QuestionStatus.ANSWERED],
            "closed": [QuestionStatus.CLOSED], "replied": [QuestionStatus.REPLIED], "all": list(QuestionStatus)}


def _owned_rows(session: Session, doctor: Doctor, statuses: list[str], appointment_id: int | None = None):
    query = (
        select(DoctorQuestion, Appointment, Slot, Patient)
        .join(Appointment, Appointment.id == DoctorQuestion.appointment_id)
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Patient, Patient.id == DoctorQuestion.patient_id)
        .where(Slot.doctor_id == doctor.id)
        .where(col(DoctorQuestion.status).in_(statuses))
    )
    if appointment_id is not None:
        query = query.where(DoctorQuestion.appointment_id == appointment_id)
    return session.exec(query.order_by(col(DoctorQuestion.urgent).desc(), col(DoctorQuestion.id).desc())).all()


def _reply(r: QuestionReply | None) -> dict | None:
    if r is None:
        return None
    return {"status": r.status, "language": r.language, "text_en": r.text_en, "text_patient": r.text_patient,
            "back_en": r.back_en, "call_seconds": r.call_seconds, "call_error": r.call_error,
            "sms_status": r.sms_status}


def _row(q: DoctorQuestion, appt: Appointment, slot: Slot, patient: Patient, settings: Settings) -> dict:
    visit = speech.local_dt(slot.start_at, settings.demo_timezone)
    session = object_session(q)
    reply = session.exec(select(QuestionReply).where(QuestionReply.question_id == q.id)).first() if session else None
    return {
        "reply": _reply(reply),
        "id": q.id,
        "created_at": q.created_at.isoformat() if isinstance(q.created_at, datetime) else q.created_at,
        "status": q.status,
        "urgent": bool(q.urgent),
        "question_en": q.question_en,
        "question_original": q.question_original,
        "answer_given": q.answer_given,
        "patient": {"name": patient.name_en or patient.name, "name_original": patient.name},
        "appointment": {"id": appt.id, "date": visit.date().isoformat(), "token": appt.token},
    }


@router.get("")
def list_questions(
    status: str = Query(default="all", pattern="^(open|answered|closed|replied|all)$"),
    appointment_id: int | None = None,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    doctor: Doctor = Depends(current_doctor),
) -> list[dict]:
    return [_row(*r, settings) for r in _owned_rows(session, doctor, STATUSES[status], appointment_id)]


@router.get("/count")
def open_count(session: Session = Depends(get_session), doctor: Doctor = Depends(current_doctor)) -> dict:
    rows = _owned_rows(session, doctor, [QuestionStatus.OPEN])
    return {"open": len(rows), "urgent": sum(1 for q, *_ in rows if q.urgent)}


def _owned(session: Session, question_id: int, doctor: Doctor) -> tuple[DoctorQuestion, Appointment, Slot]:
    q = session.get(DoctorQuestion, question_id)
    appt = session.get(Appointment, q.appointment_id) if q and q.appointment_id else None
    slot = session.get(Slot, appt.slot_id) if appt else None
    if q is None or slot is None:
        raise HTTPException(404, "question not found")
    if slot.doctor_id != doctor.id:
        raise HTTPException(403, "This question is for another doctor.")
    return q, appt, slot


class ReplyRequest(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a reply first.")
        if len(v) > 1000:
            raise ValueError("Keep the reply under 1000 characters.")
        return v


@router.post("/{question_id}/reply/preview")
async def preview_reply(
    question_id: int,
    req: ReplyRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    gemini: GeminiClient = Depends(get_gemini),
    doctor: Doctor = Depends(current_doctor),
) -> dict:
    """Translate the doctor's reply and back-translate it for checking; saved as a draft."""
    q, appt, slot = _owned(session, question_id, doctor)
    patient = session.get(Patient, q.patient_id)
    existing = session.exec(select(QuestionReply).where(QuestionReply.question_id == q.id)).first()
    if existing is not None and existing.status != ReplyStatus.DRAFT:
        raise HTTPException(409, "This reply was already sent.")
    lang = reply_flow.patient_lang(patient)
    try:
        text, back = await reply_flow.translate_reply(req.text, lang, gemini)
    except VisitTextError as e:
        raise HTTPException(503, f"Could not prepare the reply: {e}. Please try again.") from e
    r = existing or QuestionReply(question_id=q.id, language=lang, text_en="", text_patient="", back_en="")
    r.language, r.text_en, r.text_patient, r.back_en = lang, req.text, text, back
    session.add(r)
    session.commit()
    return _row(q, appt, slot, patient, settings)


@router.post("/{question_id}/reply/confirm")
def confirm_reply(
    question_id: int,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    dograh: DograhClient = Depends(get_dograh),
    sender: SmsSender | None = Depends(get_sms_sender),
    doctor: Doctor = Depends(current_doctor),
) -> dict:
    """Save the reviewed reply, then call the patient (and SMS) in the background."""
    q, appt, slot = _owned(session, question_id, doctor)
    r = session.exec(select(QuestionReply).where(QuestionReply.question_id == q.id)).first()
    if r is None:
        raise HTTPException(409, "Preview the reply first.")
    if r.status != ReplyStatus.DRAFT:
        raise HTTPException(409, "This reply was already sent.")
    r.status, r.confirmed_at = ReplyStatus.CALLING, datetime.now(UTC)
    q.status = QuestionStatus.REPLIED
    session.add(r)
    session.add(q)
    session.commit()
    log_event(session, EventKind.CALL, {"event": "doctor_reply_confirmed", "question_id": q.id,
                                        "appointment_id": appt.id, "language": r.language})
    background.add_task(reply_flow.place_call, r.id, settings, dograh, sender)
    return _row(q, appt, slot, session.get(Patient, q.patient_id), settings)


@router.post("/{question_id}/close")
def close_question(
    question_id: int,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    doctor: Doctor = Depends(current_doctor),
) -> dict:
    q, appt, slot = _owned(session, question_id, doctor)
    q.status = QuestionStatus.CLOSED
    session.add(q)
    session.commit()
    session.refresh(q)
    return _row(q, appt, slot, session.get(Patient, q.patient_id), settings)
