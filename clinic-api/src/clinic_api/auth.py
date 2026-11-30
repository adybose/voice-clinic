"""Provider login for the doctor app: scrypt password hashes and opaque bearer
tokens stored in SQLite. Prototype only: no signup, one demo password per seed."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Header, HTTPException
from sqlmodel import Session, col, delete

from clinic_api.db import get_session
from clinic_api.models import AuthToken, Doctor

TOKEN_TTL = timedelta(hours=12)
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        scheme, salt_hex, digest_hex = (stored or "").split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(digest.hex(), digest_hex)


def issue_token(session: Session, doctor_id: int, now: datetime | None = None) -> AuthToken:
    now = now or datetime.now(UTC)
    session.exec(delete(AuthToken).where(col(AuthToken.expires_at) < now))
    token = AuthToken(token=secrets.token_urlsafe(32), doctor_id=doctor_id, created_at=now, expires_at=now + TOKEN_TTL)
    session.add(token)
    session.commit()
    session.refresh(token)
    return token


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def token_doctor(session: Session, token: str | None) -> Doctor | None:
    if not token:
        return None
    row = session.get(AuthToken, token)
    if row is None or row.expires_at <= datetime.now(UTC):
        return None
    return session.get(Doctor, row.doctor_id)


def optional_doctor(
    authorization: str | None = Header(default=None), session: Session = Depends(get_session)
) -> Doctor | None:
    return token_doctor(session, _bearer(authorization))


def current_doctor(
    authorization: str | None = Header(default=None), session: Session = Depends(get_session)
) -> Doctor:
    doctor = token_doctor(session, _bearer(authorization))
    if doctor is None:
        raise HTTPException(401, "Please log in.", headers={"WWW-Authenticate": "Bearer"})
    return doctor


def revoke(session: Session, authorization: str | None) -> None:
    token = _bearer(authorization)
    if token:
        row = session.get(AuthToken, token)
        if row:
            session.delete(row)
            session.commit()
