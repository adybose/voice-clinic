"""Booking SMS (FR-B7).

The booking endpoint logs the SMS as an `sms` event with status `queued` and
returns at once; a background task then sends it through Twilio and updates the
same event to `sent` (with the message SID) or `failed` (with the error). The
full text is always on the event, so the doctor app can show it when sending
fails (trial account, unverified number, DLT filtering).
"""

import logging
from typing import Protocol

from sqlmodel import Session

from clinic_api.config import Settings
from clinic_api.db import get_engine
from clinic_api.events import log_event
from clinic_api.models import Appointment, Doctor, EventKind, EventLog, Patient, Slot
from clinic_api.speech import booking_sms, local_dt, speech_lang

log = logging.getLogger(__name__)


class SmsSender(Protocol):
    def send(self, to: str, body: str) -> str:
        """Send one SMS and return the provider's message id."""


class TwilioSender:
    def __init__(self, settings: Settings) -> None:
        from twilio.rest import Client

        self.client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
        self.from_number = settings.twilio_phone_number

    def send(self, to: str, body: str) -> str:
        message = self.client.messages.create(to=to, from_=self.from_number, body=body)
        return message.sid


def make_sender(settings: Settings) -> SmsSender | None:
    if settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_phone_number:
        return TwilioSender(settings)
    return None


def booking_sms_text(settings: Settings, patient: Patient, appt: Appointment, doctor: Doctor, slot: Slot) -> str:
    lang = speech_lang(patient.language)
    return booking_sms(
        lang=lang,
        hospital=settings.hospital_name_for(lang),
        patient_name=patient.name,
        token=appt.token,
        doctor_local=doctor.name_od if lang == "od-IN" else doctor.name_hi,
        start_local=local_dt(slot.start_at, settings.demo_timezone),
    )


def queue_booking_sms(
    session: Session, settings: Settings, patient: Patient, appt: Appointment, doctor: Doctor, slot: Slot
) -> EventLog:
    text = booking_sms_text(settings, patient, appt, doctor, slot)
    return log_event(
        session,
        EventKind.SMS,
        {"to": patient.phone, "appointment_id": appt.id, "language": patient.language, "text": text, "status": "queued"},
    )


def deliver_sms(event_id: int, sender: SmsSender | None) -> None:
    """Send a queued SMS event and record the outcome on the same event."""
    with Session(get_engine()) as session:
        event = session.get(EventLog, event_id)
        if event is None:
            log.warning("sms event %s not found", event_id)
            return
        payload = dict(event.payload)
        if sender is None:
            payload.update(status="failed", error="Twilio is not configured")
        else:
            try:
                payload.update(status="sent", sid=sender.send(payload["to"], payload["text"]))
            except Exception as e:  # noqa: BLE001  any provider failure falls back to the event log
                log.warning("sms to %s failed: %s", payload.get("to"), e)
                payload.update(status="failed", error=_describe(e))
        event.payload = payload  # reassign so SQLAlchemy sees the JSON change
        session.add(event)
        session.commit()


def _describe(e: Exception) -> str:
    code = getattr(e, "code", None)
    msg = getattr(e, "msg", None) or str(e)
    return f"Twilio error {code}: {msg}" if code else msg[:300]
