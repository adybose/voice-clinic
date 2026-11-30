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


# --- end of visit ---------------------------------------------------------------

import wave  # noqa: E402

from sqlmodel import select  # noqa: E402

from clinic_api import visit  # noqa: E402
from clinic_api.models import Appointment, InterpreterSession, Turn  # noqa: E402

PATIENT_TEXT = "रमेश जी,\nपैरासिटामोल पाँच सौ की एक गोली सुबह और रात को खाना खाने के बाद, पाँच दिन तक लीजिए।\nगुनगुना पानी पीजिए और आराम कीजिए।"


def visit_outputs(prompt):
    return {
        "patient_text": PATIENT_TEXT,
        "english": "Ramesh ji,\nTake one Paracetamol 500 tablet morning and night after food, for five days.\nDrink warm water and rest.",
        "summary_en": "Ramesh came with stomach pain and fever for 3 days. The doctor prescribed paracetamol.",
        "summary_patient_lang": "रमेश जी को तीन दिन से पेट दर्द और बुखार था। डॉक्टर ने पैरासिटामोल दी।",
    }


def ready_visit(api, engine, ai):
    appt, h = setup(api)
    api.put(f"/api/appointments/{appt}/prescription", json=RX, headers=h)
    with Session(engine) as s:  # a consultation transcript
        sess = InterpreterSession(appointment_id=appt, kind="consultation", doctor_lang="en-IN", patient_lang="hi-IN")
        s.add(sess)
        s.commit()
        s.refresh(sess)
        s.add_all([
            Turn(session_id=sess.id, role="doctor", role_source="alternation", source_text="What is the problem?",
                 translated_text="क्या तकलीफ है?"),
            Turn(session_id=sess.id, role="patient", role_source="alternation", source_text="पेट में दर्द है।",
                 translated_text="I have stomach pain."),
        ])
        s.commit()
    ai["gemini"].data = visit_outputs
    return appt, h


def test_end_builds_the_patient_version_for_review(api, engine, ai, settings):
    appt, h = ready_visit(api, engine, ai)
    out = api.post(f"/api/appointments/{appt}/end", headers=h).json()
    assert out["status"] == "ready" and out["patient_text"] == PATIENT_TEXT
    assert out["back_translation"].startswith("Ramesh ji")
    assert out["summary_en"].startswith("Ramesh came") and out["summary_patient_lang"].startswith("रमेश")
    assert out["audio_url"] == f"/api/appointments/{appt}/prescription/audio" and out["warning"] is None

    calls = [c for c in ai["gemini"].calls if c[1].get("system")]
    prompts = {c[1]["system"][:40]: c[0] for c in calls}
    rx_prompt = next(p for s_, p in prompts.items() if s_.startswith("You write a doctor's prescription"))
    assert "Paracetamol 500 mg: 1 tablet, morning and night, after food, 5 days" in rx_prompt
    assert "Advice: Drink warm water. Rest." in rx_prompt and "रमेश जी" in rx_prompt
    back_prompt = next(p for s_, p in prompts.items() if s_.startswith("Translate this Hindi text"))
    assert back_prompt == PATIENT_TEXT  # the back-translation sees only the patient text
    summary_prompt = next(p for s_, p in prompts.items() if s_.startswith("Write a short summary"))
    assert "Doctor: What is the problem?" in summary_prompt and "Patient: I have stomach pain." in summary_prompt
    summary_system = next(c[1]["system"] for c in calls if c[1]["system"].startswith("Write a short summary"))
    assert "Do not add any diagnosis" in summary_system

    audio = api.get(out["audio_url"], headers=h)
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/wav"
    assert (settings.audio_dir / f"rx-{appt}.wav").exists()
    assert api.get(out["audio_url"], headers=login(api)).status_code == 403


def test_confirm_finalises_and_the_phone_line_can_read_it(api, engine, ai):
    appt, h = ready_visit(api, engine, ai)
    assert api.post(f"/api/appointments/{appt}/end/confirm", headers=h).status_code == 409  # not prepared yet
    api.post(f"/api/appointments/{appt}/end", headers=h)
    out = api.post(f"/api/appointments/{appt}/end/confirm", headers=h).json()
    assert out["status"] == "final" and out["finalised_at"]
    with Session(engine) as s:
        assert s.get(Appointment, appt).status == "completed"
    phone = api.post("/api/tools/get_prescription", json={"phone": "+919876500001"}).json()
    assert phone["found"] is True and phone["say"].endswith(PATIENT_TEXT)
    assert api.post(f"/api/appointments/{appt}/end", headers=h).status_code == 409
    assert api.put(f"/api/appointments/{appt}/prescription", json=RX, headers=h).status_code == 409


def test_gemini_failure_saves_nothing(api, engine, ai):
    appt, h = ready_visit(api, engine, ai)
    ai["gemini"].fail = True
    r = api.post(f"/api/appointments/{appt}/end", headers=h)
    assert r.status_code == 503 and "try again" in r.json()["detail"]
    assert api.get(f"/api/appointments/{appt}/prescription", headers=h).json()["status"] == "draft"


def test_wrong_language_output_is_rejected(api, engine, ai):
    appt, h = ready_visit(api, engine, ai)
    ai["gemini"].data = lambda p: {**visit_outputs(p), "patient_text": "Take one tablet at night."}
    assert api.post(f"/api/appointments/{appt}/end", headers=h).status_code == 503


def test_end_needs_a_saved_prescription(api, ai):
    appt, h = setup(api)
    assert api.post(f"/api/appointments/{appt}/end", headers=h).status_code == 409


def test_tts_chunks_and_join():
    text = "\n".join(["क" * 1000, "ख" * 1000, "ग" * 1000])
    chunks = visit.tts_chunks(text, limit=2400)
    assert [len(c) for c in chunks] == [2001, 1000]
    assert visit.tts_chunks("x" * 5000, limit=2400) == ["x" * 2400, "x" * 2400, "x" * 200]
    import io

    def wav(n):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"\x00\x00" * n)
        return buf.getvalue()

    joined = visit.join_wavs([wav(100), wav(50)])
    with wave.open(io.BytesIO(joined)) as r:
        assert r.getnframes() == 150
