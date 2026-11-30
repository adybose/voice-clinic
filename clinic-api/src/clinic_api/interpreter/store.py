"""Saving interpreter turns and timings to SQLite (called from the pipeline)."""

from sqlmodel import Session

from clinic_api.db import get_engine
from clinic_api.interpreter.processors import TurnRecord
from clinic_api.models import Turn


def save_turn(session_id: int, record: TurnRecord) -> int:
    with Session(get_engine()) as s:
        turn = Turn(
            session_id=session_id,
            role=record.decision.role,
            role_source=record.decision.role_source,
            detected_lang=record.decision.detected_lang,
            source_text=record.source_text,
            translated_text=None if record.translation.unsure else record.translation.text,
            corrected_text=record.translation.corrected_source,
            unsure=record.translation.unsure,
            skipped=record.skipped,
            reason=(record.translation.reason or None) if record.translation.unsure else None,
            lang_probability=record.decision.language_probability,
            lang_guessed=record.decision.language_guessed,
            stt_ms=record.stt_ms,
            translate_ms=record.translation.latency_ms,
        )
        s.add(turn)
        s.commit()
        s.refresh(turn)
        return turn.id


def save_timing(turn_id: int, tts_first_audio_ms: int, total_ms: int) -> None:
    with Session(get_engine()) as s:
        turn = s.get(Turn, turn_id)
        if turn is None:
            return
        turn.tts_first_audio_ms = tts_first_audio_ms
        turn.total_ms = total_ms
        s.add(turn)
        s.commit()


def delete_turn(turn_id: int) -> None:
    """A skipped cut-off that was joined with its continuation (the joined turn replaces it)."""
    with Session(get_engine()) as s:
        turn = s.get(Turn, turn_id)
        if turn is not None:
            s.delete(turn)
            s.commit()
