"""Prescription (FR-P1..P3): the doctor's written prescription, and ending the visit."""

import time
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from clinic_api import speech, visit
from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.sarvam import SarvamClient, SarvamError
from clinic_api.auth import current_doctor
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.deps import get_gemini, get_now, get_sarvam
from clinic_api.events import log_event
from clinic_api.models import (
    AppointmentStatus, Doctor, EventKind, InterpreterSession, Patient, Prescription, Turn, VisitSummary,
)
from clinic_api.routes.doctor import _owned_appointment
from clinic_api.rx import prescription_lines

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


# --- end of visit (FR-P3) ---------------------------------------------------------

@router.post("/{appointment_id}/end")
async def end_visit(
    appointment_id: int,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
    settings: Settings = Depends(get_settings),
    gemini: GeminiClient = Depends(get_gemini),
    sarvam: SarvamClient = Depends(get_sarvam),
    now: datetime = Depends(get_now),
) -> dict:
    """Make the patient's version for the doctor to review. Nothing reaches the patient until confirm."""
    t0 = time.monotonic()
    appt, _slot = _owned_appointment(session, appointment_id, doctor)
    rx = get_rx(session, appointment_id)
    lines = prescription_lines(rx)
    if not lines or not rx.items:
        raise HTTPException(409, "Save the prescription first.")
    if rx.finalised_at is not None:
        raise HTTPException(409, "The visit has already ended.")
    patient = session.get(Patient, appt.patient_id)
    lang = speech.speech_lang(appt.language)
    today = speech.local_dt(now, settings.demo_timezone).date()
    follow_up = speech.date_phrase(rx.follow_up_date, today, lang) if rx.follow_up_date else None
    try:
        texts = await visit.build_texts(
            lines=lines, patient_name=speech.who(patient.name or patient.name_en, lang),
            follow_up=follow_up, complaint_en=appt.complaint_en, transcript=_transcript(session, appointment_id),
            lang=lang, gemini=gemini,
        )
    except (GeminiUnavailable, visit.VisitTextError) as e:
        raise HTTPException(503, f"Could not prepare the patient's version ({e}). Please try again.") from e

    rx.patient_lang_text = texts["patient_text"]
    rx.patient_lang_back_en = texts["back_translation"]
    summary = session.exec(select(VisitSummary).where(VisitSummary.appointment_id == appointment_id)).first()
    summary = summary or VisitSummary(appointment_id=appointment_id, summary_en="", summary_patient_lang="")
    summary.summary_en, summary.summary_patient_lang = texts["summary_en"], texts["summary_patient_lang"]

    warning = None
    voice = {"female": settings.interpreter_voice_female, "male": settings.interpreter_voice_male}.get(
        doctor.gender or "", None) or None
    try:
        path = await visit.make_audio(texts["patient_text"], lang, voice, sarvam,
                                      settings.audio_dir / f"rx-{appointment_id}.wav")
        rx.patient_lang_audio_path = str(path)
    except (SarvamError, ValueError) as e:
        rx.patient_lang_audio_path = None
        warning = f"The audio could not be made ({e}); the text is ready. Try again to add audio."
    session.add_all([rx, summary])
    session.commit()
    session.refresh(rx)
    log_event(session, EventKind.TOOL, {"tool": "end_visit", "appointment_id": appointment_id,
                                         "latency_ms": int((time.monotonic() - t0) * 1000),
                                         "audio": rx.patient_lang_audio_path is not None})
    return {**prescription_out(session, rx), "warning": warning}


def _transcript(session: Session, appointment_id: int) -> list[visit.TranscriptLine]:
    rows = session.exec(
        select(Turn).join(InterpreterSession, InterpreterSession.id == Turn.session_id)
        .where(InterpreterSession.appointment_id == appointment_id, Turn.unsure == False)  # noqa: E712
        .order_by(Turn.id)
    ).all()
    out = []
    for t in rows:
        heard = t.corrected_text or t.source_text
        english = heard if t.role == "doctor" else (t.translated_text or heard)
        out.append(visit.TranscriptLine(t.role, english, heard))
    return out


@router.post("/{appointment_id}/end/confirm")
def confirm_end(
    appointment_id: int,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
) -> dict:
    appt, _slot = _owned_appointment(session, appointment_id, doctor)
    rx = get_rx(session, appointment_id)
    if status_of(rx) != "ready":
        raise HTTPException(409, "Prepare and review the patient's version first.")
    rx.finalised_at = datetime.now(UTC)
    appt.status = AppointmentStatus.COMPLETED
    session.add_all([rx, appt])
    session.commit()
    session.refresh(rx)
    log_event(session, EventKind.TOOL, {"tool": "end_visit_confirmed", "appointment_id": appointment_id})
    return prescription_out(session, rx)


@router.get("/{appointment_id}/prescription/audio")
def prescription_audio(
    appointment_id: int,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
) -> FileResponse:
    _owned_appointment(session, appointment_id, doctor)
    rx = get_rx(session, appointment_id)
    if rx is None or not rx.patient_lang_audio_path or not Path(rx.patient_lang_audio_path).exists():
        raise HTTPException(404, "No prescription audio yet.")
    return FileResponse(rx.patient_lang_audio_path, media_type="audio/wav", filename=f"prescription-{appointment_id}.wav")
