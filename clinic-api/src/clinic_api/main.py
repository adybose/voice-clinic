"""FastAPI app for the Voice Clinic."""

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlmodel import Session

from clinic_api.config import get_settings
from clinic_api.db import get_engine, get_session, init_db
from clinic_api.routes import admin, auth, doctor, prescription, questions, sessions, tools


log = logging.getLogger("clinic_api")
NO_LOGIN_HINT = "Doctors have no login yet: run `uv run python -m clinic_api.backfill` in clinic-api/."


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    from clinic_api.backfill import doctors_without_login

    if doctors_without_login(get_engine()):
        log.warning(NO_LOGIN_HINT)
    from clinic_api.interpreter.manager import SessionManager

    _app.state.sessions = SessionManager(get_settings())
    yield
    await _app.state.sessions.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Voice Clinic API", lifespan=lifespan)

    origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    if settings.doctor_app_public_url:
        origins.append(settings.doctor_app_public_url.rstrip("/"))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_origin_regex=r"https://[a-z0-9-]+\.trycloudflare\.com",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health(session: Session = Depends(get_session)) -> dict:
        session.exec(text("SELECT 1"))
        return {"status": "ok", "db": "ok"}

    app.include_router(admin.router)
    app.include_router(tools.router)
    app.include_router(doctor.router)
    app.include_router(auth.router)
    app.include_router(sessions.router)
    app.include_router(prescription.router)
    app.include_router(questions.router)
    return app


app = create_app()
