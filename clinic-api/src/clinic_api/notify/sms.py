"""Booking SMS (FR-B7). M2 records the text in event_log as `pending`;
T3.2 adds sending through Twilio with the event log as the fallback."""

from sqlmodel import Session

from clinic_api.config import Settings
from clinic_api.events import log_event
from clinic_api.models import Appointment, Doctor, EventKind, Patient, Slot
from clinic_api.speech import booking_sms, local_dt, speech_lang


def booking_sms_text(settings: Settings, patient: Patient, appt: Appointment, doctor: Doctor, slot: Slot) -> str:
    lang = speech_lang(patient.language)
    return booking_sms(
        lang=lang,
        hospital=settings.hospital_name_for(lang),
        token=appt.token,
        doctor_local=doctor.name_od if lang == "od-IN" else doctor.name_hi,
        start_local=local_dt(slot.start_at, settings.demo_timezone),
    )


def queue_booking_sms(session: Session, settings: Settings, patient: Patient, appt: Appointment, doctor: Doctor, slot: Slot) -> str:
    text = booking_sms_text(settings, patient, appt, doctor, slot)
    log_event(
        session,
        EventKind.SMS,
        {"to": patient.phone, "appointment_id": appt.id, "language": patient.language, "text": text, "status": "pending"},
    )
    return text
