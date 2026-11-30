"""Doctor inbox (T7.2, FR-V3): questions from the post-visit phone line.

Only the doctor whose patient asked sees a question. Open questions need the
doctor; answered ones show what the phone line told the patient from the saved
prescription; the doctor marks either kind done (closed).
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, col, select

from clinic_api import speech
from clinic_api.auth import current_doctor
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.models import Appointment, Doctor, DoctorQuestion, Patient, QuestionStatus, Slot

router = APIRouter(prefix="/api/doctor-questions", tags=["doctor-app"])

STATUSES = {"open": [QuestionStatus.OPEN], "answered": [QuestionStatus.ANSWERED],
            "closed": [QuestionStatus.CLOSED], "all": list(QuestionStatus)}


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


def _row(q: DoctorQuestion, appt: Appointment, slot: Slot, patient: Patient, settings: Settings) -> dict:
    visit = speech.local_dt(slot.start_at, settings.demo_timezone)
    return {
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
    status: str = Query(default="all", pattern="^(open|answered|closed|all)$"),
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


@router.post("/{question_id}/close")
def close_question(
    question_id: int,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    doctor: Doctor = Depends(current_doctor),
) -> dict:
    q = session.get(DoctorQuestion, question_id)
    appt = session.get(Appointment, q.appointment_id) if q and q.appointment_id else None
    slot = session.get(Slot, appt.slot_id) if appt else None
    if q is None or slot is None:
        raise HTTPException(404, "question not found")
    if slot.doctor_id != doctor.id:
        raise HTTPException(403, "This question is for another doctor.")
    q.status = QuestionStatus.CLOSED
    session.add(q)
    session.commit()
    session.refresh(q)
    return _row(q, appt, slot, session.get(Patient, q.patient_id), settings)
