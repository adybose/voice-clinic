"""Household lookup and slot booking (FR-B5, FR-V1). One phone can hold several
patients (a family sharing a phone); a person is identified by phone + name."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, update
from sqlmodel import Session, col, select

from clinic_api.names import name_key, same_person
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
class Household:
    """Everyone registered on one phone number, with their upcoming visits."""

    patients: list[Patient]
    upcoming: list[Upcoming]
    prescription: Prescription | None

    @property
    def caller_status(self) -> str:
        if self.prescription is not None:
            return "post_visit"
        return "known" if self.patients else "new"

    def by_id(self, patient_id: int) -> Patient | None:
        return next((p for p in self.patients if p.id == patient_id), None)


def household_patients(session: Session, phone: str) -> list[Patient]:
    return list(session.exec(select(Patient).where(Patient.phone == phone).order_by(Patient.id)).all())


def match_patient(patients: list[Patient], name: str | None) -> Patient | None:
    """The household member with this name; with no name, the only member."""
    key = name_key(name)
    if key:
        return next((p for p in patients if same_person(p.name_key, key)), None)
    if not (name or "").strip() and len(patients) == 1:
        return patients[0]
    return None


def upcoming_appointments(
    session: Session, patient_ids: list[int], now: datetime, tz: str, department: str | None = None
) -> list[Upcoming]:
    """Booked appointments from the start of today (local) onwards, earliest first."""
    if not patient_ids:
        return []
    local_midnight = datetime.combine(now.astimezone(ZoneInfo(tz)).date(), time(0), tzinfo=ZoneInfo(tz))
    query = (
        select(Appointment, Slot, Doctor)
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Doctor, Doctor.id == Slot.doctor_id)
        .where(col(Appointment.patient_id).in_(patient_ids))
        .where(Appointment.status == AppointmentStatus.BOOKED)
        .where(Slot.start_at >= local_midnight.astimezone(UTC))
    )
    if department is not None:
        query = query.where(Appointment.department == department)
    return [Upcoming(*row) for row in session.exec(query.order_by(Slot.start_at)).all()]


def upcoming_appointment(
    session: Session, patient_id: int, now: datetime, tz: str, department: str | None = None
) -> Upcoming | None:
    found = upcoming_appointments(session, [patient_id], now, tz, department)
    return found[0] if found else None


def latest_prescription(session: Session, patient_ids: list[int]) -> Prescription | None:
    if not patient_ids:
        return None
    return session.exec(
        select(Prescription)
        .join(Appointment, Appointment.id == Prescription.appointment_id)
        .where(col(Appointment.patient_id).in_(patient_ids))
        .where(col(Prescription.finalised_at).is_not(None))
        .order_by(col(Prescription.finalised_at).desc())
    ).first()


def latest_appointment(session: Session, patient_ids: list[int]) -> Appointment | None:
    if not patient_ids:
        return None
    return session.exec(
        select(Appointment).where(col(Appointment.patient_id).in_(patient_ids)).order_by(col(Appointment.id).desc())
    ).first()


def lookup(session: Session, phone: str, now: datetime, tz: str) -> Household:
    patients = household_patients(session, phone)
    ids = [p.id for p in patients]
    return Household(patients, upcoming_appointments(session, ids, now, tz), latest_prescription(session, ids))


def upsert_patient(
    session: Session, phone: str, *, name: str | None, age: int | None, language: str, name_en: str | None = None,
    gender: str | None = None,
) -> Patient:
    """Find this person on the phone by name, or add them to the household.
    An existing person is never renamed; a missing English name is filled in."""
    patient = match_patient(household_patients(session, phone), name)
    if patient is None:
        patient = Patient(phone=phone, name=(name or "").strip() or None, name_key=name_key(name))
    if name_en and not patient.name_en:
        patient.name_en = name_en
    if gender and not patient.gender:
        patient.gender = gender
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


def local_day_bounds(day: date, tz: str) -> tuple[datetime, datetime]:
    """Start and end (UTC) of one local calendar day."""
    start = datetime.combine(day, time(0), tzinfo=ZoneInfo(tz)).astimezone(UTC)
    return start, start + timedelta(days=1)


def next_token(session: Session, doctor_id: int, slot_start: datetime, tz: str) -> int:
    start, end = local_day_bounds(slot_start.astimezone(ZoneInfo(tz)).date(), tz)
    count = session.exec(
        select(func.count())
        .select_from(Appointment)
        .join(Slot, Slot.id == Appointment.slot_id)
        .where(Slot.doctor_id == doctor_id, Slot.start_at >= start, Slot.start_at < end)
    ).one()
    return count + 1
