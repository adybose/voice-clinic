"""Database tables. Datetimes are timezone-aware: SQLModel stores them as UTC
and returns them in UTC. Convert to DEMO_TIMEZONE only for display and read-back."""

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Column, Index
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Department(StrEnum):
    GENERAL_MEDICINE = "General Medicine"
    PAEDIATRICS = "Paediatrics"
    GYNAECOLOGY = "Gynaecology"
    ORTHOPAEDICS = "Orthopaedics"
    DERMATOLOGY = "Dermatology"
    ENT = "ENT"


class SlotStatus(StrEnum):
    OPEN = "open"
    BOOKED = "booked"


class AppointmentStatus(StrEnum):
    BOOKED = "booked"
    IN_CONSULTATION = "in_consultation"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class SessionKind(StrEnum):
    CONSULTATION = "consultation"
    PRESCRIPTION = "prescription"


class Role(StrEnum):
    DOCTOR = "doctor"
    PATIENT = "patient"


class RoleSource(StrEnum):
    ALTERNATION = "alternation"
    LANGUAGE_CHECK = "language_check"


class QuestionStatus(StrEnum):
    OPEN = "open"  # for the doctor
    ANSWERED = "answered"  # the phone line answered it from the saved prescription
    CLOSED = "closed"  # the doctor marked it done
    REPLIED = "replied"  # the doctor replied; the patient is called and sent an SMS


class EventKind(StrEnum):
    CALL = "call"
    SMS = "sms"
    TOOL = "tool"
    EMERGENCY = "emergency"


class Timestamped(SQLModel):
    created_at: datetime = Field(default_factory=utcnow, nullable=False)
    updated_at: datetime = Field(
        default_factory=utcnow, nullable=False, sa_column_kwargs={"onupdate": utcnow}
    )


class DepartmentRow(Timestamped, table=True):
    __tablename__ = "departments"
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True)


class Patient(Timestamped, table=True):
    __tablename__ = "patients"
    id: int | None = Field(default=None, primary_key=True)
    # One phone can hold a household (a family sharing a phone); a person is
    # phone + name_key (see names.py).
    phone: str = Field(index=True)
    name: str | None = None
    name_en: str | None = None  # Latin letters, for the doctor app
    gender: str | None = None  # female | male; guessed from the name at booking, doctor can change it
    name_key: str = Field(default="", index=True)
    age: int | None = None
    language: str = "hi-IN"


class Doctor(Timestamped, table=True):
    __tablename__ = "doctors"
    id: int | None = Field(default=None, primary_key=True)
    name: str
    # Name without title in the patient scripts, for read-back and SMS.
    name_hi: str = ""
    name_od: str = ""
    department: str = Field(index=True)
    language: str  # the language the interpreter uses for this doctor
    # Profile and provider login (demo data; see seed.py).
    email: str | None = Field(default=None, unique=True, index=True)
    mobile: str | None = None
    languages: list[str] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    password_hash: str | None = None
    gender: str | None = None  # female | male: picks the interpreter voice for the doctor's words


class Slot(Timestamped, table=True):
    __tablename__ = "slots"
    __table_args__ = (Index("ix_slots_doctor_start", "doctor_id", "start_at"),)
    id: int | None = Field(default=None, primary_key=True)
    doctor_id: int = Field(foreign_key="doctors.id")
    start_at: datetime
    status: str = SlotStatus.OPEN


class Appointment(Timestamped, table=True):
    __tablename__ = "appointments"
    id: int | None = Field(default=None, primary_key=True)
    patient_id: int = Field(foreign_key="patients.id", index=True)
    slot_id: int = Field(foreign_key="slots.id", unique=True)
    token: int
    complaint_original: str
    complaint_en: str | None = None
    # FR-B2 follow-ups, in the caller's words.
    since_when: str | None = None
    current_medicines: str | None = None
    since_when_en: str | None = None
    current_medicines_en: str | None = None
    language: str = "hi-IN"
    department: str
    status: str = AppointmentStatus.BOOKED


