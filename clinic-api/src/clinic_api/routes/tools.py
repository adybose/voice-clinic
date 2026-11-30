"""Dograh webhook tools (JSON over HTTP). Every response carries a ready-to-say
`say` line in the caller's language next to the structured data."""

import asyncio
import re
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import Session

from clinic_api import booking, speech, triage
from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.lang import ENGLISH, PATIENT_LANGS, detect_script, normalise_lang
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.deps import get_gemini, get_now, get_sarvam, get_sms_sender
from clinic_api.events import log_event
from clinic_api.models import Appointment, DoctorQuestion, EventKind
from clinic_api.notify.sms import SmsSender, deliver_sms, queue_booking_sms
from clinic_api.phone import normalise_phone

router = APIRouter(prefix="/api/tools", tags=["dograh-tools"])


def resolve_lang(language: str | None, text: str | None = None) -> str:
    code = normalise_lang(language)
    if code in PATIENT_LANGS:
        return code
    detected = detect_script(text or "")
    return detected if detected in PATIENT_LANGS else "hi-IN"


def parse_phone(raw: str | None) -> str:
    try:
        return normalise_phone(raw)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def _log_tool(session: Session, name: str, t0: float, request: dict, response: dict) -> None:
    log_event(
        session,
        EventKind.TOOL,
        {"tool": name, "latency_ms": int((time.monotonic() - t0) * 1000), "request": request, "response": response},
    )


class ToolRequest(BaseModel):
    workflow_run_id: int | str | None = None


class PhoneRequest(ToolRequest):
    phone: str


class RedFlagRequest(ToolRequest):
    complaint: str
    language: str | None = None


class BookRequest(ToolRequest):
    phone: str
    complaint: str
    language: str | None = None
    name: str | None = None
    age: int | None = None
    since_when: str | None = None
    current_medicines: str | None = None

    @field_validator("age", mode="before")
    @classmethod
    def _age(cls, v: Any) -> int | None:
        if v is None or isinstance(v, int):
            return v
        m = re.search(r"\d+", str(v))
        return int(m.group()) if m else None


class AskRequest(ToolRequest):
    phone: str
    question: str
    language: str | None = None


def _upcoming_say(up: booking.Upcoming, lang: str, settings: Settings, now: datetime) -> str:
    start = speech.local_dt(up.slot.start_at, settings.demo_timezone)
    return speech.upcoming_say(
        lang=lang,
        token=up.appointment.token,
        doctor_local=up.doctor.name_od if lang == "od-IN" else up.doctor.name_hi,
        start_local=start,
        today=speech.local_dt(now, settings.demo_timezone).date(),
    )


def _lookup_payload(found: booking.Lookup, settings: Settings, now: datetime) -> dict:
    p = found.patient
    lang = speech.speech_lang(p.language if p else None)
    up = found.upcoming
    return {
        "found": p is not None,
        "caller_status": found.caller_status,
        "patient": {"name": p.name, "age": p.age, "language": p.language} if p else None,
        "upcoming": (
            {
                "appointment_id": up.appointment.id,
                "doctor": up.doctor.name,
                "department": up.appointment.department,
                "start_at": up.slot.start_at.isoformat(),
                "token": up.appointment.token,
            }
            if up
            else None
        ),
        "has_prescription": found.prescription is not None,
        "say": _upcoming_say(up, lang, settings, now) if up else "",
    }


@router.post("/pre_call")
def pre_call(
    body: dict = Body(default_factory=dict),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    now: datetime = Depends(get_now),
) -> dict:
    """Dograh pre-call data fetch: caller details into the call's initial context."""
    t0 = time.monotonic()
    call = body.get("call_inbound") or body
    raw = call.get("from_number") or call.get("caller_number")
    context: dict[str, str] = {
        "hospital_name": settings.hospital_name_for("hi-IN"),
        "caller_status": "new",
        "caller_known": "no",
        "patient_name": "",
        "patient_age": "",
        "patient_language": "",
        "upcoming_say": "",
    }
    try:
        phone = normalise_phone(raw)
    except ValueError:
        phone = None
    if phone:
        found = booking.lookup(session, phone, now, settings.demo_timezone)
        payload = _lookup_payload(found, settings, now)
        p = found.patient
        context.update(
            caller_status=found.caller_status,
            caller_known="yes" if p else "no",
            patient_name=(p.name or "") if p else "",
            patient_age=str(p.age) if p and p.age is not None else "",
            patient_language=p.language if p else "",
            upcoming_say=payload["say"],
        )
    log_event(
        session,
        EventKind.CALL,
        {
            "event": "pre_call",
            "workflow_run_id": call.get("workflow_run_id"),
            "phone": phone,
            "caller_status": context["caller_status"],
            "latency_ms": int((time.monotonic() - t0) * 1000),
        },
    )
    return {"initial_context": context}


