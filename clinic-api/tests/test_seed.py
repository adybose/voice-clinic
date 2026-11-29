from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlmodel import Session, select

from clinic_api.models import Appointment, Doctor, Patient, Slot
from clinic_api.seed import reset_and_seed

TODAY = date(2026, 11, 30)
IST = ZoneInfo("Asia/Kolkata")


def _audio_file(settings):
    settings.audio_dir.mkdir(parents=True, exist_ok=True)
    (settings.audio_dir / "rx").mkdir(exist_ok=True)
    f = settings.audio_dir / "rx" / "rx_1.wav"
    f.write_bytes(b"RIFF")
    return f


def test_reset_seeds_doctors_departments_and_slots(engine, settings):
    counts = reset_and_seed(engine, settings, today=TODAY)
    assert counts["departments"] == 6
    assert counts["doctors"] == 7
    assert counts["slots"] == 7 * 16 * 3

    with Session(engine) as s:
        doctors = s.exec(select(Doctor)).all()
        assert {d.department for d in doctors} == {
            "General Medicine", "Paediatrics", "Gynaecology", "Orthopaedics", "Dermatology", "ENT",
        }
        assert ("General Medicine", "kn-IN") in {(d.department, d.language) for d in doctors}
        assert all(d.name_hi and d.name_od for d in doctors)
        starts = sorted(sl.start_at for sl in s.exec(select(Slot)).all())
        assert starts[0].astimezone(IST) == datetime(2026, 11, 30, 9, 0, tzinfo=IST)
        assert starts[-1].astimezone(IST) == datetime(2026, 12, 2, 12, 45, tzinfo=IST)
        assert starts[0].tzinfo is not None and starts[0].utcoffset() == UTC.utcoffset(None)
        assert all(sl.status == "open" for sl in s.exec(select(Slot)).all())


def test_reset_is_idempotent_and_clears_data_and_audio(engine, settings):
    reset_and_seed(engine, settings, today=TODAY)
    with Session(engine) as s:
        p = Patient(phone="+919800000001")
        s.add(p)
        s.commit()
        s.refresh(p)
        slot = s.exec(select(Slot)).first()
        s.add(Appointment(patient_id=p.id, slot_id=slot.id, token=1, complaint_original="x", department="ENT"))
        s.commit()
    audio = _audio_file(settings)

    counts = reset_and_seed(engine, settings, today=TODAY)
    assert counts["slots"] == 336
    assert counts["audio_files_removed"] == 1
    assert not audio.exists()
    assert settings.audio_dir.is_dir()
    with Session(engine) as s:
        assert s.exec(select(Patient)).all() == []
        assert s.exec(select(Appointment)).all() == []


def test_reset_endpoint(client, settings):
    audio = _audio_file(settings)
    r = client.post("/api/admin/reset")
    assert r.status_code == 200
    body = r.json()
    assert body["slots"] == 7 * 16 * 3
    assert body["doctors"] == 7
    assert not audio.exists()
