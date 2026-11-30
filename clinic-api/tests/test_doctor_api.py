from sqlmodel import Session, select

from clinic_api.models import Doctor

from .test_tools import PHONE, api, ai, book, dept, gm  # noqa: F401  shared fixtures and helpers


def doctor_id(engine, name):
    with Session(engine) as s:
        return s.exec(select(Doctor).where(Doctor.name == name)).one().id


def test_list_doctors(api):
    doctors = api.get("/api/doctors").json()
    assert len(doctors) == 7
    assert {"name": "Dr. Suresh Gowda", "department": "General Medicine", "language": "kn-IN"}.items() <= next(
        d for d in doctors if d["name"] == "Dr. Suresh Gowda").items()


def test_day_list_in_time_order(api, engine, ai):
    ai["gemini"].data = dept("ENT", "Sore throat")
    first = book(api, name="Aditya", age=35, complaint="गले में दर्द")
    second = book(api, name="Ruby", age=60, complaint="गले में खराश")
    shetty = doctor_id(engine, "Dr. Vikram Shetty")
    body = api.get(f"/api/doctors/{shetty}/appointments", params={"date": "2026-11-30"}).json()
    assert body["date"] == "2026-11-30" and body["doctor"]["name"] == "Dr. Vikram Shetty"
    rows = body["appointments"]
    assert [r["id"] for r in rows] == [first["appointment_id"], second["appointment_id"]]
    assert rows[0] == {
        "id": first["appointment_id"], "token": 1, "date": "2026-11-30", "time": "09:00", "status": "booked",
        "department": "ENT", "patient": {"name": "Aditya", "age": 35, "language": "hi-IN"},
        "complaint_en": "Sore throat. Since: EN[3 दिन]. Current medicines: EN[कोई नहीं].",
        "complaint_original": "गले में दर्द",
    }


def test_default_date_is_today_and_other_days_empty(api, engine):
    book(api)
    ananya = doctor_id(engine, "Dr. Ananya Rao")
    assert api.get(f"/api/doctors/{ananya}/appointments").json()["date"] == "2026-11-30"
    assert len(api.get(f"/api/doctors/{ananya}/appointments").json()["appointments"]) == 1
    assert api.get(f"/api/doctors/{ananya}/appointments", params={"date": "2026-12-01"}).json()["appointments"] == []


def test_unknown_ids(api):
    assert api.get("/api/doctors/999/appointments").status_code == 404
    assert api.get("/api/appointments/999").status_code == 404


def test_detail_masks_phone_and_includes_sms(api):
    out = book(api)
    d = api.get(f"/api/appointments/{out['appointment_id']}").json()
    assert d["phone_masked"] == "••••0001" and PHONE not in str(d)
    assert d["language_pair"] == {"doctor": "en-IN", "patient": "hi-IN"}
    assert (d["since_when"], d["current_medicines"]) == ("3 दिन", "कोई नहीं")
    kinds = [e["kind"] for e in d["events"]]
    assert "sms" in kinds and "tool" in kinds
    sms = next(e for e in d["events"] if e["kind"] == "sms")
    assert sms["payload"]["status"] == "sent" and "टोकन नंबर 1" in sms["payload"]["text"]


def test_events_endpoint(api):
    out = book(api)
    sms = api.get("/api/events", params={"appointment_id": out["appointment_id"], "kind": "sms"}).json()
    assert len(sms) == 1
    assert len(api.get("/api/events", params={"limit": 2}).json()) == 2
