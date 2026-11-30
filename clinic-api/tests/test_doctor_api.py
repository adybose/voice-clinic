from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlmodel import Session, select

from clinic_api.auth import hash_password, verify_password
from clinic_api.db import make_engine, migrate_add_columns
from clinic_api.models import AuthToken, Doctor

from .test_tools import PHONE, ai, api, book, dept  # noqa: F401  shared fixtures and helpers

SHETTY = "vikram.shetty@testhospital.example"


def doctor_id(engine, name):
    with Session(engine) as s:
        return s.exec(select(Doctor).where(Doctor.name == name)).one().id


def login(api, email=SHETTY, password="1234"):
    r = api.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# --- auth ----------------------------------------------------------------------

def test_password_hashing():
    stored = hash_password("1234")
    assert stored.startswith("scrypt$") and verify_password("1234", stored)
    assert not verify_password("4321", stored) and not verify_password("1234", None)
    assert hash_password("1234") != stored  # salted


def test_login_me_logout(api):
    r = api.post("/api/auth/login", json={"email": " Vikram.Shetty@TestHospital.example ", "password": "1234"})
    assert r.status_code == 200
    body = r.json()
    assert body["doctor"]["name"] == "Dr. Vikram Shetty" and body["doctor"]["email"] == SHETTY
    headers = {"Authorization": f"Bearer {body['token']}"}
    assert api.get("/api/auth/me", headers=headers).json()["name"] == "Dr. Vikram Shetty"
    assert api.post("/api/auth/logout", headers=headers).status_code == 204
    assert api.get("/api/auth/me", headers=headers).status_code == 401


def test_login_failures_do_not_say_which_part_was_wrong(api):
    bad_pw = api.post("/api/auth/login", json={"email": SHETTY, "password": "0000"})
    no_user = api.post("/api/auth/login", json={"email": "nobody@testhospital.example", "password": "1234"})
    assert bad_pw.status_code == no_user.status_code == 401
    assert bad_pw.json() == no_user.json() == {"detail": "Email or password is not correct."}


def test_expired_token(api, engine):
    headers = login(api)
    with Session(engine) as s:
        tok = s.exec(select(AuthToken)).one()
        tok.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        s.add(tok)
        s.commit()
    assert api.get("/api/auth/me", headers=headers).status_code == 401


# --- public pages ----------------------------------------------------------------

def test_clinic_header(api):
    assert api.get("/api/clinic").json() == {
        "hospital_name": "Test Hospital", "timezone": "Asia/Kolkata", "today": "2026-11-30",
        "now": "2026-11-30T02:30:00+00:00",
    }


def test_roster(api, ai):
    ai["gemini"].data = dept("ENT", "Sore throat")
    book(api, name="Aditya", complaint="गले में दर्द")
    r = api.get("/api/roster").json()
    assert r["date"] == "2026-11-30"
    assert r["departments"] == ["General Medicine", "Paediatrics", "Gynaecology", "Orthopaedics", "Dermatology", "ENT"]
    assert len(r["doctors"]) == 7
    shetty = next(d for d in r["doctors"] if d["name"] == "Dr. Vikram Shetty")
    assert (shetty["hours"], shetty["booked"], shetty["free"]) == ("09:00–13:00", 1, 15)
    assert shetty["languages"] == ["English", "Kannada"] and shetty["department"] == "ENT"
    assert api.get("/api/roster", params={"date": "2026-12-05"}).json()["doctors"] == []


def test_profile(api, engine):
    p = api.get(f"/api/doctors/{doctor_id(engine, 'Dr. Suresh Gowda')}").json()
    assert p["email"] == "suresh.gowda@testhospital.example"
    assert p["mobile"].startswith("+91 90000 0000") and p["languages"] == ["Kannada", "English"]
    assert p["language"] == "kn-IN" and "password_hash" not in p
    assert api.get("/api/doctors/999").status_code == 404


def test_day_list_visibility(api, engine, ai):
    ai["gemini"].data = dept("ENT", "Sore throat")
    first = book(api, name="आदित्य", age=35, complaint="गले में दर्द")
    book(api, name="Ruby", age=60, complaint="गले में खराश")
    shetty = doctor_id(engine, "Dr. Vikram Shetty")
    url = f"/api/doctors/{shetty}/appointments"

    public = api.get(url, params={"date": "2026-11-30"}).json()
    assert public["can_open"] is False
    assert [r["time"] for r in public["appointments"]] == ["09:00", "09:15"]
    row = public["appointments"][0]
    assert row["patient"] == {"name": "EN:आदित्य", "name_original": "आदित्य", "age": 35, "gender": "male", "language": "hi-IN"}
    assert "complaint_en" not in row and "complaint_original" not in row

    other = api.get(url, headers=login(api, "ananya.rao@testhospital.example")).json()
    assert other["can_open"] is False and "complaint_en" not in other["appointments"][0]

    owner = api.get(url, headers=login(api)).json()
    assert owner["can_open"] is True
    assert owner["appointments"][0]["id"] == first["appointment_id"]
    assert owner["appointments"][0]["complaint_en"] == "Sore throat"


def test_unknown_ids(api):
    assert api.get("/api/doctors/999/appointments").status_code == 404
    assert api.get("/api/appointments/999", headers=login(api)).status_code == 404


