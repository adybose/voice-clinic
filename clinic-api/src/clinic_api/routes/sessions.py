"""Interpreter sessions (FR-C2, FR-C3): Start creates a session and a one-time
WebRTC offer URL for the browser transport; Stop ends the pipeline."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, col, select

from clinic_api.ai.lang import PATIENT_LANGS
from clinic_api.auth import current_doctor
from clinic_api.db import get_session
from clinic_api.interpreter.manager import PipelineStartError, SessionManager, ice_servers
from clinic_api.interpreter.pipeline import SessionInfo
from clinic_api.models import (
    Appointment, AppointmentStatus, Doctor, InterpreterSession, Patient, Prescription, Slot, Turn,
)
from clinic_api.rx import prescription_lines

router = APIRouter(prefix="/api", tags=["interpreter"])


def get_manager(request: Request) -> SessionManager:
    return request.app.state.sessions


class StartRequest(BaseModel):
    kind: Literal["consultation", "prescription"] = "consultation"
    patient_lang: str | None = None
    patient_gender: Literal["female", "male"] | None = None  # the doctor's choice; saved on the patient
    doctor_gender: Literal["female", "male"] | None = None  # the doctor's own voice; saved on their profile


def _turn(t: Turn) -> dict:
    return {
        "id": t.id, "role": t.role, "role_source": t.role_source, "detected_lang": t.detected_lang,
        "source_text": t.source_text, "corrected_text": t.corrected_text, "translated_text": t.translated_text,
        "unsure": t.unsure, "skipped": bool(t.skipped), "source_lang": t.detected_lang,
        "lang_guessed": bool(t.lang_guessed), "lang_probability": t.lang_probability,
        "relayed": t.total_ms is not None,
        "reason": t.reason,  # audio was played for this turn
        "stt_ms": t.stt_ms, "translate_ms": t.translate_ms, "tts_first_audio_ms": t.tts_first_audio_ms,
        "total_ms": t.total_ms, "created_at": t.created_at.isoformat(),
    }


def _owned_session(session: Session, session_id: int, doctor: Doctor) -> InterpreterSession:
    sess = session.get(InterpreterSession, session_id)
    if sess is None:
        raise HTTPException(404, "session not found")
    appt = session.get(Appointment, sess.appointment_id)
    if session.get(Slot, appt.slot_id).doctor_id != doctor.id:
        raise HTTPException(403, "This session belongs to another doctor.")
    return sess


@router.post("/appointments/{appointment_id}/sessions")
async def start_session(
    appointment_id: int,
    req: StartRequest = Body(default_factory=StartRequest),
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
    manager: SessionManager = Depends(get_manager),
) -> dict:
    appt = session.get(Appointment, appointment_id)
    if appt is None:
        raise HTTPException(404, "appointment not found")
    if session.get(Slot, appt.slot_id).doctor_id != doctor.id:
        raise HTTPException(403, "This appointment belongs to another doctor.")
    lines: tuple[str, ...] = ()
    if req.kind == "prescription":
        rx = session.exec(select(Prescription).where(Prescription.appointment_id == appointment_id)).first()
        lines = tuple(prescription_lines(rx))
        if not lines:
            raise HTTPException(409, "Save the prescription before explaining it.")
    patient_lang = req.patient_lang or appt.language
    if patient_lang not in PATIENT_LANGS:
        raise HTTPException(422, f"patient language must be one of {', '.join(PATIENT_LANGS)}")

    # One live session per appointment: a new Start replaces an old one.
    for old_id in await manager.stop_appointment(appointment_id):
        old = session.get(InterpreterSession, old_id)
        if old and old.ended_at is None:
            old.ended_at = datetime.now(UTC)
            session.add(old)

    if req.doctor_gender and doctor.gender != req.doctor_gender:
        doctor.gender = req.doctor_gender
        session.add(doctor)
    patient = session.get(Patient, appt.patient_id)
    if req.patient_gender and patient.gender != req.patient_gender:
        patient.gender = req.patient_gender
        session.add(patient)

    sess = InterpreterSession(appointment_id=appointment_id, kind=req.kind,
                              doctor_lang=doctor.language, patient_lang=patient_lang)
    session.add(sess)
    if appt.status == AppointmentStatus.BOOKED:
        appt.status = AppointmentStatus.IN_CONSULTATION
        session.add(appt)
    session.commit()
    session.refresh(sess)
    key = manager.register(SessionInfo(
        sess.id, appointment_id, sess.kind, sess.doctor_lang, sess.patient_lang,
        doctor_gender=doctor.gender, patient_gender=patient.gender, prescription_lines=lines,
        patient_names=tuple(n for n in (patient.name, patient.name_en) if n),
    ))
    return {
        "session_id": sess.id,
        "kind": sess.kind,
        "doctor_lang": sess.doctor_lang,
        "patient_lang": sess.patient_lang,
        "doctor_gender": doctor.gender,
        "patient_gender": patient.gender,
        "connection_url": f"/api/sessions/{sess.id}/offer?key={key}",
        "ice_servers": ice_servers(manager.settings),
    }


@router.post("/sessions/{session_id}/offer")
async def session_offer(
    session_id: int,
    body: dict = Body(...),
    key: str = Query(default=""),
    manager: SessionManager = Depends(get_manager),
) -> dict:
    run = manager.check(session_id, key)
    if run is None:
        raise HTTPException(403, "invalid session key")
    try:
        return await manager.offer(run, body)
    except PipelineStartError as e:
        raise HTTPException(500, str(e)) from e


@router.patch("/sessions/{session_id}/offer", status_code=204)
async def session_ice(
    session_id: int,
    body: dict = Body(...),
    key: str = Query(default=""),
    manager: SessionManager = Depends(get_manager),
) -> Response:
    run = manager.check(session_id, key)
    if run is None:
        raise HTTPException(403, "invalid session key")
    await manager.patch(run, body)
    return Response(status_code=204)


@router.post("/sessions/{session_id}/stop")
async def stop_session(
    session_id: int,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
    manager: SessionManager = Depends(get_manager),
) -> dict:
    sess = _owned_session(session, session_id, doctor)
    await manager.stop(session_id)
    if sess.ended_at is None:
        sess.ended_at = datetime.now(UTC)
        session.add(sess)
        session.commit()
    return {"session_id": session_id, "ended_at": sess.ended_at.isoformat(), "turns": session_turns(session, session_id)}


def session_turns(session: Session, session_id: int) -> list[dict]:
    return [_turn(t) for t in session.exec(
        select(Turn).where(Turn.session_id == session_id).order_by(col(Turn.id))).all()]


@router.get("/sessions/{session_id}/turns")
def get_turns(
    session_id: int,
    session: Session = Depends(get_session),
    doctor: Doctor = Depends(current_doctor),
) -> list[dict]:
    _owned_session(session, session_id, doctor)
    return session_turns(session, session_id)
