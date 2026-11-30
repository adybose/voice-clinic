"""Endpoints for the doctor app (FR-C1, FR-C2).

Public: clinic header data, the day's roster, doctor profiles, and each doctor's
appointment list without complaints. Logged in as that doctor: complaints, the
appointment detail and its event log. Phone numbers never leave the API in full.
"""

from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from clinic_api import booking, speech
from clinic_api.auth import current_doctor, optional_doctor
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.deps import get_now
from clinic_api.models import Appointment, AppointmentStatus, DepartmentRow, Doctor, EventLog, Patient, Slot
from clinic_api.seed import SLOT_MINUTES

router = APIRouter(prefix="/api", tags=["doctor-app"])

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


def _doctor(d: Doctor) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "department": d.department,
        "language": d.language,
        "languages": d.languages or [],
        "gender": d.gender,
    }


def _patient(patient: Patient, appt: Appointment) -> dict:
    return {
        "name": patient.name_en or patient.name,
        "name_original": patient.name,
        "age": patient.age,
        "gender": patient.gender,
        "language": appt.language,
    }


def _appointment(appt: Appointment, slot: Slot, patient: Patient, settings: Settings, *, full: bool) -> dict:
    start = speech.local_dt(slot.start_at, settings.demo_timezone)
    row = {
        "id": appt.id,
        "token": appt.token,
        "date": start.date().isoformat(),
        "time": start.strftime("%H:%M"),
        "status": appt.status,
        "department": appt.department,
        "patient": _patient(patient, appt),
    }
    if full:
        row.update(complaint_en=appt.complaint_en, complaint_original=appt.complaint_original)
    return row


def _event(e: EventLog) -> dict:
    return {"id": e.id, "kind": e.kind, "created_at": e.created_at.isoformat(), "payload": _mask(e.payload)}


def _today(settings: Settings, now: datetime) -> date:
    return speech.local_dt(now, settings.demo_timezone).date()


@router.get("/clinic")
def clinic(settings: Settings = Depends(get_settings), now: datetime = Depends(get_now)) -> dict:
    return {
        "hospital_name": settings.hospital_name,
        "timezone": settings.demo_timezone,
        "today": _today(settings, now).isoformat(),
        "now": now.astimezone(UTC).isoformat(),
    }


@router.get("/doctors")
def list_doctors(session: Session = Depends(get_session)) -> list[dict]:
    return [_doctor(d) for d in session.exec(select(Doctor).order_by(Doctor.department, Doctor.id)).all()]


@router.get("/roster")
def roster(
    day: date | None = Query(default=None, alias="date"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    now: datetime = Depends(get_now),
) -> dict:
    """Doctors with clinic hours on the day, with booked and free slot counts."""
    day = day or _today(settings, now)
    start, end = booking.local_day_bounds(day, settings.demo_timezone)
    rows = session.exec(
        select(Doctor, func.min(Slot.start_at), func.max(Slot.start_at), func.count(Slot.id),
               func.sum(func.iif(Slot.status == "booked", 1, 0)))
        .join(Slot, Slot.doctor_id == Doctor.id)
        .where(Slot.start_at >= start, Slot.start_at < end)
        .group_by(Doctor.id)
        .order_by(Doctor.department, Doctor.id)
    ).all()
    doctors = []
    for d, first, last, total, booked in rows:
        opens = speech.local_dt(first, settings.demo_timezone)
        closes = speech.local_dt(last, settings.demo_timezone) + timedelta(minutes=SLOT_MINUTES)
        doctors.append({
            **_doctor(d),
            "hours": f"{opens:%H:%M}–{closes:%H:%M}",
            "booked": int(booked or 0),
            "free": int(total) - int(booked or 0),
        })
    departments = [r.name for r in session.exec(select(DepartmentRow).order_by(DepartmentRow.id)).all()]
    return {"date": day.isoformat(), "departments": departments, "doctors": doctors}


@router.get("/doctors/{doctor_id}")
def doctor_profile(doctor_id: int, session: Session = Depends(get_session)) -> dict:
    d = session.get(Doctor, doctor_id)
    if d is None:
        raise HTTPException(404, "doctor not found")
    return {**_doctor(d), "email": d.email, "mobile": d.mobile}


@router.get("/doctors/{doctor_id}/appointments")
def doctor_appointments(
    doctor_id: int,
    day: date | None = Query(default=None, alias="date"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    now: datetime = Depends(get_now),
    viewer: Doctor | None = Depends(optional_doctor),
) -> dict:
    """The doctor's day. Complaints and opening appointments are for that doctor only."""
    doctor = session.get(Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(404, "doctor not found")
    owner = viewer is not None and viewer.id == doctor_id
    day = day or _today(settings, now)
    start, end = booking.local_day_bounds(day, settings.demo_timezone)
    rows = session.exec(
        select(Appointment, Slot, Patient)
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(Slot.doctor_id == doctor_id, Slot.start_at >= start, Slot.start_at < end)
        .where(Appointment.status != AppointmentStatus.CANCELLED)
        .order_by(Slot.start_at)
    ).all()
    return {
        "doctor": _doctor(doctor),
        "date": day.isoformat(),
        "can_open": owner,
        "appointments": [_appointment(a, s, p, settings, full=owner) for a, s, p in rows],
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


def _owned_appointment(session: Session, appointment_id: int, doctor: Doctor) -> tuple[Appointment, Slot]:
    appt = session.get(Appointment, appointment_id)
    if appt is None:
        raise HTTPException(404, "appointment not found")
    slot = session.get(Slot, appt.slot_id)
    if slot.doctor_id != doctor.id:
        raise HTTPException(403, "This appointment belongs to another doctor.")
    return appt, slot


@router.get("/appointments/{appointment_id}")
def appointment_detail(
    appointment_id: int,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    doctor: Doctor = Depends(current_doctor),
) -> dict:
    appt, slot = _owned_appointment(session, appointment_id, doctor)
    patient = session.get(Patient, appt.patient_id)
    return {
        **_appointment(appt, slot, patient, settings, full=True),
        "since_when": appt.since_when,
        "since_when_en": appt.since_when_en,
        "current_medicines": appt.current_medicines,
        "current_medicines_en": appt.current_medicines_en,
        "phone_masked": mask_phone(patient.phone),
        "doctor": _doctor(doctor),
        "language_pair": {"doctor": doctor.language, "patient": appt.language},
        "events": [_event(e) for e in appointment_events(session, appt.id)],
    }


@router.get("/appointments/{appointment_id}/owner")
def appointment_owner(appointment_id: int, session: Session = Depends(get_session)) -> dict:
    """Which doctor an appointment belongs to (no patient data), for the login prompt."""
    appt = session.get(Appointment, appointment_id)
    if appt is None:
        raise HTTPException(404, "appointment not found")
    return {"doctor": _doctor(session.get(Doctor, session.get(Slot, appt.slot_id).doctor_id))}


@router.get("/events")
def list_events(
    appointment_id: int | None = None,
    kind: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
) -> list[dict]:
    if appointment_id is not None:
        _owned_appointment(session, appointment_id, doctor)
        return [_event(e) for e in appointment_events(session, appointment_id, kind, limit)]
    query = select(EventLog)
    if kind:
        query = query.where(EventLog.kind == kind)
    return [_event(e) for e in session.exec(query.order_by(col(EventLog.id).desc()).limit(limit)).all()]
