"""Read endpoints for the doctor app (FR-C1, FR-C2)."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from clinic_api import booking, speech
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.deps import get_now
from clinic_api.models import Appointment, Doctor, EventLog, Patient, Slot

router = APIRouter(prefix="/api", tags=["doctor-app"])


def _doctor(d: Doctor) -> dict:
    return {"id": d.id, "name": d.name, "department": d.department, "language": d.language}


def _appointment(appt: Appointment, slot: Slot, patient: Patient, settings: Settings) -> dict:
    start = speech.local_dt(slot.start_at, settings.demo_timezone)
    return {
        "id": appt.id,
        "token": appt.token,
        "date": start.date().isoformat(),
        "time": start.strftime("%H:%M"),
        "status": appt.status,
        "department": appt.department,
        "patient": {"name": patient.name, "age": patient.age, "language": appt.language},
        "complaint_en": appt.complaint_en,
        "complaint_original": appt.complaint_original,
    }


PHONE_KEYS = {"phone", "to", "from_number", "caller_number"}


def mask_phone(phone: str) -> str:
    return f"••••{phone[-4:]}" if len(phone) > 4 else "••••"


def _mask(value):
    """Mask phone numbers anywhere in an event payload before it leaves the API."""
    if isinstance(value, dict):
        return {k: mask_phone(v) if k in PHONE_KEYS and isinstance(v, str) else _mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def _event(e: EventLog) -> dict:
    return {"id": e.id, "kind": e.kind, "created_at": e.created_at.isoformat(), "payload": _mask(e.payload)}


@router.get("/doctors")
def list_doctors(session: Session = Depends(get_session)) -> list[dict]:
    return [_doctor(d) for d in session.exec(select(Doctor).order_by(Doctor.department, Doctor.id)).all()]


@router.get("/doctors/{doctor_id}/appointments")
def doctor_appointments(
    doctor_id: int,
    day: date | None = Query(default=None, alias="date"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    now: datetime = Depends(get_now),
) -> dict:
    doctor = session.get(Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(404, "doctor not found")
    day = day or speech.local_dt(now, settings.demo_timezone).date()
    start, end = booking.local_day_bounds(day, settings.demo_timezone)
    rows = session.exec(
        select(Appointment, Slot, Patient)
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(Slot.doctor_id == doctor_id, Slot.start_at >= start, Slot.start_at < end)
        .order_by(Slot.start_at)
    ).all()
    return {
        "doctor": _doctor(doctor),
        "date": day.isoformat(),
        "appointments": [_appointment(a, s, p, settings) for a, s, p in rows],
    }


def appointment_events(session: Session, appointment_id: int, kind: str | None = None, limit: int = 50) -> list[EventLog]:
    query = select(EventLog).where(
        or_(
            func.json_extract(EventLog.payload, "$.appointment_id") == appointment_id,
            func.json_extract(EventLog.payload, "$.response.appointment_id") == appointment_id,
        )
    )
    if kind:
        query = query.where(EventLog.kind == kind)
    return list(session.exec(query.order_by(col(EventLog.id).desc()).limit(limit)).all())


@router.get("/appointments/{appointment_id}")
def appointment_detail(
    appointment_id: int,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    appt = session.get(Appointment, appointment_id)
    if appt is None:
        raise HTTPException(404, "appointment not found")
    slot = session.get(Slot, appt.slot_id)
    doctor = session.get(Doctor, slot.doctor_id)
    patient = session.get(Patient, appt.patient_id)
    return {
        **_appointment(appt, slot, patient, settings),
        "since_when": appt.since_when,
        "current_medicines": appt.current_medicines,
        "phone_masked": mask_phone(patient.phone),
        "doctor": _doctor(doctor),
        "language_pair": {"doctor": doctor.language, "patient": appt.language},
        "events": [_event(e) for e in appointment_events(session, appt.id)],
    }


@router.get("/events")
def list_events(
    appointment_id: int | None = None,
    kind: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[dict]:
    if appointment_id is not None:
        return [_event(e) for e in appointment_events(session, appointment_id, kind, limit)]
    query = select(EventLog)
    if kind:
        query = query.where(EventLog.kind == kind)
    return [_event(e) for e in session.exec(query.order_by(col(EventLog.id).desc()).limit(limit)).all()]