# --- appointment detail ------------------------------------------------------------

def test_detail_needs_the_owning_doctor(api, engine, ai):
    ai["gemini"].data = dept("ENT", "Sore throat")
    out = book(api, name="Ruby", age=60, complaint="ଗଳା ବିନ୍ଧୁଛି", language="od-IN",
               since_when="ସକାଳୁ", current_medicines="କିଛି ଔଷଧ ଖାଉନାହିଁ")
    url = f"/api/appointments/{out['appointment_id']}"
    assert api.get(url).status_code == 401
    assert api.get(url, headers=login(api, "ananya.rao@testhospital.example")).status_code == 403
    assert api.get(f"{url}/owner").json()["doctor"]["name"] == "Dr. Vikram Shetty"

    d = api.get(url, headers=login(api)).json()
    assert d["patient"]["name"] == "Ruby" and d["patient"]["name_original"] == "Ruby"
    assert (d["complaint_en"], d["complaint_original"]) == ("Sore throat", "ଗଳା ବିନ୍ଧୁଛି")
    assert (d["since_when_en"], d["since_when"]) == ("EN:ସକାଳୁ", "ସକାଳୁ")
    assert (d["current_medicines_en"], d["current_medicines"]) == ("EN:କିଛି ଔଷଧ ଖାଉନାହିଁ", "କିଛି ଔଷଧ ଖାଉନାହିଁ")
    assert d["phone_masked"] == "••••0001" and PHONE not in str(d)
    assert d["language_pair"] == {"doctor": "en-IN", "patient": "od-IN"}
    sms = next(e for e in d["events"] if e["kind"] == "sms")
    assert sms["payload"]["status"] == "sent" and sms["payload"]["to"] == "••••0001"


def test_events_need_login(api):
    out = book(api)
    assert api.get("/api/events").status_code == 401
    headers = login(api, "ananya.rao@testhospital.example")
    sms = api.get("/api/events", params={"appointment_id": out["appointment_id"], "kind": "sms"}, headers=headers).json()
    assert len(sms) == 1
    assert api.get("/api/events", params={"appointment_id": out["appointment_id"]}, headers=login(api)).status_code == 403


# --- migration ------------------------------------------------------------------------

def test_migrate_adds_missing_columns(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE doctors (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
                          "department VARCHAR NOT NULL, language VARCHAR NOT NULL, name_hi VARCHAR NOT NULL, "
                          "name_od VARCHAR NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"))
        conn.execute(text("INSERT INTO doctors VALUES (1, 'Dr. X', 'ENT', 'en-IN', '', '', '2026-11-30', '2026-11-30')"))
    added = migrate_add_columns(engine)
    assert {"doctors.email", "doctors.mobile", "doctors.languages", "doctors.password_hash"} <= set(added)
    assert migrate_add_columns(engine) == []  # idempotent
    with engine.begin() as conn:
        assert conn.execute(text("SELECT name, email FROM doctors")).one() == ("Dr. X", None)
        indexes = {r[1] for r in conn.execute(text("PRAGMA index_list('doctors')"))}
        assert "ix_doctors_email" in indexes


async def test_backfill_fills_english_fields_once(engine, settings, ai):
    from clinic_api.backfill import backfill
    from clinic_api.models import Appointment, Patient
    from clinic_api.seed import reset_and_seed

    from .test_tools import TODAY
    reset_and_seed(engine, settings, today=TODAY)
    with Session(engine) as s:
        d = s.exec(select(Doctor)).first()
        d.email = d.password_hash = None
        d.languages = None
        p = Patient(phone=PHONE, name="रूबी", name_key="rb", language="od-IN")
        s.add_all([d, p])
        s.commit()
        slot_id = 1
        s.add(Appointment(patient_id=p.id, slot_id=slot_id, token=1, complaint_original="पेट दर्द",
                          complaint_en="Stomach pain. Since: x. Current medicines: y.", since_when="कल से",
                          current_medicines="कुछ नहीं", department="General Medicine"))
        s.commit()
    counts = await backfill(engine, settings, ai["gemini"], ai["sarvam"])
    assert counts == {"doctors": 1, "patients": 1, "appointments": 1}
    with Session(engine) as s:
        p = s.exec(select(Patient)).one()
        a = s.exec(select(Appointment)).one()
        d = s.exec(select(Doctor).order_by(Doctor.id)).first()
        assert p.name_en == "EN:रूबी"
        assert (a.since_when_en, a.current_medicines_en) == ("EN:कल से", "EN:कुछ नहीं")
        assert a.complaint_en == "Stomach pain for 3 days, with fever"  # recomputed, no appended text
        assert d.email and verify_password("1234", d.password_hash) and d.languages
    assert await backfill(engine, settings, ai["gemini"], ai["sarvam"]) == {"doctors": 0, "patients": 0, "appointments": 0}


def test_login_without_backfill_logs_a_hint(api, engine, caplog):
    with Session(engine) as s:
        for d in s.exec(select(Doctor)).all():
            d.password_hash = None
            s.add(d)
        s.commit()
    r = api.post("/api/auth/login", json={"email": SHETTY, "password": "1234"})
    assert r.status_code == 401
    assert "clinic_api.backfill" in caplog.text
