"""Event log helper: calls, SMS, tool calls and emergencies."""

from typing import Any

from sqlmodel import Session

from clinic_api.models import EventKind, EventLog


def log_event(session: Session, kind: EventKind | str, payload: dict[str, Any], *, commit: bool = True) -> EventLog:
    row = EventLog(kind=str(kind), payload=payload)
    session.add(row)
    if commit:
        session.commit()
        session.refresh(row)
    return row
