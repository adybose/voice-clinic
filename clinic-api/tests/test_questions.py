"""Doctor inbox (T7.2)."""

from sqlmodel import Session

from clinic_api.models import DoctorQuestion

from .test_doctor_api import login
from .test_tools import ai, api, book, finalise  # noqa: F401  shared fixtures and helpers

SHETTY = "vikram.shetty@testhospital.example"


def owner_headers(api, appointment_id):
    doc = api.get(f"/api/appointments/{appointment_id}/owner").json()["doctor"]
    email = api.get(f"/api/doctors/{doc['id']}").json()["email"]
    return login(api, email)


def ask(api, question, **kw):
    return api.post("/api/tools/ask_doctor", json={"phone": "+919876500001", "question": question, **kw}).json()


def test_inbox_shows_the_owners_questions_with_counts_and_close(api, engine):
    appt = book(api)["appointment_id"]
    finalise(engine, appt)
    ask(api, "क्या मैं चाय पी सकता हूँ?")  # fake Gemini: triage only, nothing answerable -> open
    with Session(engine) as s:
        s.add(DoctorQuestion(patient_id=1, appointment_id=appt, question_original="रात को?", status="answered",
                             answer_given="रात को खाना खाने के बाद।"))
        s.commit()
    h = owner_headers(api, appt)
    assert api.get("/api/doctor-questions/count", headers=h).json() == {"open": 1, "urgent": 0}
    rows = api.get("/api/doctor-questions", headers=h).json()
    assert {r["status"] for r in rows} == {"open", "answered"}
    open_q = next(r for r in rows if r["status"] == "open")
    assert open_q["question_original"] == "क्या मैं चाय पी सकता हूँ?" and open_q["patient"]["name_original"] == "रमेश"
    assert open_q["appointment"]["id"] == appt and "phone" not in str(open_q)
    answered = api.get("/api/doctor-questions?status=answered", headers=h).json()
    assert answered[0]["answer_given"] == "रात को खाना खाने के बाद।"
    assert api.get(f"/api/doctor-questions?appointment_id={appt}", headers=h).json() == rows
    r = api.post(f"/api/doctor-questions/{open_q['id']}/close", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "closed"
    assert api.get("/api/doctor-questions/count", headers=h).json()["open"] == 0


def test_urgent_questions_come_first(api, engine):
    appt = book(api)["appointment_id"]
    finalise(engine, appt)
    ask(api, "क्या मैं चाय पी सकता हूँ?")
    ask(api, "दवा के बाद सांस लेने में तकलीफ़ हो रही है")
    h = owner_headers(api, appt)
    rows = api.get("/api/doctor-questions?status=open", headers=h).json()
    assert rows[0]["urgent"] is True and rows[1]["urgent"] is False
    assert api.get("/api/doctor-questions/count", headers=h).json() == {"open": 2, "urgent": 1}


def test_other_doctors_cannot_see_or_close(api, engine):
    appt = book(api)["appointment_id"]
    ask(api, "दवा कब लें?")
    other = login(api, SHETTY)  # ENT, not the General Medicine owner
    assert api.get("/api/doctor-questions", headers=other).json() == []
    qid = api.get("/api/doctor-questions", headers=owner_headers(api, appt)).json()[0]["id"]
    assert api.post(f"/api/doctor-questions/{qid}/close", headers=other).status_code == 403
    assert api.get("/api/doctor-questions").status_code == 401
