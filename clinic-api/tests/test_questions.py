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


# --- T7.3: the doctor's reply, called and sent by SMS -------------------------------

import time

import pytest
from sqlmodel import select

from clinic_api.deps import get_dograh
from clinic_api.dograh import DograhError
from clinic_api.models import EventLog, QuestionReply


class FakeDograh:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    async def start_call(self, agent_uuid, phone, context):
        self.calls.append((agent_uuid, phone, context))
        if self.fail:
            raise DograhError("Dograh HTTP 400: no telephony")
        return "run-77"


def reply_ai(prompt):
    """Fake Gemini: the reply in Hindi, its back-translation, else triage."""
    if "Do I need to come back" in prompt or "Come back after" in prompt:
        return {"text": "पाँच दिन बाद दोबारा दिखाने आइए।"}
    if "पाँच दिन बाद" in prompt:
        return {"english": "Come back after five days."}
    from .test_tools import gm
    return gm(prompt)


@pytest.fixture
def replying(api, ai, settings):
    from clinic_api.main import app
    dograh = FakeDograh()
    settings.dograh_reply_agent_hi, settings.dograh_reply_agent_od = "agent-hi", "agent-od"
    settings.reply_sms_fallback_secs = 30
    ai["gemini"].data = reply_ai
    app.dependency_overrides[get_dograh] = lambda: dograh
    return dograh


def open_question(api, engine):
    appt = book(api)["appointment_id"]
    finalise(engine, appt)
    ask(api, "क्या मुझे दोबारा वापस आना है?")
    h = owner_headers(api, appt)
    return api.get("/api/doctor-questions?status=open", headers=h).json()[0]["id"], h


def reply_row(engine, qid):
    with Session(engine) as s:
        return s.exec(select(QuestionReply).where(QuestionReply.question_id == qid)).one()


def sms_events(engine):
    with Session(engine) as s:
        return [e.payload for e in s.exec(select(EventLog).where(EventLog.kind == "sms")).all()
                if e.payload.get("kind") == "doctor_reply"]


def test_preview_translates_and_back_translates(api, engine, replying):
    qid, h = open_question(api, engine)
    r = api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    assert r.status_code == 200, r.text
    reply = r.json()["reply"]
    assert reply["status"] == "draft" and reply["text_patient"] == "पाँच दिन बाद दोबारा दिखाने आइए।"
    assert reply["back_en"] == "Come back after five days." and reply["language"] == "hi-IN"
    assert replying.calls == []  # nothing is called before Confirm
    other = login(api, SHETTY)
    assert api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "x"}, headers=other).status_code == 403
    assert api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "  "}, headers=h).status_code == 422


def test_preview_in_the_wrong_language_is_refused(api, engine, replying, ai):
    qid, h = open_question(api, engine)
    ai["gemini"].data = lambda p: {"text": "Come back after five days."} if "Come back" in p else reply_ai(p)
    r = api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    assert r.status_code == 503


def test_confirm_calls_the_patient_then_the_webhook_sends_the_sms_once(api, engine, replying, ai):
    qid, h = open_question(api, engine)
    api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    assert api.post(f"/api/doctor-questions/{qid}/reply/confirm", headers=h).json()["reply"]["status"] == "calling"
    agent, phone, ctx = replying.calls[0]
    assert (agent, phone, ctx["question_id"], ctx["caller_number"]) == ("agent-hi", "+919876500001", qid, "+919876500001")
    assert ctx["reply_text"] == "पाँच दिन बाद दोबारा दिखाने आइए।"
    assert ctx["reply_say"].startswith("नमस्ते रमेश जी, Test Hospital से फ़ोन है। आपने डॉक्टर से पूछा था: क्या मुझे दोबारा वापस आना है?")
    assert reply_row(engine, qid).call_run_id == "run-77" and sms_events(engine) == []
    assert api.get("/api/doctor-questions/count", headers=h).json()["open"] == 0  # replied is not open
    assert api.post(f"/api/doctor-questions/{qid}/reply/confirm", headers=h).status_code == 409

    out = api.post("/api/tools/reply_call_done", json={"question_id": qid, "workflow_run_id": "run-77", "duration": "42.5"}).json()
    assert out["status"] == "called" and out["sms_status"] == "sent"
    assert reply_row(engine, qid).call_seconds == 42
    sms = sms_events(engine)
    assert len(sms) == 1 and sms[0]["text"] == "Test Hospital: रमेश जी, आपके सवाल पर डॉक्टर का जवाब: पाँच दिन बाद दोबारा दिखाने आइए।"
    api.post("/api/tools/reply_call_done", json={"question_id": qid, "duration": "42"})
    assert len(sms_events(engine)) == 1  # never a second SMS
    assert len([b for _, b in ai["sms"].sent if "डॉक्टर का जवाब" in b]) == 1


def test_unanswered_call_still_sends_the_sms(api, engine, replying):
    qid, h = open_question(api, engine)
    api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    api.post(f"/api/doctor-questions/{qid}/reply/confirm", headers=h)
    out = api.post("/api/tools/reply_call_done", json={"question_id": qid, "duration": ""}).json()
    assert (out["status"], out["sms_status"]) == ("not_reached", "sent")
    assert len(replying.calls) == 1  # no second call


def test_call_that_cannot_be_placed_sends_the_sms_at_once(api, engine, replying):
    replying.fail = True
    qid, h = open_question(api, engine)
    api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    api.post(f"/api/doctor-questions/{qid}/reply/confirm", headers=h)
    r = reply_row(engine, qid)
    assert r.status == "call_failed" and "no telephony" in r.call_error and r.sms_status == "sent"


def test_sms_safety_net_when_the_call_never_reports(api, engine, replying, settings):
    settings.reply_sms_fallback_secs = 0.05
    qid, h = open_question(api, engine)
    api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    api.post(f"/api/doctor-questions/{qid}/reply/confirm", headers=h)
    for _ in range(40):
        if reply_row(engine, qid).sms_status in ("sent", "failed"):
            break
        time.sleep(0.05)
    r = reply_row(engine, qid)
    assert (r.status, r.sms_status) == ("not_reached", "sent")


def test_odia_patient_gets_the_odia_agent(api, engine, replying, ai):
    from clinic_api.models import Patient
    qid, h = open_question(api, engine)
    with Session(engine) as s:
        p = s.exec(select(Patient)).first()
        p.language = "od-IN"
        s.add(p)
        s.commit()
    ai["gemini"].data = lambda prompt: ({"text": "ପାଞ୍ଚ ଦିନ ପରେ ପୁଣି ଆସନ୍ତୁ।"} if "Come back after" in prompt
                                        else {"english": "Come back after five days."} if "ପାଞ୍ଚ" in prompt else reply_ai(prompt))
    api.post(f"/api/doctor-questions/{qid}/reply/preview", json={"text": "Come back after 5 days."}, headers=h)
    api.post(f"/api/doctor-questions/{qid}/reply/confirm", headers=h)
    agent, _, ctx = replying.calls[0]
    assert agent == "agent-od" and ctx["reply_say"].startswith("ନମସ୍କାର रमेश ଜୀ, Test Hospital ରୁ ଫୋନ କରାଯାଉଛି।")