@router.post("/lookup_patient")
def lookup_patient(
    req: PhoneRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    now: datetime = Depends(get_now),
) -> dict:
    t0 = time.monotonic()
    phone = parse_phone(req.phone)
    out = _lookup_payload(booking.lookup(session, phone, now, settings.demo_timezone), settings, now)
    _log_tool(session, "lookup_patient", t0, {"phone": phone}, {"found": out["found"], "caller_status": out["caller_status"]})
    return out


@router.post("/check_red_flags")
async def check_red_flags(
    req: RedFlagRequest,
    session: Session = Depends(get_session),
    gemini: GeminiClient = Depends(get_gemini),
    sarvam: SarvamClient = Depends(get_sarvam),
) -> dict:
    t0 = time.monotonic()
    lang = resolve_lang(req.language, req.complaint)
    result = await triage.classify(req.complaint, lang, gemini, sarvam)
    out = {
        "is_emergency": result.is_emergency,
        "reason": result.reason,
        "next": "emergency" if result.is_emergency else "continue",
        "say": speech.EMERGENCY_SAY[speech.speech_lang(lang)] if result.is_emergency else "",
    }
    if result.is_emergency:
        log_event(
            session,
            EventKind.EMERGENCY,
            {"complaint": req.complaint, "language": lang, "reason": result.reason, "source": result.source,
             "workflow_run_id": req.workflow_run_id},
        )
    _log_tool(session, "check_red_flags", t0, req.model_dump(), {**out, "source": result.source})
    return out


@router.post("/book_appointment")
async def book_appointment(
    req: BookRequest,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    gemini: GeminiClient = Depends(get_gemini),
    sarvam: SarvamClient = Depends(get_sarvam),
    now: datetime = Depends(get_now),
    sms_sender: SmsSender | None = Depends(get_sms_sender),
) -> dict:
    t0 = time.monotonic()
    phone = parse_phone(req.phone)
    lang = resolve_lang(req.language, req.complaint)
    say_lang = speech.speech_lang(lang)
    today = speech.local_dt(now, settings.demo_timezone).date()

    # Red flags always win over booking, even if the agent skipped the check.
    result, since_en, meds_en = await asyncio.gather(
        triage.classify(req.complaint, lang, gemini, sarvam),
        triage.translate_or_none(req.since_when, lang, sarvam),
        triage.translate_or_none(req.current_medicines, lang, sarvam),
    )
    if result.is_emergency:
        out = {"booked": False, "is_emergency": True, "reason": result.reason, "say": speech.EMERGENCY_SAY[say_lang]}
        log_event(session, EventKind.EMERGENCY, {"complaint": req.complaint, "language": lang, "reason": result.reason,
                                                 "at": "book_appointment", "workflow_run_id": req.workflow_run_id})
        _log_tool(session, "book_appointment", t0, req.model_dump(), out)
        return out

    patient = booking.upsert_patient(session, phone, name=req.name, age=req.age, language=lang)
    department = booking.booking_department(result.department, req.age)
    # A repeat caller is only "already booked" for the same department; a
    # different problem gets its own visit.
    existing = booking.upcoming_appointment(session, patient.id, now, settings.demo_timezone, department)
    if existing:
        session.commit()
        out = _booking_out(existing, lang, settings, today, already=True)
        _log_tool(session, "book_appointment", t0, req.model_dump(), out)
        return out

    claimed = booking.claim_earliest_slot(session, department, now)
    if claimed is None:
        session.commit()
        out = {"booked": False, "is_emergency": False, "reason": "no_slots", "department": department,
               "say": speech.NO_SLOTS_SAY[say_lang]}
        _log_tool(session, "book_appointment", t0, req.model_dump(), out)
        return out

    slot, doctor = claimed
    complaint_en = result.complaint_en
    extras = [f"Since: {_sentence(since_en)}" if since_en else "", f"Current medicines: {_sentence(meds_en)}" if meds_en else ""]
    if complaint_en and any(extras):
        complaint_en = " ".join([_sentence(complaint_en), *[e for e in extras if e]])
    appt = Appointment(
        patient_id=patient.id,
        slot_id=slot.id,
        token=booking.next_token(session, doctor.id, slot.start_at, settings.demo_timezone),
        complaint_original=req.complaint,
        complaint_en=complaint_en,
        since_when=req.since_when,
        current_medicines=req.current_medicines,
        language=lang,
        department=department,
    )
    session.add(appt)
    session.commit()
    session.refresh(appt)
    sms_event = queue_booking_sms(session, settings, patient, appt, doctor, slot)
    background.add_task(deliver_sms, sms_event.id, sms_sender)
    out = _booking_out(booking.Upcoming(appt, slot, doctor), lang, settings, today, already=False)
    _log_tool(session, "book_appointment", t0, req.model_dump(), {**out, "triage_source": result.source})
    return out


