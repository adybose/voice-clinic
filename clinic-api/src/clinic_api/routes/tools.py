"""Dograh webhook tools (JSON over HTTP). Every response carries a ready-to-say
`say` line in the caller's language next to the structured data."""

import asyncio
import re
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlmodel import Session, select

from clinic_api import booking, postvisit, speech, triage
from clinic_api import reply as reply_flow
from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.lang import ENGLISH, PATIENT_LANGS, detect_script, normalise_lang
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.english import english_details
from clinic_api.deps import get_gemini, get_now, get_sarvam, get_sms_sender
from clinic_api.events import log_event
from clinic_api.models import Appointment, DoctorQuestion, EventKind, Patient, QuestionStatus, VisitSummary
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
    # The patient: the person who is unwell, who may not be the caller.
    name: str
    language: str | None = None
    age: int | None = None
    since_when: str | None = None
    current_medicines: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("the patient's name is required")
        return v.strip()

    @field_validator("age", mode="before")
    @classmethod
    def _age(cls, v: Any) -> int | None:
        if v is None or isinstance(v, int):
            return v
        m = re.search(r"\d+", str(v))
        return int(m.group()) if m else None


class PrescriptionRequest(ToolRequest):
    phone: str
    name: str | None = None


class AskRequest(ToolRequest):
    phone: str
    question: str
    language: str | None = None
    name: str | None = None


def _doctor_local(doctor, lang: str) -> str:
    return doctor.name_od if lang == "od-IN" else doctor.name_hi


def _upcoming_lines(found: booking.Household, lang: str, settings: Settings, now: datetime) -> str:
    today = speech.local_dt(now, settings.demo_timezone).date()
    lines = []
    for up in found.upcoming:
        patient = found.by_id(up.appointment.patient_id)
        lines.append(
            speech.upcoming_say(
                lang=lang,
                patient_name=patient.name if patient else None,
                token=up.appointment.token,
                doctor_local=_doctor_local(up.doctor, lang),
                start_local=speech.local_dt(up.slot.start_at, settings.demo_timezone),
                today=today,
            )
        )
    return " ".join(lines)


def _household_text(found: booking.Household) -> str:
    """'आदित्य (35), Rohan (5), Ruby (60)' for the agent's prompt."""
    return ", ".join(
        f"{p.name or '?'} ({p.age})" if p.age is not None else (p.name or "?") for p in found.patients
    )


def _household_lang(found: booking.Household) -> str:
    return speech.speech_lang(found.patients[-1].language if found.patients else None)