class InterpreterSession(Timestamped, table=True):
    __tablename__ = "sessions"
    id: int | None = Field(default=None, primary_key=True)
    appointment_id: int = Field(foreign_key="appointments.id", index=True)
    kind: str
    doctor_lang: str
    patient_lang: str
    started_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None


class Turn(Timestamped, table=True):
    __tablename__ = "turns"
    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="sessions.id", index=True)
    role: str
    role_source: str
    detected_lang: str | None = None
    source_text: str
    translated_text: str | None = None
    corrected_text: str | None = None  # the intended words when the transcript had a clear mishearing
    unsure: bool = False
    skipped: bool | None = None  # short or cut-off and unclear: shown "Not translated", nothing spoken
    reason: str | None = None  # why the translator was unsure (or why the turn was skipped)
    lang_probability: float | None = None  # Sarvam's language_probability for this utterance
    lang_guessed: bool | None = None  # the language is a guess (script and code disagree, or low probability)
    stt_ms: int | None = None
    translate_ms: int | None = None
    tts_first_audio_ms: int | None = None
    total_ms: int | None = None


class Prescription(Timestamped, table=True):
    __tablename__ = "prescriptions"
    id: int | None = Field(default=None, primary_key=True)
    appointment_id: int = Field(foreign_key="appointments.id", unique=True)
    # Each item: medicine, dose, timing, food_relation, duration
    items: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    advice: str | None = None
    follow_up_date: date | None = None
    patient_lang_text: str | None = None
    patient_lang_back_en: str | None = None
    patient_lang_audio_path: str | None = None
    finalised_at: datetime | None = None


class VisitSummary(Timestamped, table=True):
    __tablename__ = "visit_summaries"
    id: int | None = Field(default=None, primary_key=True)
    appointment_id: int = Field(foreign_key="appointments.id", unique=True)
    summary_patient_lang: str
    summary_en: str


class DoctorQuestion(Timestamped, table=True):
    __tablename__ = "doctor_questions"
    id: int | None = Field(default=None, primary_key=True)
    patient_id: int = Field(foreign_key="patients.id", index=True)
    appointment_id: int | None = Field(default=None, foreign_key="appointments.id")
    question_original: str
    question_en: str | None = None
    status: str = QuestionStatus.OPEN
    answer_given: str | None = None  # what the phone line told the patient (status answered)
    urgent: bool | None = None  # a red flag in the question: emergency advice was given


class ReplyStatus(StrEnum):
    DRAFT = "draft"  # translated, waiting for the doctor's Confirm
    CALLING = "calling"  # the outbound call was placed
    CALLED = "called"  # the call was answered
    NOT_REACHED = "not_reached"  # the call ended without being answered
    CALL_FAILED = "call_failed"  # the call could not be placed


class QuestionReply(Timestamped, table=True):
    """The doctor's reply to a post-visit question (T7.3): reviewed, then called and SMSed."""

    __tablename__ = "question_replies"
    id: int | None = Field(default=None, primary_key=True)
    question_id: int = Field(foreign_key="doctor_questions.id", unique=True)
    language: str
    text_en: str
    text_patient: str
    back_en: str
    status: str = ReplyStatus.DRAFT
    call_run_id: str | None = None
    call_seconds: int | None = None
    call_error: str | None = None
    sms_status: str | None = None  # queued | sent | failed
    confirmed_at: datetime | None = None
    finished_at: datetime | None = None


class EventLog(SQLModel, table=True):
    __tablename__ = "event_log"
    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow, index=True)


class AuthToken(SQLModel, table=True):
    """Opaque bearer token for a logged-in doctor (provider login in the doctor app)."""

    __tablename__ = "auth_tokens"
    token: str = Field(primary_key=True)
    doctor_id: int = Field(foreign_key="doctors.id", index=True)
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
