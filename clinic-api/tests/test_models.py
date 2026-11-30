from datetime import UTC, date, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from clinic_api.events import log_event
from clinic_api.models import (
    Appointment,
    DepartmentRow,
    Doctor,
    DoctorQuestion,
    EventKind,
    EventLog,
    InterpreterSession,
    Patient,
    Prescription,
    Role,
    RoleSource,
    SessionKind,
    Slot,
    Turn,
    VisitSummary,
)


def _add(session, row):
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def test_create_and_read_every_table(session):
    dept = _add(session, DepartmentRow(name="General Medicine"))
    patient = _add(session, Patient(phone="+919800000001", name="Ramesh", age=34, language="hi-IN"))
    doctor = _add(session, Doctor(name="Dr. Test", department=dept.name, language="en-IN"))
    slot = _add(session, Slot(doctor_id=doctor.id, start_at=datetime(2026, 11, 30, 3, 30, tzinfo=UTC)))
    appt = _add(
        session,
        Appointment(
            patient_id=patient.id,
            slot_id=slot.id,
            token=1,
            complaint_original="3 दिन से पेट में दर्द है",
            complaint_en="Stomach pain for 3 days",
            department=dept.name,
        ),
    )
    sess = _add(
        session,
        InterpreterSession(
            appointment_id=appt.id, kind=SessionKind.CONSULTATION, doctor_lang="en-IN", patient_lang="hi-IN"
        ),
    )
    turn = _add(
        session,
        Turn(
            session_id=sess.id,
            role=Role.DOCTOR,
            role_source=RoleSource.ALTERNATION,
            detected_lang="en-IN",
            source_text="What is the problem?",
            translated_text="क्या परेशानी है?",
            stt_ms=300,
            translate_ms=1100,
            tts_first_audio_ms=400,
            total_ms=2600,
        ),
    )
    items = [{"medicine": "Paracetamol 500", "dose": "1 tablet", "timing": "night", "food_relation": "after food", "duration": "5 days"}]
    rx = _add(session, Prescription(appointment_id=appt.id, items=items, advice="Drink water", follow_up_date=date(2026, 12, 5)))
    summary = _add(session, VisitSummary(appointment_id=appt.id, summary_patient_lang="सारांश", summary_en="Summary"))
    q = _add(session, DoctorQuestion(patient_id=patient.id, appointment_id=appt.id, question_original="क्या मैं चाय पी सकता हूँ?"))
    ev = log_event(session, EventKind.SMS, {"to": patient.phone, "text": "टोकन 1"})

    rows = [
        (model, row.id)
        for model, row in [
        (DepartmentRow, dept), (Patient, patient), (Doctor, doctor), (Slot, slot), (Appointment, appt),
        (InterpreterSession, sess), (Turn, turn), (Prescription, rx), (VisitSummary, summary),
        (DoctorQuestion, q), (EventLog, ev),
        ]
    ]
    rx_id, turn_id, ev_id, appt_id, q_id, slot_id = rx.id, turn.id, ev.id, appt.id, q.id, slot.id
    session.expunge_all()
    for model, row_id in rows:
        got = session.get(model, row_id)
        assert got is not None, model.__tablename__
        assert got.created_at is not None
        if hasattr(got, "updated_at"):
            assert got.updated_at is not None

    assert session.get(Prescription, rx_id).items == items
    assert session.get(Turn, turn_id).total_ms == 2600
    assert session.get(EventLog, ev_id).payload["text"] == "टोकन 1"
    assert session.get(Appointment, appt_id).status == "booked"
    assert session.get(Slot, slot_id).start_at == datetime(2026, 11, 30, 3, 30, tzinfo=UTC)
    assert session.get(DoctorQuestion, q_id).status == "open"


def test_updated_at_changes_on_update(session):
    p = _add(session, Patient(phone="+919800000002"))
    before = p.updated_at
    p.name = "Sita"
    session.add(p)
    session.commit()
    session.refresh(p)
    assert p.updated_at >= before


def test_one_phone_can_hold_a_household(session):
    _add(session, Patient(phone="+919800000003", name="Aditya", name_key="dt"))
    _add(session, Patient(phone="+919800000003", name="Ruby", name_key="rb"))
    assert len(session.exec(select(Patient).where(Patient.phone == "+919800000003")).all()) == 2


def test_foreign_keys_enforced(session):
    session.add(Slot(doctor_id=999, start_at=datetime(2026, 11, 30, 3, 30, tzinfo=UTC)))
    with pytest.raises(IntegrityError):
        session.commit()


def test_select_works(session):
    _add(session, DepartmentRow(name="ENT"))
    assert session.exec(select(DepartmentRow)).one().name == "ENT"
