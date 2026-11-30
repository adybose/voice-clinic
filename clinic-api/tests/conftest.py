import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from clinic_api import db
from clinic_api.config import Settings


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        clinic_db_path=tmp_path / "clinic.db",
        audio_dir=tmp_path / "audio",
        hospital_name="Test Hospital",
        doctor_demo_password="1234",
        demo_timezone="Asia/Kolkata",
        sarvam_api_key="test-sarvam",
        gemini_api_key="test-gemini",
    )


@pytest.fixture
def engine(settings):
    engine = db.make_engine(f"sqlite:///{settings.clinic_db_path}")
    db.set_engine(engine)
    db.init_db()
    yield engine
    db.set_engine(None)
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def client(engine, settings):
    from clinic_api.config import get_settings
    from clinic_api.main import app

    # Never let request handlers see the real settings (they point at data/).
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
