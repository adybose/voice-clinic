from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from clinic_api import triage
from clinic_api.ai.lang import detect_script
from clinic_api.config import get_settings
from clinic_api.deps import get_gemini, get_now, get_sarvam, get_sms_sender
from clinic_api.models import (
    Appointment, Doctor, DoctorQuestion, EventLog, Patient, Prescription, Slot,
)
from clinic_api.seed import reset_and_seed

from .fakes import FakeGemini, FakeSarvam, FakeSmsSender

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 8, 0, tzinfo=IST).astimezone(UTC)
PHONE = "+919876500001"
STOMACH = "3 दिन से पेट में दर्द है, बुखार भी है"


def gm(prompt):
    return {"is_emergency": False, "reason": "", "department": "General Medicine",
            "complaint_en": "Stomach pain for 3 days, with fever"}


@pytest.fixture
def ai():
    triage.clear_cache()
    return {"gemini": FakeGemini(gm), "sarvam": FakeSarvam(), "sms": FakeSmsSender()}


@pytest.fixture
def api(engine, settings, ai):
    from clinic_api.main import app

    reset_and_seed(engine, settings, today=TODAY)
    app.dependency_overrides.update({
        get_settings: lambda: settings,
        get_gemini: lambda: ai["gemini"],
        get_sarvam: lambda: ai["sarvam"],
        get_now: lambda: NOW,
        get_sms_sender: lambda: ai["sms"],
    })
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    triage.clear_cache()


