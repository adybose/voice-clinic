from datetime import UTC, datetime

from sqlmodel import Session

from clinic_api.models import Prescription

from .test_doctor_api import login
from .test_tools import ai, api, book  # noqa: F401

ANANYA = "ananya.rao@testhospital.example"
RX = {
    "items": [
        {"medicine": " Paracetamol 500 mg ", "dose": "1 tablet", "timing": "morning and night",
         "food_relation": "after food", "duration": "5 days"},
        {"medicine": "Probiotic", "dose": "1 capsule", "timing": "night", "food_relation": "after food", "duration": "5 days"},
    ],
    "advice": "Drink warm water. Rest.",
    "follow_up_date": "2026-12-05",
}


def setup(api):
    appt = book(api)["appointment_id"]  # General Medicine -> Dr. Ananya Rao
    return appt, login(api, ANANYA)


def test_save_and_read(api):
    appt, h = setup(api)
    url = f"/api/appointments/{appt}/prescription"
    assert api.get(url, headers=h).json() is None
    out = api.put(url, json=RX, headers=h).json()
    assert out["status"] == "draft" and out["items"][0]["medicine"] == "Paracetamol 500 mg"
    assert out["advice"] == "Drink warm water. Rest." and out["follow_up_date"] == "2026-12-05"
    assert api.get(url, headers=h).json()["items"] == out["items"]


def test_only_the_owning_doctor(api):
    appt, _ = setup(api)
    url = f"/api/appointments/{appt}/prescription"
    assert api.put(url, json=RX).status_code == 401
    assert api.put(url, json=RX, headers=login(api)).status_code == 403  # Dr. Shetty


def test_validation(api):
    appt, h = setup(api)
    url = f"/api/appointments/{appt}/prescription"
    assert api.put(url, json={**RX, "items": []}, headers=h).status_code == 422
    assert api.put(url, json={**RX, "items": [{"medicine": "  "}]}, headers=h).status_code == 422
    assert api.put(url, json={**RX, "items": [RX["items"][0]] * 11}, headers=h).status_code == 422
    assert api.put(url, json={**RX, "follow_up_date": "2026-11-01"}, headers=h).status_code == 422


def test_editing_clears_the_generated_version_and_ending_locks_it(api, engine):
    appt, h = setup(api)
    url = f"/api/appointments/{appt}/prescription"
    api.put(url, json=RX, headers=h)
    with Session(engine) as s:
        rx = s.get(Prescription, 1)
        rx.patient_lang_text, rx.patient_lang_back_en = "हिंदी", "English"
        s.add(rx)
        s.commit()
    assert api.get(url, headers=h).json()["status"] == "ready"
    out = api.put(url, json=RX, headers=h).json()
    assert out["status"] == "draft" and out["patient_text"] is None
    with Session(engine) as s:
        rx = s.get(Prescription, 1)
        rx.finalised_at = datetime.now(UTC)
        s.add(rx)
        s.commit()
    assert api.put(url, json=RX, headers=h).status_code == 409
