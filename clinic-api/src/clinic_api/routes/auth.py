import logging

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, func, select

from clinic_api.auth import current_doctor, issue_token, revoke, verify_password
from clinic_api.db import get_session
from clinic_api.models import Doctor

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger(__name__)


class LoginRequest(BaseModel):
    email: str
    password: str


def doctor_public(d: Doctor) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "department": d.department,
        "language": d.language,
        "languages": d.languages or [],
        "email": d.email,
        "gender": d.gender,
    }


@router.post("/login")
def login(req: LoginRequest, session: Session = Depends(get_session)) -> dict:
    email = req.email.strip().lower()
    doctor = session.exec(select(Doctor).where(func.lower(Doctor.email) == email)).first()
    if doctor is None or not verify_password(req.password, doctor.password_hash):
        if session.exec(select(Doctor).where(Doctor.password_hash == None)).first():  # noqa: E711
            log.warning("login failed and some doctors have no login yet: run `uv run python -m clinic_api.backfill`")
        raise HTTPException(401, "Email or password is not correct.")
    token = issue_token(session, doctor.id)
    return {"token": token.token, "expires_at": token.expires_at.isoformat(), "doctor": doctor_public(doctor)}


@router.post("/logout", status_code=204)
def logout(authorization: str | None = Header(default=None), session: Session = Depends(get_session)) -> None:
    revoke(session, authorization)


@router.get("/me")
def me(doctor: Doctor = Depends(current_doctor)) -> dict:
    return doctor_public(doctor)