def book(api, phone=PHONE, complaint=STOMACH, **kw):
    body = {"phone": phone, "complaint": complaint, "language": "hi-IN", "name": "रमेश", "age": 34,
            "since_when": "3 दिन", "current_medicines": "कोई नहीं", **kw}
    r = api.post("/api/tools/book_appointment", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def events(engine, kind):
    with Session(engine) as s:
        return [e.payload for e in s.exec(select(EventLog).where(EventLog.kind == kind)).all()]


# --- red flags ---------------------------------------------------------------

@pytest.mark.parametrize("complaint,lang", [
    ("कल रात से सीने में दर्द हो रहा है", "hi-IN"),
    ("मेरी माँ बेहोश हो गई है", "hi-IN"),
    ("ମୋର ଛାତିରେ ଯନ୍ତ୍ରଣା ହେଉଛି", "od-IN"),
    ("ମୁଁ ଗର୍ଭବତୀ, ରକ୍ତ ବାହାରୁଛି", "od-IN"),
    ("saans lene mein bahut takleef", "hi-IN"),
])
def test_red_flag_keywords_win_even_if_model_says_no(api, engine, complaint, lang):
    r = api.post("/api/tools/check_red_flags", json={"complaint": complaint, "language": lang}).json()
    assert r["is_emergency"] is True and r["next"] == "emergency"
    assert "108" in r["say"]
    assert detect_script(r["say"]) == lang
    assert len(events(engine, "emergency")) == 1


def test_red_flag_from_model(api, ai):
    ai["gemini"].data = lambda p: {"is_emergency": True, "reason": "seizure", "department": "General Medicine",
                                   "complaint_en": "My son is shaking and not answering"}
    r = api.post("/api/tools/check_red_flags", json={"complaint": "बेटा काँप रहा है और जवाब नहीं दे रहा", "language": "hi-IN"}).json()
    assert r["is_emergency"] is True and r["reason"] == "seizure"


def test_no_red_flag(api):
    r = api.post("/api/tools/check_red_flags", json={"complaint": STOMACH, "language": "hi-IN"}).json()
    assert r == {"is_emergency": False, "reason": "", "next": "continue", "say": ""}


def test_keywords_not_fooled_by_substrings():
    assert triage.keyword_flags("I need the benefits form") == []
    assert triage.keyword_flags("I have fits since morning") == ["seizure"]


def test_check_and_booking_share_one_model_call(api, ai):
    api.post("/api/tools/check_red_flags", json={"complaint": STOMACH, "language": "hi-IN"})
    book(api)
    assert len(ai["gemini"].triage_calls) == 1


# --- booking -----------------------------------------------------------------

def test_normal_booking(api, engine, ai):
    out = book(api)
    assert out["booked"] is True and out["already_booked"] is False
    assert out["department"] == "General Medicine"
    assert out["doctor"] == "Dr. Ananya Rao"
    assert (out["date"], out["time"], out["token"]) == ("2026-11-30", "09:00", 1)
    assert detect_script(out["say"]) == "hi-IN"
    assert out["say"].startswith("रमेश जी का नंबर लग गया है।") and out["patient_name"] == "रमेश"
    assert "अनन्या राव" in out["say"] and "सुबह 9 बजे" in out["say"] and "आज" in out["say"]

    with Session(engine) as s:
        appt = s.exec(select(Appointment)).one()
        assert appt.complaint_original == STOMACH
        assert appt.complaint_en == "Stomach pain for 3 days, with fever"
        assert (appt.since_when_en, appt.current_medicines_en) == ("EN:3 दिन", "EN:कोई नहीं")
        assert (appt.since_when, appt.language) == ("3 दिन", "hi-IN")
        assert s.get(Slot, appt.slot_id).status == "booked"
        p = s.exec(select(Patient)).one()
        assert (p.phone, p.name, p.age, p.language, p.name_en) == (PHONE, "रमेश", 34, "hi-IN", "EN:रमेश")

    sms = events(engine, "sms")
    assert len(sms) == 1 and sms[0]["status"] == "sent" and sms[0]["to"] == PHONE
    assert sms[0]["sid"].startswith("SM") and ai["sms"].sent == [(PHONE, sms[0]["text"])]
    assert "रमेश जी, टोकन नंबर 1" in sms[0]["text"] and "9:00" in sms[0]["text"]
    tools = events(engine, "tool")
    assert tools[-1]["tool"] == "book_appointment" and "latency_ms" in tools[-1]


def test_tokens_and_slot_order(api):
    a = book(api, phone="+919876500001")
    b = book(api, phone="+919876500002")
    c = book(api, phone="+919876500003")
    assert (a["doctor"], a["time"], a["token"]) == ("Dr. Ananya Rao", "09:00", 1)
    assert (b["doctor"], b["time"], b["token"]) == ("Dr. Suresh Gowda", "09:00", 1)
    assert (c["doctor"], c["time"], c["token"]) == ("Dr. Ananya Rao", "09:15", 2)


def test_odia_booking(api, ai):
    ai["gemini"].data = lambda p: {"is_emergency": False, "reason": "", "department": "ENT",
                                   "complaint_en": "Ear pain for two days"}
    out = book(api, complaint="ଦୁଇ ଦିନ ହେଲା କାନ ଯନ୍ତ୍ରଣା", language="od-IN", name="ସୀତା", since_when="ଦୁଇ ଦିନ")
    assert out["department"] == "ENT" and out["doctor"] == "Dr. Vikram Shetty"
    assert detect_script(out["say"]) == "od-IN"
    assert "ବିକ୍ରମ ଶେଟ୍ଟି" in out["say"] and "ଟୋକନ ନମ୍ବର 1" in out["say"]


def test_child_goes_to_paediatrics(api):
    out = book(api, age=6)
    assert out["department"] == "Paediatrics" and out["doctor"] == "Dr. Meera Iyer"


def test_booking_refused_on_emergency(api, engine):
    out = book(api, complaint="सीने में दर्द और पसीना आ रहा है")
    assert out["booked"] is False and out["is_emergency"] is True and "108" in out["say"]
    with Session(engine) as s:
        assert s.exec(select(Appointment)).all() == []
        assert s.exec(select(Patient)).all() == []
    assert len(events(engine, "emergency")) == 1


def test_repeat_caller_not_double_booked(api, engine):
    first = book(api)
    again = book(api, name="रमेश कुमार", age=35)
    assert again["booked"] is True and again["already_booked"] is True
    assert again["appointment_id"] == first["appointment_id"]
    assert again["say"].startswith("रमेश कुमार जी का नंबर पहले से लगा हुआ है।")  # as just spoken
    with Session(engine) as s:
        assert len(s.exec(select(Appointment)).all()) == 1
        p = s.exec(select(Patient)).one()
        assert (p.name, p.age) == ("रमेश", 35)  # same person: never renamed, age updated


def test_repeat_caller_with_a_different_problem_gets_a_new_visit(api, engine, ai):
    ai["gemini"].data = lambda p: {"is_emergency": False, "reason": "", "department": "ENT",
                                   "complaint_en": "Sore throat."}
    first = book(api, complaint="मुझे गले में दर्द है।")
    ai["gemini"].data = gm
    second = book(api, complaint="पेट में दर्द है")
    assert first["department"] == "ENT" and second["department"] == "General Medicine"
    assert second["booked"] is True and second["already_booked"] is False
    assert second["appointment_id"] != first["appointment_id"]
    with Session(engine) as s:
        assert len(s.exec(select(Appointment)).all()) == 2


def test_english_details_skip_latin_names(api, engine):
    book(api, name="Aditya Bose", since_when=None, current_medicines=None)
    with Session(engine) as s:
        p = s.exec(select(Patient)).one()
        appt = s.exec(select(Appointment)).one()
        assert p.name_en == "Aditya Bose"
        assert (appt.since_when_en, appt.current_medicines_en) == (None, None)


def test_no_slots(api, engine, ai):
    ai["gemini"].data = lambda p: {"is_emergency": False, "reason": "", "department": "Dermatology",
                                   "complaint_en": "Itchy rash"}
    with Session(engine) as s:
        derm = s.exec(select(Doctor).where(Doctor.department == "Dermatology")).one()
        for slot in s.exec(select(Slot).where(Slot.doctor_id == derm.id)).all():
            slot.status = "booked"
            s.add(slot)
        s.commit()
    out = book(api, complaint="शरीर पर खुजली वाले दाने")
    assert out["booked"] is False and out["reason"] == "no_slots"
    assert out["say"].startswith("माफ़ कीजिए")


def test_past_slots_are_skipped(api, engine):
    from clinic_api.main import app
    late = datetime(2026, 11, 30, 11, 50, tzinfo=IST).astimezone(UTC)
    app.dependency_overrides[get_now] = lambda: late
    out = book(api)
    assert (out["date"], out["time"]) == ("2026-11-30", "12:15")


def test_model_outage_falls_back_to_general_medicine(api, engine, ai):
    ai["gemini"].fail = True
    out = book(api, complaint="कान में दर्द है")
    assert out["booked"] is True and out["department"] == "General Medicine"
    with Session(engine) as s:
        appt = s.exec(select(Appointment)).one()
        assert appt.complaint_en == "EN[कान में दर्द है]"  # Sarvam fallback
        assert (appt.since_when_en, appt.current_medicines_en) == ("EN[3 दिन]", "EN[कोई नहीं]")
        assert s.exec(select(Patient)).one().name_en == "Translit रमेश"


def test_model_outage_still_catches_keyword_emergency(api, ai):
    ai["gemini"].fail = True
    out = book(api, complaint="बच्चे को दौरा पड़ा")
    assert out["is_emergency"] is True and out["booked"] is False


def test_bad_phone_is_rejected(api):
    r = api.post("/api/tools/book_appointment", json={"phone": "", "complaint": STOMACH})
    assert r.status_code == 422


def test_age_in_words_is_ignored_digits_are_parsed(api):
    assert book(api, age="34 साल")["booked"] is True


# --- lookup / pre-call -------------------------------------------------------

def precall(api, number):
    r = api.post("/api/tools/pre_call", json={"event": "call_inbound", "call_inbound": {
        "agent_id": 1, "workflow_run_id": 9, "from_number": number, "to_number": "+15550000000"}})
    assert r.status_code == 200
    return r.json()["initial_context"]


def test_pre_call_new_caller(api, engine):
    ctx = precall(api, PHONE)
    assert ctx["caller_status"] == "new" and ctx["caller_known"] == "no" and ctx["patient_name"] == ""
    assert ctx["hospital_name"] == "Test Hospital"
    assert events(engine, "call")[-1]["caller_status"] == "new"


def test_pre_call_known_caller_with_upcoming(api):
    book(api)
    ctx = precall(api, "98765 00001")  # local format normalises to +91
    assert ctx["caller_status"] == "known" and ctx["patient_name"] == "रमेश" and ctx["patient_age"] == "34"
    assert "टोकन नंबर 1" in ctx["upcoming_say"]


def test_pre_call_post_visit_caller(api, engine):
    out = book(api)
    with Session(engine) as s:
        s.add(Prescription(appointment_id=out["appointment_id"], items=[], patient_lang_text="रात को खाने के बाद एक गोली।",
                           finalised_at=NOW))
        s.commit()
    assert precall(api, PHONE)["caller_status"] == "post_visit"


def test_pre_call_without_number(api):
    assert precall(api, None)["caller_status"] == "new"


def test_lookup_patient(api):
    assert api.post("/api/tools/lookup_patient", json={"phone": PHONE}).json()["found"] is False
    book(api)
    out = api.post("/api/tools/lookup_patient", json={"phone": PHONE}).json()
    assert out["found"] is True and out["caller_status"] == "known"
    assert out["upcoming"][0]["token"] == 1 and out["upcoming"][0]["patient"] == "रमेश"
    assert out["household"] == [{"name": "रमेश", "age": 34, "language": "hi-IN"}]


# --- post-visit tools --------------------------------------------------------

def test_get_prescription(api, engine):
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()
    assert r["found"] is False and "पर्ची" in r["say"]
    out = book(api)
    with Session(engine) as s:
        s.add(Prescription(appointment_id=out["appointment_id"], items=[], patient_lang_text="रात को खाने के बाद एक गोली।",
                           finalised_at=NOW))
        s.commit()
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()
    assert r["found"] is True and r["say"].endswith("रात को खाने के बाद एक गोली।")


def test_unfinalised_prescription_is_not_read(api, engine):
    out = book(api)
    with Session(engine) as s:
        s.add(Prescription(appointment_id=out["appointment_id"], items=[], patient_lang_text="draft"))
        s.commit()
    assert api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()["found"] is False


def test_ask_doctor(api, engine):
    out = book(api)
    r = api.post("/api/tools/ask_doctor", json={"phone": PHONE, "question": "क्या मैं चाय पी सकता हूँ?"}).json()
    assert r["logged"] is True and detect_script(r["say"]) == "hi-IN"
    with Session(engine) as s:
        q = s.exec(select(DoctorQuestion)).one()
        assert q.appointment_id == out["appointment_id"]
        # English from the red-flag check that runs on every question (fake: the GM triage text)
        assert q.question_en == "Stomach pain for 3 days, with fever" and q.status == "open"
        assert r["answered"] is False and r["next"] == "continue"  # no saved prescription to answer from


def test_ask_doctor_unknown_caller_creates_patient(api, engine):
    r = api.post("/api/tools/ask_doctor", json={"phone": "+919000000009", "question": "ଔଷଧ କେବେ ଖାଇବି?", "language": "od-IN"}).json()
    assert detect_script(r["say"]) == "od-IN"
    with Session(engine) as s:
        assert s.exec(select(Patient)).one().language == "od-IN"


def test_sms_failure_keeps_text_in_event_log(api, engine, ai):
    from twilio.base.exceptions import TwilioRestException
    ai["sms"].error = TwilioRestException(400, "/Messages", "The number is unverified.", code=21608, method="POST")
    out = book(api)
    assert out["booked"] is True  # a failed SMS never fails the booking
    sms = events(engine, "sms")
    assert sms[0]["status"] == "failed" and "21608" in sms[0]["error"]
    assert "टोकन नंबर 1" in sms[0]["text"]


def test_sms_not_configured(api, engine):
    from clinic_api.main import app
    app.dependency_overrides[get_sms_sender] = lambda: None
    book(api)
    sms = events(engine, "sms")
    assert sms[0]["status"] == "failed" and sms[0]["error"] == "Twilio is not configured"


def test_already_booked_sends_no_second_sms(api, engine, ai):
    book(api)
    book(api)
    assert len(events(engine, "sms")) == 1 and len(ai["sms"].sent) == 1


# --- households: one phone, several patients ---------------------------------

def dept(name, en="x"):
    return lambda p: {"is_emergency": False, "reason": "", "department": name, "complaint_en": en}


def test_family_on_one_phone(api, engine, ai):
    """The user's scenario: self (ENT), child, mother, mother's throat, self again."""
    ai["gemini"].data = dept("ENT")
    me = book(api, complaint="मुझे गले में दर्द है।", name="Aditya", age=35)
    ai["gemini"].data = gm
    child = book(api, complaint="मेरे बच्चे को पेट में दर्द है", name="रोहन", age=5)
    mother = book(api, complaint="माँ के पेट में दर्द है", name="रूबी", age=60)
    ai["gemini"].data = dept("ENT")
    mother_throat = book(api, complaint="माँ के गले में दर्द है", name="रूबी", age=None)
    me_again = book(api, complaint="गले में दर्द हो रहा है।", name="आदित्य", age=None)

    assert child["department"] == "Paediatrics" and child["patient_name"] == "रोहन"
    assert mother["department"] == "General Medicine" and mother["patient_name"] == "रूबी"
    # Mother's ENT visit is her own, not the caller's ENT booking.
    assert mother_throat["already_booked"] is False and mother_throat["appointment_id"] != me["appointment_id"]
    assert (mother_throat["doctor"], mother_throat["time"]) == (me["doctor"], "09:15")
    assert mother_throat["token"] == 2
    # The caller again, name now in Devanagari: their own ENT visit is reused.
    assert me_again["already_booked"] is True and me_again["appointment_id"] == me["appointment_id"]
    assert me_again["say"].startswith("आदित्य जी का नंबर पहले से लगा हुआ है।")
    assert mother_throat["say"].startswith("रूबी जी का नंबर लग गया है।")

    with Session(engine) as s:
        people = {p.name: p for p in s.exec(select(Patient)).all()}
        assert set(people) == {"Aditya", "रोहन", "रूबी"}
        assert people["रूबी"].age == 60 and people["Aditya"].age == 35
        owners = {a.id: a.patient_id for a in s.exec(select(Appointment)).all()}
        assert owners[child["appointment_id"]] == people["रोहन"].id
        assert owners[mother["appointment_id"]] == owners[mother_throat["appointment_id"]] == people["रूबी"].id
        assert owners[me["appointment_id"]] == people["Aditya"].id
        assert len(owners) == 4


def test_name_is_required(api):
    r = api.post("/api/tools/book_appointment", json={"phone": PHONE, "complaint": STOMACH, "name": "  "})
    assert r.status_code == 422
    r = api.post("/api/tools/book_appointment", json={"phone": PHONE, "complaint": STOMACH})
    assert r.status_code == 422


def test_pre_call_household_never_guesses_a_name(api):
    book(api, name="Aditya", age=35)
    ctx = precall(api, PHONE)
    assert (ctx["patient_name"], ctx["patient_age"]) == ("Aditya", "35")
    book(api, name="Ruby", age=60, complaint="घुटने में दर्द")
    ctx = precall(api, PHONE)
    assert ctx["patient_name"] == "" and ctx["patient_age"] == ""
    assert ctx["household"] == "Aditya (35), Ruby (60)"
    assert "Aditya जी:" in ctx["upcoming_say"] and "Ruby जी:" in ctx["upcoming_say"]


def test_get_prescription_for_a_named_family_member(api, engine):
    me = book(api, name="Aditya", age=35)
    mum = book(api, name="Ruby", age=60, complaint="घुटने में दर्द")
    with Session(engine) as s:
        s.add(Prescription(appointment_id=mum["appointment_id"], items=[], patient_lang_text="रूबी की दवा।", finalised_at=NOW))
        s.commit()
    assert api.post("/api/tools/get_prescription", json={"phone": PHONE, "name": "Aditya"}).json()["found"] is False
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE, "name": "रूबी"}).json()
    assert r["found"] is True and r["patient_name"] == "Ruby" and r["say"].endswith("रूबी की दवा।")
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()
    assert r["found"] is True and r["appointment_id"] == mum["appointment_id"]
    assert me["appointment_id"] != mum["appointment_id"]