def _sentence(text: str) -> str:
    """Exactly one full stop at the end."""
    return text.strip().rstrip(".।") + "."


def _booking_out(up: booking.Upcoming, lang: str, settings: Settings, today, *, already: bool) -> dict:
    start = speech.local_dt(up.slot.start_at, settings.demo_timezone)
    say_lang = speech.speech_lang(lang)
    return {
        "booked": True,
        "already_booked": already,
        "is_emergency": False,
        "appointment_id": up.appointment.id,
        "doctor": up.doctor.name,
        "department": up.appointment.department,
        "date": start.date().isoformat(),
        "time": start.strftime("%H:%M"),
        "token": up.appointment.token,
        "say": speech.booking_say(
            lang=say_lang,
            token=up.appointment.token,
            doctor_local=up.doctor.name_od if say_lang == "od-IN" else up.doctor.name_hi,
            start_local=start,
            today=today,
            already=already,
        ),
    }


@router.post("/get_prescription")
def get_prescription(
    req: PhoneRequest,
    session: Session = Depends(get_session),
) -> dict:
    t0 = time.monotonic()
    phone = parse_phone(req.phone)
    patient = booking.find_patient(session, phone)
    rx = booking.latest_prescription(session, patient.id) if patient else None
    lang = speech.speech_lang(patient.language if patient else None)
    if rx is None or not rx.patient_lang_text:
        out = {"found": False, "say": speech.NO_PRESCRIPTION_SAY[lang]}
    else:
        out = {
            "found": True,
            "appointment_id": rx.appointment_id,
            "follow_up_date": rx.follow_up_date.isoformat() if rx.follow_up_date else None,
            "say": f"{speech.PRESCRIPTION_INTRO[lang]} {rx.patient_lang_text}",
        }
    _log_tool(session, "get_prescription", t0, {"phone": phone}, {"found": out["found"]})
    return out


@router.post("/ask_doctor")
async def ask_doctor(
    req: AskRequest,
    session: Session = Depends(get_session),
    sarvam: SarvamClient = Depends(get_sarvam),
) -> dict:
    t0 = time.monotonic()
    phone = parse_phone(req.phone)
    patient = booking.find_patient(session, phone)
    lang = resolve_lang(req.language or (patient.language if patient else None), req.question)
    if patient is None:
        patient = booking.upsert_patient(session, phone, name=None, age=None, language=lang)
    latest = booking.latest_appointment(session, patient.id)
    question = DoctorQuestion(
        patient_id=patient.id,
        appointment_id=latest.id if latest else None,
        question_original=req.question,
        question_en=await triage.translate_or_none(req.question, lang, sarvam) if lang != ENGLISH else req.question,
    )
    session.add(question)
    session.commit()
    session.refresh(question)
    out = {"logged": True, "question_id": question.id, "say": speech.QUESTION_LOGGED_SAY[speech.speech_lang(lang)]}
    _log_tool(session, "ask_doctor", t0, {"phone": phone, "question": req.question}, out)
    return out