def _lookup_payload(found: booking.Household, settings: Settings, now: datetime) -> dict:
    lang = _household_lang(found)
    return {
        "found": bool(found.patients),
        "caller_status": found.caller_status,
        "household": [{"name": p.name, "age": p.age, "language": p.language} for p in found.patients],
        "upcoming": [
            {
                "appointment_id": up.appointment.id,
                "patient": (found.by_id(up.appointment.patient_id) or Patient(phone="")).name,
                "doctor": up.doctor.name,
                "department": up.appointment.department,
                "start_at": up.slot.start_at.isoformat(),
                "token": up.appointment.token,
            }
            for up in found.upcoming
        ],
        "has_prescription": found.prescription is not None,
        "say": _upcoming_lines(found, lang, settings, now),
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
        "household": "",
        "patient_name": "",
        "patient_age": "",
        "patient_language": "",
        "upcoming_say": "",
        "rx_patient_name": "",
        "greeting_say": "",
    }
    try:
        phone = normalise_phone(raw)
    except ValueError:
        phone = None
    if phone:
        found = booking.lookup(session, phone, now, settings.demo_timezone)
        context.update(
            caller_status=found.caller_status,
            caller_known="yes" if found.patients else "no",
            household=_household_text(found),
            patient_language=found.patients[-1].language if found.patients else "",
            upcoming_say=_upcoming_lines(found, _household_lang(found), settings, now),
        )
        # Only name the caller when one person uses this phone; otherwise never guess.
        if len(found.patients) == 1:
            p = found.patients[0]
            context.update(patient_name=p.name or "", patient_age=str(p.age) if p.age is not None else "")
        if found.prescription is not None:
            owner = found.by_id(_appointment_patient(session, found.prescription.appointment_id) or -1)
            context["rx_patient_name"] = (owner.name or "") if owner else ""
    context["greeting_say"] = speech.greeting_say(
        status=context["caller_status"], hospital=context["hospital_name"],
        caller_name=context["patient_name"] or None, rx_name=context["rx_patient_name"] or None)
    log_event(
        session,
        EventKind.CALL,
        {
            "event": "pre_call",
            "workflow_run_id": call.get("workflow_run_id"),
            "phone": phone,
            "caller_status": context["caller_status"],
            "household_size": len(context["household"].split(", ")) if context["household"] else 0,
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
    _log_tool(session, "lookup_patient", t0, {"phone": phone},
              {"found": out["found"], "caller_status": out["caller_status"], "household_size": len(out["household"])})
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
    result, english = await asyncio.gather(
        triage.classify(req.complaint, lang, gemini, sarvam),
        english_details(req.name, req.since_when, req.current_medicines, lang, gemini, sarvam),
    )
    if result.is_emergency:
        out = {"booked": False, "is_emergency": True, "reason": result.reason, "say": speech.EMERGENCY_SAY[say_lang]}
        log_event(session, EventKind.EMERGENCY, {"complaint": req.complaint, "language": lang, "reason": result.reason,
                                                 "at": "book_appointment", "workflow_run_id": req.workflow_run_id})
        _log_tool(session, "book_appointment", t0, req.model_dump(), out)
        return out

    patient = booking.upsert_patient(
        session, phone, name=req.name, age=req.age, language=lang, name_en=english.name_en, gender=english.gender
    )
    department = booking.booking_department(result.department, req.age)
    # "Already booked" only for this patient in this department: another family
    # member, or the same person with a different problem, gets a new visit.
    existing = booking.upcoming_appointment(session, patient.id, now, settings.demo_timezone, department)
    if existing:
        session.commit()
        out = _booking_out(existing, patient, req.name, lang, settings, today, already=True)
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
    appt = Appointment(
        patient_id=patient.id,
        slot_id=slot.id,
        token=booking.next_token(session, doctor.id, slot.start_at, settings.demo_timezone),
        complaint_original=req.complaint,
        complaint_en=result.complaint_en,
        since_when=req.since_when,
        current_medicines=req.current_medicines,
        since_when_en=english.since_when_en,
        current_medicines_en=english.current_medicines_en,
        language=lang,
        department=department,
    )
    session.add(appt)
    session.commit()
    session.refresh(appt)
    sms_event = queue_booking_sms(session, settings, patient, appt, doctor, slot)
    background.add_task(deliver_sms, sms_event.id, sms_sender)
    out = _booking_out(booking.Upcoming(appt, slot, doctor), patient, req.name, lang, settings, today, already=False)
    _log_tool(session, "book_appointment", t0, req.model_dump(), {**out, "triage_source": result.source})
    return out


def _booking_out(
    up: booking.Upcoming, patient: Patient, spoken_name: str, lang: str, settings: Settings, today, *, already: bool
) -> dict:
    start = speech.local_dt(up.slot.start_at, settings.demo_timezone)
    say_lang = speech.speech_lang(lang)
    return {
        "booked": True,
        "already_booked": already,
        "is_emergency": False,
        "appointment_id": up.appointment.id,
        "patient_name": patient.name,
        "doctor": up.doctor.name,
        "department": up.appointment.department,
        "date": start.date().isoformat(),
        "time": start.strftime("%H:%M"),
        "token": up.appointment.token,
        "say": speech.booking_say(
            lang=say_lang,
            patient_name=spoken_name,
            token=up.appointment.token,
            doctor_local=_doctor_local(up.doctor, say_lang),
            start_local=start,
            today=today,
            already=already,
        ),
    }


@router.post("/get_prescription")
def get_prescription(
    req: PrescriptionRequest,
    session: Session = Depends(get_session),
) -> dict:
    """Latest finalised prescription of the named household member. Without a name: the
    only one with a prescription, or ask whose when several on the phone have one."""
    t0 = time.monotonic()
    phone = parse_phone(req.phone)
    patients = booking.household_patients(session, phone)
    named = booking.match_patient(patients, req.name) if req.name else None
    with_rx = [p for p in patients if booking.latest_prescription(session, [p.id]) is not None]
    lang = speech.speech_lang((named or (patients[-1] if patients else None) or Patient(phone="")).language)
    if not req.name and len(with_rx) > 1:
        out = {"found": False, "needs_name": True, "say": speech.whose_prescription([p.name or "?" for p in with_rx], lang)}
        _log_tool(session, "get_prescription", t0, {"phone": phone, "name": req.name}, {"found": False, "needs_name": True})
        return out
    owner = named if req.name else (with_rx[0] if with_rx else None)
    rx = booking.latest_prescription(session, [owner.id]) if owner else None
    if owner is not None:
        lang = speech.speech_lang(owner.language)
    if rx is None or not rx.patient_lang_text:
        out = {"found": False, "say": speech.NO_PRESCRIPTION_SAY[lang]}
    else:
        name = owner.name if len(patients) > 1 else None  # name the person only on a shared phone
        out = {
            "found": True,
            "appointment_id": rx.appointment_id,
            "patient_name": owner.name,
            "follow_up_date": rx.follow_up_date.isoformat() if rx.follow_up_date else None,
            "say": f"{speech.prescription_intro(name, lang)} {rx.patient_lang_text}",
        }
    _log_tool(session, "get_prescription", t0, {"phone": phone, "name": req.name}, {"found": out["found"]})
    return out


def _appointment_patient(session: Session, appointment_id: int) -> int | None:
    appt = session.get(Appointment, appointment_id)
    return appt.patient_id if appt else None


@router.post("/ask_doctor")
async def ask_doctor(
    req: AskRequest,
    session: Session = Depends(get_session),
    gemini: GeminiClient = Depends(get_gemini),
    sarvam: SarvamClient = Depends(get_sarvam),
) -> dict:
    """A post-visit question (FR-V3): red flags first; answered only from the saved
    prescription and summary; anything else goes to the doctor's inbox."""
    t0 = time.monotonic()
    phone = parse_phone(req.phone)
    patients = booking.household_patients(session, phone)
    patient = booking.match_patient(patients, req.name)
    lang = resolve_lang(req.language or (patient or (patients[-1] if patients else Patient(phone=""))).language, req.question)
    if patient is None and (req.name or not patients):
        patient = booking.upsert_patient(session, phone, name=req.name, age=None, language=lang)
    ids = [patient.id] if patient else [p.id for p in patients]
    rx = booking.latest_prescription(session, ids)
    latest = booking.latest_appointment(session, ids)
    if patient is None:  # unnamed question on a shared phone: the patient of the latest prescription or visit
        about = rx.appointment_id if rx else (latest.id if latest else None)
        pid = _appointment_patient(session, about) if about else None
        patient = next((p for p in patients if p.id == pid), patients[-1])
    spoken = speech.speech_lang(lang)

    check = await triage.classify(req.question, lang, gemini, sarvam)
    question = DoctorQuestion(
        patient_id=patient.id,
        appointment_id=rx.appointment_id if rx else (latest.id if latest else None),
        question_original=req.question,
        question_en=check.complaint_en or (req.question if lang == ENGLISH else None),
    )
    answer = postvisit.Answer(None, "no saved prescription")
    if check.is_emergency:
        question.urgent = True
        say, nxt = speech.EMERGENCY_SAY[spoken], "emergency"
    else:
        if rx is not None:
            summary = session.exec(select(VisitSummary).where(VisitSummary.appointment_id == rx.appointment_id)).first()
            answer = await postvisit.answer_from_record(req.question, spoken, rx, summary, gemini)
        if answer.text:
            question.status, question.answer_given = QuestionStatus.ANSWERED, answer.text
            say, nxt = speech.answer_from_record(answer.text, spoken), "continue"
        else:
            say, nxt = speech.QUESTION_LOGGED_SAY[spoken], "continue"
    session.add(question)
    session.commit()
    session.refresh(question)
    out = {"logged": True, "answered": bool(answer.text), "question_id": question.id, "next": nxt, "say": say}
    if check.is_emergency:
        log_event(session, EventKind.EMERGENCY, {"question": req.question, "language": lang, "reason": check.reason,
                                                 "source": check.source, "workflow_run_id": req.workflow_run_id})
    _log_tool(session, "ask_doctor", t0, {"phone": phone, "name": req.name, "question": req.question},
              {**out, "reason": answer.reason})
    return out


class ReplyCallDone(BaseModel):
    """Dograh's webhook after a reply call (values arrive rendered as text)."""

    question_id: int
    workflow_run_id: str | int | None = None
    duration: str | float | None = None


@router.post("/reply_call_done")
def reply_call_done(
    req: ReplyCallDone,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    sender: SmsSender | None = Depends(get_sms_sender),
) -> dict:
    try:
        seconds = float(req.duration) if req.duration not in (None, "", "None") else 0.0
    except (TypeError, ValueError):
        seconds = 0.0
    r = reply_flow.call_finished(req.question_id, seconds, settings, sender)
    log_event(session, EventKind.CALL, {"event": "reply_call_done", "question_id": req.question_id,
                                        "workflow_run_id": req.workflow_run_id, "seconds": seconds,
                                        "status": r.status if r else None})
    return {"ok": r is not None, "status": r.status if r else None, "sms_status": r.sms_status if r else None}
