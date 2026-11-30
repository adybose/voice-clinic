"""Prescription (FR-P1..P3): the doctor's written prescription, and ending the visit."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from clinic_api import speech
from clinic_api.auth import current_doctor
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.deps import get_now
from clinic_api.models import Doctor, Prescription, VisitSummary
from clinic_api.routes.doctor import _owned_appointment

router = APIRouter(prefix="/api/appointments", tags=["prescription"])


class Item(BaseModel):
    medicine: str = Field(max_length=120)
    dose: str = Field(default="", max_length=80)
    timing: str = Field(default="", max_length=80)
    food_relation: str = Field(default="", max_length=80)
    duration: str = Field(default="", max_length=80)

    @field_validator("*", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else ("" if v is None else v)

    @field_validator("medicine")
    @classmethod
    def _medicine(cls, v: str) -> str:
        if not v:
            raise ValueError("each medicine needs a name")
        return v


class PrescriptionIn(BaseModel):
    items: list[Item] = Field(min_length=1, max_length=10)
    advice: str = Field(default="", max_length=1000)
    follow_up_date: date | None = None

    @field_validator("advice", mode="before")
    @classmethod
    def _advice(cls, v):
        return (v or "").strip()


def status_of(rx: Prescription | None) -> str | None:
    if rx is None:
        return None
    if rx.finalised_at is not None:
        return "final"
    return "ready" if rx.patient_lang_text else "draft"


def prescription_out(session: Session, rx: Prescription | None) -> dict | None:
    if rx is None:
        return None
    summary = session.exec(select(VisitSummary).where(VisitSummary.appointment_id == rx.appointment_id)).first()
    return {
        "appointment_id": rx.appointment_id,
        "status": status_of(rx),
        "items": rx.items,
        "advice": rx.advice or "",
        "follow_up_date": rx.follow_up_date.isoformat() if rx.follow_up_date else None,
        "patient_text": rx.patient_lang_text,
        "back_translation": rx.patient_lang_back_en,
        "audio_url": f"/api/appointments/{rx.appointment_id}/prescription/audio" if rx.patient_lang_audio_path else None,
        "summary_en": summary.summary_en if summary else None,
        "summary_patient_lang": summary.summary_patient_lang if summary else None,
        "finalised_at": rx.finalised_at.isoformat() if rx.finalised_at else None,
    }


def get_rx(session: Session, appointment_id: int) -> Prescription | None:
    return session.exec(select(Prescription).where(Prescription.appointment_id == appointment_id)).first()


@router.get("/{appointment_id}/prescription")
def read_prescription(
    appointment_id: int,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
) -> dict | None:
    _owned_appointment(session, appointment_id, doctor)
    return prescription_out(session, get_rx(session, appointment_id))


@router.put("/{appointment_id}/prescription")
def save_prescription(
    appointment_id: int,
    body: PrescriptionIn,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
    settings: Settings = Depends(get_settings),
    now: datetime = Depends(get_now),
) -> dict:
    _owned_appointment(session, appointment_id, doctor)
    if body.follow_up_date and body.follow_up_date < speech.local_dt(now, settings.demo_timezone).date():
        raise HTTPException(422, "The follow-up date is in the past.")
    rx = get_rx(session, appointment_id) or Prescription(appointment_id=appointment_id)
    if rx.finalised_at is not None:
        raise HTTPException(409, "The visit has ended; the prescription can no longer be changed.")
    rx.items = [i.model_dump() for i in body.items]
    rx.advice = body.advice or None
    rx.follow_up_date = body.follow_up_date
    # A changed prescription needs a fresh patient version before the visit can end.
    rx.patient_lang_text = rx.patient_lang_back_en = rx.patient_lang_audio_path = None
    session.add(rx)
    session.commit()
    session.refresh(rx)
    return prescription_out(session, rx)