def test_ask_doctor_for_a_named_family_member(api, engine):
    book(api, name="Aditya", age=35)
    mum = book(api, name="Ruby", age=60, complaint="घुटने में दर्द")
    api.post("/api/tools/ask_doctor", json={"phone": PHONE, "name": "रूबी", "question": "दवा कब लें?"})
    with Session(engine) as s:
        q = s.exec(select(DoctorQuestion)).one()
        assert q.appointment_id == mum["appointment_id"]
        assert s.get(Patient, q.patient_id).name == "Ruby"



# --- M7: post-visit line -------------------------------------------------------

def finalise(engine, appointment_id, text="रात को खाना खाने के बाद एक गोली, पाँच दिन।", items=None):
    from clinic_api.models import VisitSummary
    with Session(engine) as s:
        s.add(Prescription(appointment_id=appointment_id, finalised_at=NOW, patient_lang_text=text,
                           items=items or [{"medicine": "Paracetamol 500 mg", "dose": "1 tablet", "timing": "night",
                                            "food_relation": "after food", "duration": "5 days"}]))
        s.add(VisitSummary(appointment_id=appointment_id, summary_en="Throat pain; paracetamol at night.",
                           summary_patient_lang="गले में दर्द; रात को दवा।"))
        s.commit()


def answering(answer):
    """Fake Gemini: triage for the red-flag check, `answer` for the post-visit answer call."""
    def data(prompt):
        if "The patient's question" in prompt:
            return answer
        return gm(prompt)
    return data


