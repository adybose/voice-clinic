"""Patient lookup and slot booking (FR-B5, FR-V1)."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, update
from sqlmodel import Session, col, select

from clinic_api.models import (
    Appointment,
    AppointmentStatus,
    Department,
    Doctor,
    Patient,
    Prescription,
    Slot,
    SlotStatus,
)

BOOKING_LEAD = timedelta(minutes=15)
CHILD_AGE = 14


@dataclass
class Upcoming:
    appointment: Appointment
    slot: Slot
    doctor: Doctor


@dataclass
class Lookup:
    patient: Patient | None
    upcoming: Upcoming | None
    prescription: Prescription | None

    @property
    def caller_status(self) -> str:
        if self.prescription is not None:
            return "post_visit"
        return "known" if self.patient is not None else "new"


def find_patient(session: Session, phone: str) -> Patient | None:
    return session.exec(select(Patient).where(Patient.phone == phone)).first()


def upcoming_appointment(
    session: Session, patient_id: int, now: datetime, tz: str, department: str | None = None
) -> Upcoming | None:
    """Earliest booked appointment from the start of today (local) onwards,
    optionally only in one department."""
    local_midnight = datetime.combine(now.astimezone(ZoneInfo(tz)).date(), time(0), tzinfo=ZoneInfo(tz))
    query = (
        select(Appointment, Slot, Doctor)
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Doctor, Doctor.id == Slot.doctor_id)
        .where(Appointment.patient_id == patient_id)
        .where(Appointment.status == AppointmentStatus.BOOKED)
        .where(Slot.start_at >= local_midnight.astimezone(UTC))
    )
    if department is not None:
        query = query.where(Appointment.department == department)
    row = session.exec(query.order_by(Slot.start_at)).first()
    return Upcoming(*row) if row else None


def latest_prescription(session: Session, patient_id: int) -> Prescription | None:
    return session.exec(
        select(Prescription)
        .join(Appointment, Appointment.id == Prescription.appointment_id)
        .where(Appointment.patient_id == patient_id)
        .where(col(Prescription.finalised_at).is_not(None))
        .order_by(col(Prescription.finalised_at).desc())
    ).first()


def latest_appointment(session: Session, patient_id: int) -> Appointment | None:
    return session.exec(
        select(Appointment).where(Appointment.patient_id == patient_id).order_by(col(Appointment.id).desc())
    ).first()


def lookup(session: Session, phone: str, now: datetime, tz: str) -> Lookup:
    patient = find_patient(session, phone)
    if patient is None:
        return Lookup(None, None, None)
    return Lookup(patient, upcoming_appointment(session, patient.id, now, tz), latest_prescription(session, patient.id))


def upsert_patient(session: Session, phone: str, *, name: str | None, age: int | None, language: str) -> Patient:
    patient = find_patient(session, phone) or Patient(phone=phone)
    if name:
        patient.name = name
    if age is not None:
        patient.age = age
    patient.language = language
    session.add(patient)
    session.flush()
    return patient


def booking_department(department: str, age: int | None) -> str:
    """Children go to Paediatrics unless the complaint needs another specialist."""
    if age is not None and age < CHILD_AGE and department == Department.GENERAL_MEDICINE.value:
        return Department.PAEDIATRICS.value
    return department


def claim_earliest_slot(session: Session, department: str, now: datetime) -> tuple[Slot, Doctor] | None:
    """Mark the earliest open slot in the department as booked and return it."""
    candidates = session.exec(
        select(Slot, Doctor)
        .join(Doctor, Doctor.id == Slot.doctor_id)
        .where(Doctor.department == department)
        .where(Slot.status == SlotStatus.OPEN)
        .where(Slot.start_at >= now + BOOKING_LEAD)
        .order_by(Slot.start_at, Doctor.id)
        .limit(5)
    ).all()
    for slot, doctor in candidates:
        result = session.exec(
            update(Slot)
            .where(Slot.id == slot.id, Slot.status == SlotStatus.OPEN)
            .values(status=SlotStatus.BOOKED, updated_at=datetime.now(UTC))
        )
        if result.rowcount == 1:
            session.refresh(slot)
            return slot, doctor
    return None


def next_token(session: Session, doctor_id: int, slot_start: datetime, tz: str) -> int:
    zone = ZoneInfo(tz)
    day = slot_start.astimezone(zone).date()
    start = datetime.combine(day, time(0), tzinfo=zone).astimezone(UTC)
    end = start + timedelta(days=1)
    count = session.exec(
        select(func.count())
        .select_from(Appointment)
        .join(Slot, Slot.id == Appointment.slot_id)
        .where(Slot.doctor_id == doctor_id, Slot.start_at >= start, Slot.start_at < end)
    ).one()
    return count + 1