def test_greeting_for_new_known_and_post_visit_callers(api, engine):
    ctx = precall(api, PHONE)
    assert ctx["greeting_say"].startswith("नमस्ते, Test Hospital में आपका स्वागत है।")
    assert ctx["greeting_say"].endswith("बताइए, आपको क्या तकलीफ़ है?")
    out = book(api)
    assert precall(api, PHONE)["greeting_say"].startswith("नमस्ते रमेश जी, Test Hospital")
    finalise(engine, out["appointment_id"])
    ctx = precall(api, PHONE)
    assert ctx["rx_patient_name"] == "रमेश"
    assert "आपकी दवा की पर्ची हमारे पास है।" in ctx["greeting_say"]
    assert ctx["greeting_say"].endswith("या नया नंबर लगवाना है?")


def test_household_greeting_names_whose_prescription(api, engine):
    book(api, name="Aditya", age=35)
    mum = book(api, name="Ruby", age=60, complaint="घुटने में दर्द")
    finalise(engine, mum["appointment_id"])
    ctx = precall(api, PHONE)
    assert ctx["greeting_say"].startswith("नमस्ते, ") and "Ruby जी की दवा की पर्ची हमारे पास है।" in ctx["greeting_say"]


def test_read_back_names_the_patient_on_a_shared_phone_and_asks_whose(api, engine):
    me = book(api, name="Aditya", age=35)
    mum = book(api, name="Ruby", age=60, complaint="घुटने में दर्द")
    finalise(engine, mum["appointment_id"], "रूबी जी, घुटने के लिए एक गोली।")
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()
    assert r["found"] is True and r["say"].startswith("Ruby जी के लिए डॉक्टर ने यह लिखा है।")
    finalise(engine, me["appointment_id"])
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()
    assert r["needs_name"] is True and r["say"] == "किसकी पर्ची सुननी है? Aditya, Ruby, किसकी?"
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE, "name": "आदित्य"}).json()
    assert r["found"] is True and r["say"].endswith("पाँच दिन।")


def test_single_person_read_back_has_no_name(api, engine):
    finalise(engine, book(api)["appointment_id"])
    r = api.post("/api/tools/get_prescription", json={"phone": PHONE}).json()
    assert r["say"].startswith("डॉक्टर ने आपके लिए यह लिखा है।")


def test_question_answered_from_the_prescription(api, engine, ai):
    finalise(engine, book(api)["appointment_id"])
    ai["gemini"].data = answering({"answerable": True, "answer": "रात को खाना खाने के बाद लीजिए।"})
    r = api.post("/api/tools/ask_doctor", json={"phone": PHONE, "question": "गोली खाने से पहले या बाद?"}).json()
    assert r["answered"] is True and r["next"] == "continue"
    assert r["say"] == "पर्ची में लिखा है: रात को खाना खाने के बाद लीजिए। और कुछ पूछना है?"
    prompt = [c for c in ai["gemini"].calls if "The patient's question" in c[0]][0]
    assert "Paracetamol 500 mg" in prompt[0] and "Throat pain" in prompt[0]  # only the saved record
    with Session(engine) as s:
        q = s.exec(select(DoctorQuestion)).one()
        assert (q.status, q.answer_given) == ("answered", "रात को खाना खाने के बाद लीजिए।")


@pytest.mark.parametrize("answer", [
    {"answerable": False, "answer": ""},
    {"answerable": True, "answer": "Take it after food."},  # not in the patient's language
])
def test_question_not_in_the_prescription_goes_to_the_doctor(api, engine, ai, answer):
    finalise(engine, book(api)["appointment_id"])
    ai["gemini"].data = answering(answer)
    r = api.post("/api/tools/ask_doctor", json={"phone": PHONE, "question": "क्या मैं चाय पी सकता हूँ?"}).json()
    assert r["answered"] is False and r["say"].startswith("आपका सवाल डॉक्टर के पास भेज दिया है।")
    with Session(engine) as s:
        q = s.exec(select(DoctorQuestion)).one()
        assert (q.status, q.answer_given) == ("open", None)


def test_question_with_a_red_flag_gets_emergency_advice(api, engine, ai):
    finalise(engine, book(api)["appointment_id"])
    ai["gemini"].data = answering({"answerable": True, "answer": "रात को।"})
    r = api.post("/api/tools/ask_doctor", json={"phone": PHONE, "question": "दवा के बाद सांस लेने में तकलीफ़ हो रही है"}).json()
    assert r["next"] == "emergency" and "108" in r["say"] and r["answered"] is False
    assert not [c for c in ai["gemini"].calls if "The patient's question" in c[0]]  # never answered
    with Session(engine) as s:
        q = s.exec(select(DoctorQuestion)).one()
        assert q.urgent is True and q.status == "open"
    assert events(engine, "emergency")


def test_question_when_gemini_is_down_goes_to_the_doctor(api, engine, ai):
    finalise(engine, book(api)["appointment_id"])
    ai["gemini"].fail = True
    r = api.post("/api/tools/ask_doctor", json={"phone": PHONE, "question": "गोली कब लेनी है?"}).json()
    assert r["answered"] is False and r["logged"] is True
