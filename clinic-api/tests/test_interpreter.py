import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InputAudioRawFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.tests.utils import SleepFrame
from pipecat.tests.utils import run_test
from pipecat.transcriptions.language import Language
from sqlmodel import Session, select

from clinic_api.interpreter.manager import SessionManager
from clinic_api.interpreter.processors import EchoGate, TurnClock, TurnRouter, TurnSpokenFrame
from clinic_api.interpreter.translate import Translation, system_prompt, translate_turn
from clinic_api.interpreter.turns import DOCTOR, PATIENT, TurnState
from clinic_api.models import Appointment, InterpreterSession, Turn

from .fakes import FakeGemini, FakeSarvam

# --- turn rules ----------------------------------------------------------------


def test_doctor_speaks_first_then_alternation():
    s = TurnState("en-IN", "hi-IN")
    d = s.decide("हाँ, सो आदित्य जी।", "hi-IN")  # Hindi words, but the doctor always opens
    assert (d.role, d.role_source, d.listener_lang) == (DOCTOR, "first_turn", "hi-IN")
    s.complete(d, unsure=False)
    d = s.decide("...", None)
    assert d.role == PATIENT and d.listener_lang == "en-IN"


def test_language_overrides_the_expected_speaker():
    s = TurnState("en-IN", "hi-IN")
    s.turns_seen = 1  # mid-conversation
    d = s.decide("पेट में दर्द है", None)  # patient speaks before the doctor
    assert (d.role, d.role_source) == (PATIENT, "language_check")
    s.complete(d, unsure=False)  # now the doctor is expected
    s.complete(s.decide("What is the problem?", "en-IN"), unsure=False)  # doctor; patient expected
    d = s.decide("And since when?", "en-IN")  # doctor speaks twice in a row
    assert (d.role, d.role_source) == (DOCTOR, "language_check")


def test_written_script_beats_a_disagreeing_code_and_odia_code_is_mapped():
    s = TurnState("en-IN", "od-IN")
    s.turns_seen = 1
    d = s.decide("ମୋ ପେଟ ବିନ୍ଧୁଛି", "or-IN", 0.97)
    assert (d.role, d.detected_lang, d.language_guessed) == (PATIENT, "od-IN", False)
    d = s.decide("ok", "or-IN")  # Latin text, Odia code: what is written wins, as a guess
    assert (d.detected_lang, d.language_guessed) == ("en-IN", True)


def test_unknown_language_falls_back_to_alternation():
    s = TurnState("kn-IN", "od-IN")
    s.turns_seen = 1  # mid-conversation
    d = s.decide("???", None)
    assert (d.role, d.role_source) == (DOCTOR, "alternation")


def test_another_indian_language_is_the_patient_translated_from_what_was_heard():
    """Session 10: a Hindi patient slipped into Odia while the doctor was expected."""
    s = TurnState("en-IN", "hi-IN")
    s.turns_seen = 1  # mid-conversation
    d = s.decide("ଡକ୍ଟର ବାବୁ, ଆଉ କିଛି ଅଛି?", "od-IN")
    # "ଡକ୍ଟର ବାବୁ" addresses the doctor; either way it is the patient, translated from Odia.
    assert (d.role, d.speaker_lang, d.listener_lang) == (PATIENT, "od-IN", "en-IN")
    assert s.decide("ଆଉ କିଛି ଅଛି?", "od-IN").role_source == "other_language"
    assert s.repeat_line(d).startswith("କ୍ଷମା")  # a repeat request in the language heard
    k = TurnState("kn-IN", "od-IN")
    k.turns_seen = 1
    assert k.decide("ನನಗೆ ಜ್ವರ ಇದೆ", "kn-IN").role == DOCTOR  # the doctor's own Indian language
    assert k.decide("पेट दर्द", "hi-IN").role == PATIENT
    assert s.decide("What is the problem?", "en-IN").role == DOCTOR


async def test_session_10_replay():
    """Odia, Odia, English, Hindi -> patient, patient, doctor, patient; Odia translated to English."""
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1  # mid-conversation
    down, saved = await _router_run(state, lambda text: ok("Anything else, doctor?" if "ଆଉ" in text else
                                                         ("क्या कुछ और?" if text.startswith("Is") else "No, thank you.")),
                                    [T("ଆଉ କିଛି ଅଛି ଡାକ୍ତର?", Language.OR_IN), T("ଡକ୍ଟର ବାବୁ, ଆଉ କିଛି ଅଛି?", Language.OR_IN),
                                     T("Is there anything else I can help you with?"), T("नहीं नहीं, और कुछ नहीं।", Language.HI_IN)])
    calls = [x for x in saved if isinstance(x, tuple)]
    assert [(c[4], c[2], c[3]) for c in calls] == [
        ("patient", "od-IN", "en-IN"), ("patient", "od-IN", "en-IN"), ("doctor", "en-IN", "hi-IN"), ("patient", "hi-IN", "en-IN")]
    assert [t["source_lang"] for t in turns(down)] == ["od-IN", "od-IN", "en-IN", "hi-IN"]
    assert [d.language for d in settings_frames(down)] == [Language.EN_IN, Language.EN_IN, Language.HI_IN, Language.EN_IN]


def test_unsure_keeps_the_same_speaker_and_repeats_in_their_language():
    s = TurnState("en-IN", "hi-IN")
    s.turns_seen = 1  # mid-conversation
    d = s.decide("पेट", "hi-IN")
    s.complete(d, unsure=True)
    assert s.expected == PATIENT
    assert s.repeat_line(d) == "माफ़ कीजिए, कृपया फिर से बोलिए।"
    assert s.repeat_line(s.decide("What?", "en-IN")).startswith("Sorry")


# --- translator ---------------------------------------------------------------------


def test_prompt_has_languages_glossary_and_no_answering_rule():
    p = system_prompt("en-IN", "hi-IN")
    assert "from English to Hindi" in p and "tablet = गोली" in p
    assert "Never add, answer, advise or explain" in p


async def test_translate_ok():
    g = FakeGemini(lambda p: {"translation": "आपको क्या परेशानी है?", "unsure": False, "reason": ""})
    t = await translate_turn("What is the problem?", "en-IN", "hi-IN", g, FakeSarvam())
    assert (t.text, t.unsure, t.source) == ("आपको क्या परेशानी है?", False, "gemini")
    assert g.calls[0][1]["live"] is True and "from English to Hindi" in g.calls[0][1]["system"]


async def test_wrong_script_counts_as_unsure():
    g = FakeGemini(lambda p: {"translation": "You should take rest and drink water.", "unsure": False, "reason": ""})
    t = await translate_turn("पेट में दर्द है", "hi-IN", "en-IN", g, FakeSarvam())
    assert t.unsure is False  # English target, English text: fine
    t = await translate_turn("What is the problem?", "en-IN", "hi-IN", g, FakeSarvam())
    assert t.unsure is True and "not in Hindi" in t.reason


async def test_model_unsure_and_short_input():
    g = FakeGemini(lambda p: {"translation": "", "unsure": True, "reason": "cut off"})
    assert (await translate_turn("पेट में", "hi-IN", "en-IN", g, FakeSarvam())).unsure is True
    t = await translate_turn("a", "en-IN", "hi-IN", g, FakeSarvam())
    assert t.unsure is True and t.source == "none" and len(g.calls) == 1


async def test_context_and_correction():
    from clinic_api.interpreter.translate import ContextTurn
    g = FakeGemini(lambda p: {"translation": "आपको दर्द कहाँ है?", "corrected_source": "Where is your pain?",
                              "unsure": False, "reason": ""})
    t = await translate_turn("Where is your pen?", "en-IN", "hi-IN", g, FakeSarvam(), role="doctor",
                             context=[ContextTurn("patient", "मुझे गले में दर्द है।")])
    prompt = g.calls[0][0]
    assert "Patient: मुझे गले में दर्द है।" in prompt and prompt.endswith("Where is your pen?")
    assert "misheard" in g.calls[0][1]["system"]
    assert t.corrected_source == "Where is your pain?"
    g.data = lambda p: {"translation": "दर्द", "corrected_source": "दर्द", "unsure": False, "reason": ""}
    t = await translate_turn("Where is your pen?", "en-IN", "hi-IN", g, FakeSarvam())
    assert t.corrected_source is None  # a 'correction' in the wrong language is ignored


async def test_gemini_outage_uses_sarvam():
    t = await translate_turn("What is the problem?", "en-IN", "hi-IN", FakeGemini(fail=True), FakeSarvam())
    assert (t.text, t.source, t.unsure) == ("EN[What is the problem?]", "sarvam", False)


# --- processors -------------------------------------------------------------------


async def test_echo_gate_drops_mic_while_bot_speaks():
    t = [0.0]
    gate = EchoGate(tail_secs=0.3, clock=lambda: t[0])
    audio = InputAudioRawFrame(audio=b"\x00\x00" * 160, sample_rate=16000, num_channels=1)
    await run_test(
        gate,
        frames_to_send=[audio, BotStartedSpeakingFrame(), InputAudioRawFrame(audio=b"\x00\x00" * 160, sample_rate=16000, num_channels=1),
                        TranscriptionFrame("echo", "u", "now")],
        expected_down_frames=[InputAudioRawFrame, BotStartedSpeakingFrame],
    )
    assert gate.muted


async def test_echo_gate_opens_after_the_tail():
    t = [0.0]
    gate = EchoGate(tail_secs=0.3, clock=lambda: t[0])
    await run_test(gate, frames_to_send=[BotStartedSpeakingFrame(), BotStoppedSpeakingFrame()])
    assert gate.muted  # inside the 0.3 s tail
    t[0] = 0.31
    assert not gate.muted


partials: list[str] = []  # texts the router asked to translate as cut-off ("partial")


async def _router_run(state, translation, frames, voices=None, hold_secs=0.05, clock=None, delete_turn=None):
    """Runs TurnRouter over frames. `translation` is a Translation or a function (text) -> Translation."""
    saved = []

    async def translate(text, src, dst, role, context, gender=None, **kw):
        saved.append(("translate", text, src, dst, role, [(c.role, c.text) for c in context]))
        if kw.get("partial"):
            partials.append(text)
        return translation(text) if callable(translation) else translation

    def save(record):
        saved.append(record)
        return 40 + len([x for x in saved if not isinstance(x, tuple)])

    router = TurnRouter(state, translate, save, stop_secs=0.8, clock=clock or (lambda: 10.0),
                        voices=voices or {"doctor": "rahul", "patient": "priya"}, hold_secs=hold_secs,
                        delete_turn=delete_turn)
    down, _ = await run_test(router, frames_to_send=frames)
    return down, saved


def T(text, lang=Language.EN_IN):
    return TranscriptionFrame(text, "u", "now", lang)


def ok(text):
    return Translation(text, False, "", "gemini", 900)


def speaks(down):
    return [f.text for f in down if isinstance(f, TTSSpeakFrame)]


def settings_frames(down):
    return [f.delta for f in down if isinstance(f, TTSUpdateSettingsFrame)]


def turns(down):
    return [f.data for f in down if isinstance(f, RTVIServerMessageFrame) and f.data["type"] == "turn"]


async def test_router_relays_a_doctor_turn_in_hindi_in_the_doctors_voice():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, ok("आपको क्या परेशानी है?"),
                                    [VADUserStoppedSpeakingFrame(), T("What is the problem?")])
    assert saved[0] == ("translate", "What is the problem?", "en-IN", "hi-IN", "doctor", [])
    assert saved[1].decision.role == DOCTOR
    assert speaks(down) == ["आपको क्या परेशानी है?"]
    delta = settings_frames(down)[0]
    assert delta.language == Language.HI_IN and delta.voice == "rahul"
    assert TurnSpokenFrame in [type(f) for f in down]
    turn = turns(down)[0]
    assert turn["role"] == "doctor" and turn["translated_text"] == "आपको क्या परेशानी है?" and turn["skipped"] is False
    assert {"type": "status", "status": "translating"} in [f.data for f in down if isinstance(f, RTVIServerMessageFrame)]
    assert state.expected == PATIENT


async def test_patient_words_use_the_patients_voice_and_context_flows():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1  # mid-conversation
    down, saved = await _router_run(
        state, lambda text: ok("I have throat pain." if "गले" in text else "आपको कहाँ दर्द है?"),
        [T("मुझे गले में दर्द है।", Language.HI_IN), T("Where is your pain?")])
    deltas = settings_frames(down)
    assert (deltas[0].language, deltas[0].voice) == (Language.EN_IN, "priya")  # patient's words, her voice
    assert (deltas[1].language, deltas[1].voice) == (Language.HI_IN, "rahul")
    assert saved[2][5] == [("patient", "मुझे गले में दर्द है।")]  # second call sees the first turn


async def test_unsure_longer_turn_asks_the_same_speaker_to_repeat():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1  # mid-conversation
    down, _ = await _router_run(state, Translation("", True, "unclear", "gemini", 700),
                                [T("मुझे वो वाली चीज़ चाहिए थी।", Language.HI_IN), SleepFrame(sleep=0.15)])
    assert speaks(down) == ["माफ़ कीजिए, कृपया फिर से बोलिए।"]  # after waiting, in the patient's Hindi
    delta = settings_frames(down)[0]
    assert (delta.language, delta.voice) == (Language.HI_IN, "priya")
    turn = turns(down)[0]
    assert turn["unsure"] is True and turn["skipped"] is False and turn["translated_text"] is None
    assert state.expected == PATIENT  # same speaker again


async def test_short_unclear_turn_is_skipped_quietly():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, Translation("", True, "", "gemini", 600), [T("ये।", Language.HI_IN)])
    assert speaks(down) == [] and settings_frames(down) == []
    turn = turns(down)[0]
    assert turn["skipped"] is True and turn["unsure"] is True and turn["reason"]
    assert state.expected == DOCTOR  # nothing was relayed


async def test_noise_without_words_is_dropped():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, ok("x"), [T("0"), T("…")])
    assert saved == [] and turns(down) == [] and speaks(down) == []


async def test_fragment_is_held_and_joined_with_the_next_utterance():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, lambda text: ok("और यह पेट के अच्छे जीवाणुओं की दवा है।"),
                                    [T("And"), T("this is a probiotic.")], hold_secs=2)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["And this is a probiotic."]
    assert len(turns(down)) == 1


async def test_held_fragment_is_translated_alone_after_the_wait():
    from pipecat.tests.utils import SleepFrame

    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, ok("ठीक है, तो आप"), [T("Okay, so you"), SleepFrame(sleep=0.2)], hold_secs=0.05)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["Okay, so you"]
    assert speaks(down) == ["ठीक है, तो आप"]


async def test_lone_short_fragment_is_skipped_without_translating():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    down, saved = await _router_run(state, ok("मैं देख सकता हूँ।"), [T("That."), SleepFrame(sleep=0.2)], hold_secs=0.05)
    assert [x for x in saved if isinstance(x, tuple)] == []  # translator never called
    assert speaks(down) == [] and turns(down)[0]["skipped"] is True


async def test_router_never_speaks_anything_but_translation_or_repeat():
    state = TurnState("en-IN", "hi-IN")
    down, _ = await _router_run(state, ok("नमस्ते"), [T("Hello there."), T("   ")])
    assert speaks(down) == ["नमस्ते"]


async def test_corrected_source_is_reported():
    state = TurnState("en-IN", "hi-IN")
    t = Translation("आपको दर्द कहाँ है?", False, "", "gemini", 800, corrected_source="Where is your pain?")
    down, saved = await _router_run(state, t, [T("Where is your pen?")])
    turn = turns(down)[0]
    assert turn["source_text"] == "Where is your pen?" and turn["corrected_text"] == "Where is your pain?"


def test_voices_by_gender(settings):
    from clinic_api.interpreter.pipeline import SessionInfo, voices
    s = settings.model_copy(update={"interpreter_voice_female": "priya", "interpreter_voice_male": "rahul"})
    info = SessionInfo(1, 1, "consultation", "en-IN", "hi-IN", doctor_gender="female", patient_gender="male")
    assert voices(info, s) == {"doctor": "priya", "patient": "rahul"}
    assert voices(SessionInfo(1, 1, "consultation", "en-IN", "hi-IN"), s) == {"doctor": "rahul", "patient": "priya"}
    assert voices(info, settings) == {"doctor": None, "patient": None}  # no voices configured


def test_keyterms_only_for_the_sessions_languages():
    from clinic_api.ai.lang import detect_script
    from clinic_api.interpreter.keyterms import KEYTERMS_LIMIT, keyterms_for
    hindi = keyterms_for("en-IN", "hi-IN")
    assert 0 < len(hindi) <= KEYTERMS_LIMIT and "pain" in hindi and "बुखार" in hindi
    assert not any(detect_script(t) == "od-IN" for t in hindi)  # no Odia hints in a Hindi visit
    odia = keyterms_for("en-IN", "od-IN")
    assert "ଜ୍ୱର" in odia and not any(detect_script(t) == "hi-IN" for t in odia)


async def test_hesitation_sounds_are_dropped_but_short_answers_are_not():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, lambda text: ok("Yes." if "हाँ" in text else "हाँ।"),
                                    [T("Hmm."), T("उम्म", Language.HI_IN), T("हाँ।", Language.HI_IN), T("Yes.")])
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["हाँ।", "Yes."]


async def test_turn_clock_times_first_audio():
    timings = []
    t = [12.0]
    clock = TurnClock(save_timing=lambda *a: timings.append(a), clock=lambda: t[0])
    marker = TurnSpokenFrame(turn_id=7, listener="patient", speech_end=10.0, spoken_at=11.5)
    audio = TTSAudioRawFrame(audio=b"\x00\x00" * 160, sample_rate=24000, num_channels=1)
    down, _ = await run_test(clock, frames_to_send=[marker, audio, TTSAudioRawFrame(audio=b"\x00\x00" * 160, sample_rate=24000, num_channels=1)])
    assert timings == [(7, 500, 2000)]
    assert not any(isinstance(f, TurnSpokenFrame) for f in down)
    msgs = [f.data for f in down if isinstance(f, RTVIServerMessageFrame)]
    assert {"type": "turn_timing", "id": 7, "tts_first_audio_ms": 500, "total_ms": 2000} in msgs
    assert {"type": "status", "status": "speaking_to_patient"} in msgs


# --- session API ---------------------------------------------------------------------

from .test_doctor_api import login  # noqa: E402
from .test_tools import ai, api, book, dept  # noqa: E402,F401


class FakeTask:
    def __init__(self):
        self.cancelled = False

    async def cancel(self):
        self.cancelled = True


@pytest.fixture
def manager(api, settings):
    from clinic_api.main import app
    from clinic_api.routes.sessions import get_manager

    m = SessionManager(settings, build=lambda conn, info, s: FakeTask())
    app.dependency_overrides[get_manager] = lambda: m
    return m


def test_start_needs_the_owning_doctor(api, manager, ai):
    ai["gemini"].data = dept("ENT", "Sore throat")
    appt = book(api, name="Ruby", complaint="ଗଳା ବିନ୍ଧୁଛି", language="od-IN")["appointment_id"]
    url = f"/api/appointments/{appt}/sessions"
    assert api.post(url, json={}).status_code == 401
    assert api.post(url, json={}, headers=login(api, "ananya.rao@testhospital.example")).status_code == 403


def test_start_stores_languages_and_returns_offer_url(api, engine, manager, ai):
    ai["gemini"].data = dept("ENT", "Sore throat")
    appt = book(api, name="Ruby", complaint="ଗଳା ବିନ୍ଧୁଛି", language="od-IN")["appointment_id"]
    headers = login(api)
    r = api.post(f"/api/appointments/{appt}/sessions", json={"kind": "consultation"}, headers=headers).json()
    assert (r["doctor_lang"], r["patient_lang"], r["kind"]) == ("en-IN", "od-IN", "consultation")
    assert r["connection_url"].startswith(f"/api/sessions/{r['session_id']}/offer?key=")
    with Session(engine) as s:
        assert s.get(Appointment, appt).status == "in_consultation"
        assert s.get(InterpreterSession, r["session_id"]).patient_lang == "od-IN"

    override = api.post(f"/api/appointments/{appt}/sessions", json={"patient_lang": "hi-IN"}, headers=headers).json()
    assert override["patient_lang"] == "hi-IN"
    with Session(engine) as s:  # the earlier session was closed by the new Start
        assert s.get(InterpreterSession, r["session_id"]).ended_at is not None
    assert api.post(f"/api/appointments/{appt}/sessions", json={"patient_lang": "en-IN"}, headers=headers).status_code == 422


def test_offer_needs_the_session_key(api, manager):
    appt = book(api)["appointment_id"]
    r = api.post(f"/api/appointments/{appt}/sessions", json={}, headers=login(api, "ananya.rao@testhospital.example")).json()
    sid = r["session_id"]
    assert api.post(f"/api/sessions/{sid}/offer?key=wrong", json={"sdp": "x", "type": "offer"}).status_code == 403
    assert api.patch(f"/api/sessions/{sid}/offer?key=wrong", json={"pc_id": "p", "candidates": []}).status_code == 403


def test_stop_ends_the_session_and_returns_turns(api, engine, manager):
    appt = book(api)["appointment_id"]
    headers = login(api, "ananya.rao@testhospital.example")
    sid = api.post(f"/api/appointments/{appt}/sessions", json={}, headers=headers).json()["session_id"]
    assert api.post(f"/api/sessions/{sid}/stop", headers=login(api)).status_code == 403
    out = api.post(f"/api/sessions/{sid}/stop", headers=headers).json()
    assert out["session_id"] == sid and out["turns"] == [] and out["ended_at"]
    with Session(engine) as s:
        assert s.exec(select(InterpreterSession)).one().ended_at is not None
    assert api.get(f"/api/sessions/{sid}/turns", headers=headers).json() == []


async def _aiortc_offer() -> dict:
    from aiortc import RTCPeerConnection

    pc = RTCPeerConnection()
    pc.addTransceiver("audio", direction="sendrecv")
    pc.createDataChannel("chat")
    await pc.setLocalDescription(await pc.createOffer())
    offer = {"sdp": pc.localDescription.sdp, "type": "offer"}
    await pc.close()
    return offer


async def test_pipeline_start_failure_is_reported_not_swallowed(settings):
    from clinic_api.interpreter.manager import PipelineStartError
    from clinic_api.interpreter.pipeline import SessionInfo

    def broken(conn, info, s):
        raise RuntimeError("no Sarvam key")

    m = SessionManager(settings, build=broken)
    run = m.check(1, m.register(SessionInfo(1, 1, "consultation", "en-IN", "hi-IN")))
    with pytest.raises(PipelineStartError, match="no Sarvam key"):
        await m.offer(run, await _aiortc_offer())
    await m.shutdown()


async def test_runner_really_gets_the_pipeline(settings, monkeypatch):
    """Regression: add_workers() is a coroutine; without await the runner ran empty."""
    import clinic_api.interpreter.manager as mgr
    from clinic_api.interpreter.pipeline import SessionInfo

    added, ran = [], []

    class FakeRunner:
        def __init__(self, **kwargs):
            pass

        async def add_workers(self, *workers):
            added.extend(workers)

        async def run(self):
            ran.append(True)

    monkeypatch.setattr(mgr, "PipelineRunner", FakeRunner)
    task = FakeTask()
    m = SessionManager(settings, build=lambda conn, info, s: task)
    run = m.check(1, m.register(SessionInfo(1, 1, "consultation", "en-IN", "hi-IN")))
    answer = await m.offer(run, await _aiortc_offer())
    assert answer["type"] == "answer" and answer["pc_id"] in run.pc_ids
    await run.runner_task
    assert added == [task] and ran == [True]
    await m.shutdown()


def test_offer_route_returns_500_when_the_pipeline_cannot_start(api, settings):
    import asyncio

    from clinic_api.main import app
    from clinic_api.routes.sessions import get_manager

    def broken(conn, info, s):
        raise RuntimeError("no Sarvam key")

    m = SessionManager(settings, build=broken)
    app.dependency_overrides[get_manager] = lambda: m
    appt = book(api)["appointment_id"]
    start = api.post(f"/api/appointments/{appt}/sessions", json={},
                     headers=login(api, "ananya.rao@testhospital.example")).json()
    r = api.post(start["connection_url"], json=asyncio.run(_aiortc_offer()))
    assert r.status_code == 500 and "could not start" in r.json()["detail"]


def test_start_passes_genders_and_saves_the_doctors_choice(api, engine, manager, ai):
    from clinic_api.models import Patient
    ai["gemini"].data = dept("ENT", "Sore throat")
    appt = book(api, name="Ruby", complaint="ଗଳା ବିନ୍ଧୁଛି", language="od-IN")["appointment_id"]
    headers = login(api)  # Dr. Vikram Shetty: male
    r = api.post(f"/api/appointments/{appt}/sessions", json={}, headers=headers).json()
    assert (r["doctor_gender"], r["patient_gender"]) == ("male", "female")  # guessed at booking
    info = manager._sessions[r["session_id"]].info
    assert (info.doctor_gender, info.patient_gender) == ("male", "female")
    r = api.post(f"/api/appointments/{appt}/sessions", json={"patient_gender": "male"}, headers=headers).json()
    assert r["patient_gender"] == "male"
    with Session(engine) as s:
        assert s.exec(select(Patient)).one().gender == "male"
    assert api.post(f"/api/appointments/{appt}/sessions", json={"patient_gender": "other"}, headers=headers).status_code == 422


def test_start_saves_the_doctors_voice_choice(api, engine, manager, ai):
    from clinic_api.models import Doctor
    appt = book(api)["appointment_id"]  # Dr. Ananya Rao: female
    headers = login(api, "ananya.rao@testhospital.example")
    r = api.post(f"/api/appointments/{appt}/sessions", json={"doctor_gender": "male"}, headers=headers).json()
    assert r["doctor_gender"] == "male"
    assert manager._sessions[r["session_id"]].info.doctor_gender == "male"
    with Session(engine) as s:
        assert s.exec(select(Doctor).where(Doctor.name == "Dr. Ananya Rao")).one().gender == "male"
    assert api.get("/api/auth/me", headers=headers).json()["gender"] == "male"
    assert api.post(f"/api/appointments/{appt}/sessions", json={"doctor_gender": "x"}, headers=headers).status_code == 422


def test_prompt_lists_only_the_glossary_terms_in_the_utterance():
    p = system_prompt("en-IN", "hi-IN", "Take one tablet after food for fever.")
    assert "tablet = गोली" in p and "after food = खाना खाने के बाद" in p and "fever = बुखार" in p
    assert "syrup" not in p and "injection" not in p
    assert "Use these fixed terms" not in system_prompt("en-IN", "hi-IN", "Hello, how are you?")
    assert "दर्द = pain" in system_prompt("hi-IN", "en-IN", "मुझे पेट में दर्द है")


async def test_one_connection_is_reused_and_warmed():
    import httpx

    from clinic_api.ai.gemini import GeminiClient

    seen = []

    def handler(request):
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json={"name": "models/live-model"})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": '{"translation": "नमस्ते", "corrected_source": "", "unsure": false, "reason": ""}'}]}}]})

    from clinic_api.config import Settings
    s = Settings(gemini_api_key="k", gemini_live_model="live-model", gemini_live_thinking_level="minimal")
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gemini = GeminiClient(s, http=http)
    await gemini.warm()
    for _ in range(2):
        t = await translate_turn("Hello there.", "en-IN", "hi-IN", gemini, FakeSarvam())
        assert t.text == "नमस्ते"
    assert seen[0] == ("GET", "/v1beta/models/live-model")
    assert [m for m, _ in seen] == ["GET", "POST", "POST"]
    assert not http.is_closed  # the session's client stays open between turns
    await http.aclose()


async def test_speaker_gender_reaches_the_translator():
    g = FakeGemini(lambda p: {"translation": "मैं आपको दवा दूँगी।", "corrected_source": "", "unsure": False, "reason": ""})
    await translate_turn("I will give you medicine.", "en-IN", "hi-IN", g, FakeSarvam(), role="doctor", speaker_gender="female")
    assert "The doctor speaking is a woman" in g.calls[0][0]
    await translate_turn("I will give you medicine.", "en-IN", "hi-IN", g, FakeSarvam(), role="doctor")
    assert "speaking is a" not in g.calls[1][0]


async def test_router_passes_the_speakers_gender():
    got = []

    async def translate(text, src, dst, role, context, gender=None, **kw):
        got.append((role, gender))
        return Translation("नमस्ते", False, "", "gemini", 500)

    router = TurnRouter(TurnState("en-IN", "hi-IN"), translate, lambda r: 1, stop_secs=0.8,
                        genders={"doctor": "female", "patient": "male"})
    await run_test(router, frames_to_send=[T("Hello there."), T("मुझे दर्द है।", Language.HI_IN)])
    assert got == [("doctor", "female"), ("patient", "male")]


@pytest.mark.parametrize("text,unfinished", [
    ("You take this for", True),
    ("You can complete the course and.", True),
    ("मुझे दवा कब लेनी है और", True),
    ("Okay, so", True),
    ("And this is another medicine and", True),
    ("You can.", False),
    ("Is there anything else I can help you with?", False),
    ("Take rest.", False),
    ("दिन में दो बार।", False),
    ("Twice a day.", False),
    ("Where is your pain?", False),
])
def test_is_unfinished(text, unfinished):
    from clinic_api.interpreter.processors import is_unfinished
    assert is_unfinished(text) is unfinished


async def test_cut_sentence_is_joined_into_one_turn():
    from pipecat.tests.utils import SleepFrame

    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, lambda text: ok("इसे पाँच दिन तक लीजिए।"),
                                    [T("You take this for"), SleepFrame(sleep=0.1), T("5 days.")], hold_secs=1)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["You take this for 5 days."]
    assert speaks(down) == ["इसे पाँच दिन तक लीजिए।"]


async def test_unfinished_piece_nobody_completes_is_relayed_but_never_answered_with_repeat():
    from pipecat.tests.utils import SleepFrame

    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, Translation("", True, "cut off", "gemini", 600),
                                    [T("You can complete the course and."), SleepFrame(sleep=0.2)], hold_secs=0.05)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["You can complete the course and."]
    assert speaks(down) == []  # no "please repeat"
    assert turns(down)[0]["skipped"] is True


def test_explanation_session_needs_a_saved_prescription_and_carries_it(api, manager):
    appt = book(api)["appointment_id"]
    h = login(api, "ananya.rao@testhospital.example")
    url = f"/api/appointments/{appt}/sessions"
    assert api.post(url, json={"kind": "prescription"}, headers=h).status_code == 409
    api.put(f"/api/appointments/{appt}/prescription", headers=h, json={
        "items": [{"medicine": "Paracetamol 500 mg", "dose": "1 tablet", "timing": "night",
                   "food_relation": "after food", "duration": "5 days"}], "advice": "Rest."})
    r = api.post(url, json={"kind": "prescription"}, headers=h).json()
    info = manager._sessions[r["session_id"]].info
    assert info.kind == "prescription"
    assert info.prescription_lines == ("Paracetamol 500 mg: 1 tablet, night, after food, 5 days", "Advice: Rest.")
    plain = api.post(url, json={"kind": "consultation"}, headers=h).json()
    assert manager._sessions[plain["session_id"]].info.prescription_lines == ()


async def test_prescription_background_reaches_the_prompt():
    g = FakeGemini(lambda p: {"translation": "रात को एक गोली।", "corrected_source": "", "unsure": False, "reason": ""})
    bg = "The doctor is explaining this written prescription:\nParacetamol 500 mg: 1 tablet, night"
    await translate_turn("Take one at night.", "en-IN", "hi-IN", g, FakeSarvam(), role="doctor", background=bg)
    assert "Paracetamol 500 mg: 1 tablet, night" in g.calls[0][0]
    await translate_turn("Take one at night.", "en-IN", "hi-IN", g, FakeSarvam(), role="doctor")
    assert "written prescription" not in g.calls[1][0]


def test_saved_turns_remember_skipped_and_language(api, engine, manager):
    from clinic_api.models import InterpreterSession as IS
    appt = book(api)["appointment_id"]
    h = login(api, "ananya.rao@testhospital.example")
    sid = api.post(f"/api/appointments/{appt}/sessions", json={}, headers=h).json()["session_id"]
    with Session(engine) as s:
        assert s.get(IS, sid) is not None
        s.add(Turn(session_id=sid, role="patient", role_source="alternation", detected_lang="od-IN",
                   source_text="ହଁ।", unsure=True, skipped=True))
        s.commit()
    t = api.post(f"/api/sessions/{sid}/stop", headers=h).json()["turns"][0]
    assert t["skipped"] is True and t["unsure"] is True and t["source_lang"] == "od-IN"


async def test_held_words_are_not_joined_with_the_other_speakers_language():
    from pipecat.tests.utils import SleepFrame

    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(state, lambda text: ok("और।" if text == "And" else "No."),
                                    [T("And"), T("नहीं।", Language.HI_IN), SleepFrame(sleep=0.1)], hold_secs=2)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["And", "नहीं।"]


def test_doctor_addressing_the_patient_by_name_is_the_doctor():
    s = TurnState("en-IN", "hi-IN", ("आदित्य", "Aditya"))
    s.turns_seen = 1
    s.expected = PATIENT
    d = s.decide("ठीक है आदित्य जी, यह दवा लीजिए।", "hi-IN")
    assert (d.role, d.role_source) == (DOCTOR, "name")
    assert s.decide("Okay Mr. Aditya, take this.", "en-IN").role_source == "name"
    d = s.decide("मेरा नाम आदित्य है।", "hi-IN")  # no honorific: the patient
    assert (d.role, d.role_source) != (DOCTOR, "name") and d.role == PATIENT


def test_spoke_or_guessed_language():
    s = TurnState("en-IN", "hi-IN")
    s.turns_seen = 1
    d = s.decide("ধন্যবাদ ডক্টর।", "hi-IN")  # code says Hindi, text is Bengali
    assert (d.role, d.detected_lang, d.speaker_lang, d.language_guessed) == (PATIENT, "bn-IN", "bn-IN", True)
    d = s.decide("ଆଉ କିଛି?", "od-IN", 0.95)
    assert (d.detected_lang, d.language_guessed) == ("od-IN", False)
    assert s.decide("ଆଉ କିଛି?", "od-IN", 0.4).language_guessed is True
    assert s.decide("पेट दर्द है।", "hi-IN", None).language_guessed is False


async def test_router_reads_probability_and_repeats_bengali_in_hindi():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    unsure = Translation("", True, "unclear", "gemini", 500)
    f = T("ধন্যবাদ ডক্টর আরো কিছু বলবেন।", Language.HI_IN)
    f.result = {"language_probability": 0.62}
    down, saved = await _router_run(state, unsure, [f, SleepFrame(sleep=0.15)])
    call = [x for x in saved if isinstance(x, tuple)][0]
    assert (call[2], call[3]) == ("bn-IN", "en-IN")  # translated from what was written
    t = turns(down)[0]
    assert (t["source_lang"], t["lang_guessed"], t["lang_probability"]) == ("bn-IN", True, 0.62)
    assert [d.language for d in settings_frames(down)] == [Language.HI_IN]  # repeat request in Hindi
    assert speaks(down)[0].startswith("माफ़") or "दोबारा" in speaks(down)[0]


async def test_sessions_11_and_12_replay():
    """The user's visit: opening line in Hindi words, Bengali-script thanks, Odia question."""
    state = TurnState("en-IN", "hi-IN", ("आदित्य", "Aditya"))
    down, saved = await _router_run(state, lambda text: ok("x"), [
        T("हाँ, सो आदित्य जी।", Language.HI_IN), T("How are you feeling today?"),
        T("हाँ डॉक्टर, बस गले में दर्द है।", Language.HI_IN), T("ধন্যবাদ ডক্টর।", Language.HI_IN),
        T("ଆଉ କିଛି?", Language.OR_IN)])
    got = [(t["role"], t["source_lang"], t["lang_guessed"]) for t in turns(down)]
    assert got == [("doctor", "en-IN", False), ("doctor", "en-IN", False), ("patient", "hi-IN", False),
                   ("patient", "bn-IN", True), ("patient", "od-IN", False)]


@pytest.mark.parametrize("text", ["Ummmmm.", "mmmm", "Aaaaaa", "Hmmmm…", "आआआ", "उम्म्म", "हम्म।", "Uhh, umm."])
def test_stretched_sounds_are_fillers(text):
    from clinic_api.interpreter.processors import is_filler
    assert is_filler(text)


@pytest.mark.parametrize("text", ["Yes.", "हाँ।", "ना", "ହଁ", "Ah, my throat hurts.", "OK.", "Mom."])
def test_real_words_are_not_fillers(text):
    from clinic_api.interpreter.processors import is_filler
    assert not is_filler(text)


def test_fillers_are_stripped_at_the_edges_only():
    from clinic_api.interpreter.processors import strip_fillers
    assert strip_fillers("Hmm, it seems like you have.") == "it seems like you have."
    assert strip_fillers("Ummm so take this, hmm.") == "so take this."
    assert strip_fillers("A tablet twice a day.") == "A tablet twice a day."
    assert strip_fillers("Stick your tongue out, say ah.") == "Stick your tongue out, say ah."
    assert strip_fillers("आ गया।") == "आ गया।"


@pytest.mark.parametrize("text,expected", [
    ("It seems like you have.", True), ("I'll just.", True), ("No, no, nothing to worry about. I'll just.", True),
    ("Thank you.", False), ("Some throat infection.", False), ("Yes, you can.", False),
])
def test_paused_sentences_are_unfinished(text, expected):
    from clinic_api.interpreter.processors import is_unfinished
    assert is_unfinished(text) is expected


async def test_session_16_replay_no_repeat_requests():
    """'Hmm, it seems like you have.' + 'Some throat infection.' and 'I'll just.' + 'Just give…'."""
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1

    def tr(text):
        return Translation("", True, "incomplete", "gemini", 600) if text.endswith(("have", "just")) else ok("ठीक।")
    down, saved = await _router_run(state, tr, [
        T("Stick your tongue out, say ah."), T("Aaaaa."),
        T("Hmm, it seems like you have."), T("Some throat infection."),
        T("No, no, nothing to worry about. I'll just."), T("Just give you few medicines."),
        SleepFrame(sleep=0.15)], hold_secs=1)
    assert [x[1] for x in saved if isinstance(x, tuple)] == [
        "Stick your tongue out, say ah.", "it seems like you have some throat infection.",
        "No, no, nothing to worry about. I'll just just give you few medicines."]
    assert not any("repeat" in t.lower() for t in speaks(down))


async def test_unclear_turn_then_other_speaker_is_skipped_quietly_without_a_second_translation():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1

    def tr(text):
        return Translation("", True, "unclear", "gemini", 600) if text.startswith("Take the blue") else ok("Okay.")
    down, saved = await _router_run(state, tr, [
        T("Take the blue one in the evening please."), T("ठीक है डॉक्टर।", Language.HI_IN),
        SleepFrame(sleep=0.15)], hold_secs=1)
    calls = [x[1] for x in saved if isinstance(x, tuple)]
    assert calls == ["Take the blue one in the evening please.", "ठीक है डॉक्टर।"]
    t = turns(down)
    assert (t[0]["role"], t[0]["skipped"]) == ("doctor", True) and t[1]["role"] == "patient"
    assert speaks(down) == ["Okay."]


async def test_unclear_doctor_turn_asks_in_english_after_waiting():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    down, saved = await _router_run(state, Translation("", True, "unclear", "gemini", 600),
                                    [T("Take the blue one in the evening please."), SleepFrame(sleep=0.15)])
    assert len([x for x in saved if isinstance(x, tuple)]) == 1  # not translated twice
    assert [d.language for d in settings_frames(down)] == [Language.EN_IN]
    assert len(speaks(down)) == 1 and turns(down)[0]["skipped"] is False


def _gemini_returning(data):
    class G:
        async def generate_json(self, *a, **k):
            from clinic_api.ai.gemini import GeminiResult
            return GeminiResult(data, "m", 5, 1)
    return G()


async def test_a_correction_may_not_add_words():
    from clinic_api.interpreter.translate import translate_turn
    r = await translate_turn("That.", "en-IN", "hi-IN", _gemini_returning(
        {"translation": "मैं देख सकता हूँ।", "corrected_source": "That I can see.", "unsure": False, "reason": "",
         "speaker": "doctor"}), None)
    assert (r.unsure, r.corrected_source, r.reason, r.speaker) == (True, None, "cut off", "doctor")
    r = await translate_turn("Now see this medicines.", "en-IN", "hi-IN", _gemini_returning(
        {"translation": "अब इन दवाओं को देखिए।", "corrected_source": "Now see these medicines.", "unsure": False,
         "reason": "", "speaker": "unclear"}), None)
    assert (r.unsure, r.corrected_source, r.speaker) == (False, "Now see these medicines.", None)


def test_mid_sentence_hesitations_are_removed():
    from clinic_api.interpreter.processors import strip_fillers
    assert strip_fillers("no problem. uh, I'll give you some medicines.") == "no problem. I'll give you some medicines."
    assert strip_fillers("Okay, so uh let's take a look.") == "Okay, so let's take a look."
    assert strip_fillers("Stick your tongue out, say ah.") == "Stick your tongue out, say ah."


def _hinted(table):
    def tr(text):
        unsure, out, speaker = table[text]
        return Translation(out, unsure, "", "gemini", 500, None, speaker)
    return tr


async def test_session_18_replay():
    state = TurnState("en-IN", "hi-IN", ("आदित्य", "Aditya"))
    state.turns_seen = 1
    table = {
        "Okay, so let's take a look.": (False, "ठीक है, देख लेते हैं।", "doctor"),
        "से आ।": (True, "", "doctor"),
        "So I can see.": (False, "तो मैं देख सकता हूँ।", "doctor"),
        "That there is some inflammation.": (False, "कि थोड़ी सूजन है।", "doctor"),
    }
    down, saved = await _router_run(state, _hinted(table), [
        T("Okay, so uh let's take a look."), T("से आ।", Language.HI_IN), T("So I can see."), T("That."),
        SleepFrame(sleep=0.15), T("There is some inflammation.")], hold_secs=0.05)
    t = turns(down)
    assert [(x["role"], x["skipped"]) for x in t] == [
        ("doctor", False), ("doctor", True), ("doctor", False), ("doctor", True), ("doctor", False)]
    assert t[1]["role_source"] == "context"  # "say aa" heard as Hindi, placed by the conversation
    # "That." (skipped) is rejoined with its continuation: what the doctor actually said.
    assert _removed(down) == [t[3]["id"]] and t[4]["source_text"] == "That there is some inflammation."
    assert speaks(down) == ["ठीक है, देख लेते हैं।", "तो मैं देख सकता हूँ।", "कि थोड़ी सूजन है।"]


async def test_doctors_english_written_in_devanagari_is_shown_in_english_and_relayed():
    """Turn 251: "Say aaaa" came back as "से आ।"."""
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    state.expected = PATIENT

    def tr(text):
        return Translation("Say ah.", False, "", "gemini", 500, "बोलो आ।", "doctor")
    down, _ = await _router_run(state, tr, [T("से आ।", Language.HI_IN)])
    t = turns(down)[0]
    assert (t["role"], t["role_source"], t["relayed"]) == ("doctor", "context", True)
    assert (t["source_text"], t["corrected_text"], t["translated_text"]) == ("से आ।", "Say ah.", "बोलो आ।")
    assert (t["source_lang"], t["target_lang"]) == ("en-IN", "hi-IN")
    assert speaks(down) == ["बोलो आ।"]
    delta = settings_frames(down)[0]
    assert (delta.language, delta.voice) == (Language.HI_IN, "rahul")  # the doctor's voice, in Hindi
    assert state.expected == PATIENT


async def test_long_or_first_turns_are_not_relabelled():
    state = TurnState("en-IN", "hi-IN")
    long = "मुझे तीन दिन से गले में बहुत दर्द है।"
    first = "हाँ, सो आदित्य जी।"
    down, _ = await _router_run(state, _hinted({first: (False, "हाँ, तो आदित्य जी।", "patient"),
                                                long: (False, "My throat hurts.", "doctor")}),
                                [T(first, Language.HI_IN), T(long, Language.HI_IN)])
    assert [(x["role"], x["role_source"]) for x in turns(down)] == [("doctor", "first_turn"), ("patient", "alternation")]


PHANTOM = ("खांसी, जुकाम, गले में दर्द, पेट, पेट दर्द, सिरदर्द, छाती, उल्टी, दस्त, चक्कर, सूजन, गोली, दवा, "
           "खाना खाने से पहले, खाना खाने के बाद।")


def test_echo_of_the_hint_list_is_recognised():
    from clinic_api.interpreter.keyterms import echoes_keyterms, keyterms_for
    terms = keyterms_for("en-IN", "hi-IN")
    assert echoes_keyterms(PHANTOM, terms)
    assert not echoes_keyterms("मुझे खांसी और बुखार है।", terms)
    assert not echoes_keyterms("दर्द, बुखार।", terms)
    assert not echoes_keyterms("Fever, cough and a sore throat since Monday, doctor.", terms)


async def _router_with_terms(state, translation, frames, **kw):
    from clinic_api.interpreter.keyterms import keyterms_for
    saved = []

    async def translate(text, src, dst, role, context, gender=None, **kw):
        saved.append(("translate", text))
        return translation

    router = TurnRouter(state, translate, lambda r: saved.append(r) or 50, stop_secs=0.8, clock=lambda: 10.0,
                        voices={"doctor": "rahul", "patient": "priya"}, hold_secs=0.05,
                        keyterms=keyterms_for("en-IN", "hi-IN"), **kw)
    down, _ = await run_test(router, frames_to_send=frames)
    return down, saved


async def test_router_drops_the_phantom_hint_list():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    f = T(PHANTOM, Language.HI_IN)
    f.result = {"language_probability": 0.146}
    down, saved = await _router_with_terms(state, Translation("", True, "list", "gemini", 500), [f, SleepFrame(sleep=0.15)])
    assert saved == [] and speaks(down) == [] and turns(down) == []


async def test_very_low_confidence_never_asks_to_repeat():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    f = T("मुझे वो वाली चीज़ चाहिए थी।", Language.HI_IN)
    f.result = {"language_probability": 0.2}
    down, _ = await _router_with_terms(state, Translation("", True, "unclear", "gemini", 500), [f, SleepFrame(sleep=0.15)])
    assert speaks(down) == [] and turns(down)[0]["skipped"] is True


def test_join_fragments_cleanly():
    from clinic_api.interpreter.processors import join_fragments
    assert join_fragments("You take them for 5 days and.", "You'll be fine again.") == \
        "You take them for 5 days and you'll be fine again."
    assert join_fragments("मैं आपको कुछ।", "दवाइयाँ दूँगा।") == "मैं आपको कुछ दवाइयाँ दूँगा।"
    assert join_fragments("Take it.", "I'll check.") == "Take it. I'll check."
    assert join_fragments("So I'll just.", "I think rest.") == "So I'll just I think rest."


async def test_turn_227_replay_joins_cleanly_and_translates_once():
    state = TurnState("en-IN", "od-IN")
    state.turns_seen = 1
    down, saved = await _router_run(state, ok("ଆପଣ ଏହାକୁ ପାଞ୍ଚ ଦିନ ଖାଆନ୍ତୁ।"),
                                    [T("You take them for 5 days and."), T("You'll be fine again.")], hold_secs=1)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["You take them for 5 days and you'll be fine again."]


def test_prompt_keeps_unsure_for_unclear_meaning_only():
    from clinic_api.interpreter.translate import system_prompt
    p = system_prompt("en-IN", "hi-IN")
    assert "only if you cannot tell what the speaker meant" in p and "stray punctuation" in p


def test_saved_turns_carry_the_reason(api, engine, manager):
    appt = book(api)["appointment_id"]
    h = login(api, "ananya.rao@testhospital.example")
    sid = api.post(f"/api/appointments/{appt}/sessions", json={}, headers=h).json()["session_id"]
    with Session(engine) as s:
        s.add(Turn(session_id=sid, role="doctor", role_source="alternation", detected_lang="en-IN",
                   source_text="Blue thing the.", unsure=True, reason="words missing"))
        s.commit()
    assert api.post(f"/api/sessions/{sid}/stop", headers=h).json()["turns"][0]["reason"] == "words missing"


async def test_hold_waits_while_the_speaker_continues():
    import time as _t
    from pipecat.frames.frames import VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    down, saved = await _router_run(state, ok("तो मुझे दिख रहा है कि आपके गले में सूजन और लाली है।"), [
        T("So I can see that you have some inflammation in your"), SleepFrame(sleep=0.05),
        VADUserStartedSpeakingFrame(), SleepFrame(sleep=0.25),  # longer than the hold window
        VADUserStoppedSpeakingFrame(), SleepFrame(sleep=0.05), T("Throat and some redness."),
        SleepFrame(sleep=0.1)], hold_secs=0.1, clock=_t.monotonic)
    assert [x[1] for x in saved if isinstance(x, tuple)] == [
        "So I can see that you have some inflammation in your throat and some redness."]


async def test_held_words_flush_after_the_grace_when_no_transcript_comes(monkeypatch):
    import time as _t
    from pipecat.frames.frames import VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    from clinic_api.interpreter import processors
    monkeypatch.setattr(processors, "STT_GRACE_SECS", 0.1)
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    down, saved = await _router_run(state, ok("तो मुझे दिख रहा है कि आपको सूजन है"), [
        T("So I can see that you have some inflammation in your"), SleepFrame(sleep=0.02),
        VADUserStartedSpeakingFrame(), SleepFrame(sleep=0.1), VADUserStoppedSpeakingFrame(),
        SleepFrame(sleep=0.3)], hold_secs=0.05, clock=_t.monotonic)
    assert [x[1] for x in saved if isinstance(x, tuple)] == ["So I can see that you have some inflammation in your"]
    assert speaks(down) == ["तो मुझे दिख रहा है कि आपको सूजन है"]


async def test_clear_english_thank_you_stays_the_doctors():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    state.expected = PATIENT
    down, _ = await _router_run(state, _hinted({"Alright, thank you.": (False, "ठीक है, धन्यवाद।", "patient")}),
                                [T("Alright, thank you.")])
    t = turns(down)[0]
    assert (t["role"], t["relayed"]) == ("doctor", True) and speaks(down) == ["ठीक है, धन्यवाद।"]


def test_prompt_translates_sentences_cut_mid_way():
    from clinic_api.interpreter.translate import system_prompt
    assert "translate the words that are there without completing them" in system_prompt("en-IN", "hi-IN")


async def test_quick_follow_on_stays_with_the_same_speaker():
    """Turns 258-259: "ठीक है डॉक्टर।" then "Thank you." before the translation was played."""
    from pipecat.frames.frames import VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    state.expected = PATIENT
    tr = _hinted({"ठीक है डॉक्टर।": (False, "Okay doctor.", None), "Thank you.": (False, "Thank you.", None)})
    down, _ = await _router_run(state, tr, [
        T("ठीक है डॉक्टर।", Language.HI_IN), SleepFrame(sleep=0.05), VADUserStartedSpeakingFrame(), VADUserStoppedSpeakingFrame(),
        T("Thank you.")], clock=_mono)
    t = turns(down)
    assert [(x["role"], x["relayed"]) for x in t] == [("patient", True), ("patient", False)]
    assert t[1]["role_source"] == "follow_on"
    assert speaks(down) == ["Okay doctor."]  # the doctor understood "Thank you" directly


async def test_after_the_translation_played_the_language_rule_applies():
    from pipecat.frames.frames import BotStartedSpeakingFrame, VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    state.expected = PATIENT
    tr = _hinted({"ठीक है डॉक्टर।": (False, "Okay doctor.", None), "Thank you.": (False, "धन्यवाद।", None)})
    down, _ = await _router_run(state, tr, [
        T("ठीक है डॉक्टर।", Language.HI_IN), SleepFrame(sleep=0.05), BotStartedSpeakingFrame(),
        SleepFrame(sleep=0.02), VADUserStartedSpeakingFrame(),
        VADUserStoppedSpeakingFrame(), T("Thank you.")], clock=_mono)
    assert [x["role"] for x in turns(down)] == ["patient", "doctor"]


async def test_a_long_early_english_sentence_is_still_the_doctor():
    from pipecat.frames.frames import VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    state.expected = PATIENT
    tr = _hinted({"ठीक है डॉक्टर।": (False, "Okay doctor.", None),
                  "Take one tablet after dinner every night.": (False, "रोज़ रात खाने के बाद एक गोली लीजिए।", None)})
    down, _ = await _router_run(state, tr, [
        T("ठीक है डॉक्टर।", Language.HI_IN), SleepFrame(sleep=0.05), VADUserStartedSpeakingFrame(), VADUserStoppedSpeakingFrame(),
        T("Take one tablet after dinner every night.")], clock=_mono)
    assert [x["role"] for x in turns(down)] == ["patient", "doctor"]



_t0 = [0.0]


def _mono():
    """A clock that moves 10 ms per reading, so 'before' and 'after' are distinct."""
    _t0[0] += 0.01
    return _t0[0]



def _removed(down):
    return [f.data["id"] for f in down if isinstance(f, RTVIServerMessageFrame) and f.data.get("type") == "turn_removed"]


async def test_cut_off_finished_after_a_long_pause_is_rejoined():
    import time as _t
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    deleted = []

    def tr(text):
        if text.endswith("need to"):
            return Translation("", True, "cut off", "gemini", 400)
        return ok("जी, मैंने लिख दिया है, आपको इसे पाँच दिन, दिन में दो बार लेना है।")
    down, saved = await _router_run(state, tr, [
        T("Yeah, so I've written it this you just need to"), SleepFrame(sleep=0.25),  # longer than the hold
        T("take it for 5 days, twice a day. I'll explain it later."), SleepFrame(sleep=0.05)],
        hold_secs=0.1, clock=_t.monotonic, delete_turn=deleted.append)
    calls = [x[1] for x in saved if isinstance(x, tuple)]
    assert calls[-1] == "Yeah, so I've written it this you just need to take it for 5 days, twice a day. I'll explain it later."
    first_id = turns(down)[0]["id"]
    assert turns(down)[0]["skipped"] is True and _removed(down) == [first_id] and deleted == [first_id]
    assert len(speaks(down)) == 1


async def test_orphan_is_not_joined_with_the_other_speaker_or_after_long():
    import time as _t
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    cut = Translation("", True, "cut off", "gemini", 400)
    down, saved = await _router_run(state, lambda t: cut if t.endswith("need to") else ok("Okay."), [
        T("Yeah, so I've written it this you just need to"), SleepFrame(sleep=0.25),
        T("ठीक है डॉक्टर।", Language.HI_IN), SleepFrame(sleep=0.05)], hold_secs=0.1, clock=_t.monotonic)
    assert _removed(down) == [] and [x["role"] for x in turns(down)] == ["doctor", "patient"]

    from clinic_api.interpreter import processors
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    old = processors.REJOIN_SECS
    processors.REJOIN_SECS = 0.1
    try:
        down, saved = await _router_run(state, lambda t: cut if t.endswith("need to") else ok("ठीक।"), [
            T("Yeah, so I've written it this you just need to"), SleepFrame(sleep=0.35),
            T("take it for 5 days, twice a day."), SleepFrame(sleep=0.05)], hold_secs=0.1, clock=_t.monotonic)
    finally:
        processors.REJOIN_SECS = old
    assert _removed(down) == []



def test_follow_on_after_the_doctor_is_one_way():
    s = TurnState("en-IN", "hi-IN")
    s.turns_seen = 1
    assert s.decide("जी।", "hi-IN", 0.65, follow_on=DOCTOR).role == PATIENT
    assert s.decide("Thank you.", "en-IN", 1.0, follow_on=PATIENT).role == PATIENT
    d = s.decide("In your tonsils.", "en-IN", 1.0, follow_on=DOCTOR)
    assert (d.role, d.role_source) == (DOCTOR, "follow_on")


async def test_phantom_one_word_is_dropped_but_a_confident_short_answer_is_kept():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    unsure = Translation("", True, "too short", "gemini", 300)
    f = T("जी।", Language.HI_IN)
    f.result = {"language_probability": 0.65}
    down, saved = await _router_run(state, unsure, [f])
    assert turns(down) == [] and speaks(down) == [] and not [x for x in saved if not isinstance(x, tuple)]
    g = T("हाँ।", Language.HI_IN)
    g.result = {"language_probability": 0.95}
    down, _ = await _router_run(state, unsure, [g])
    assert turns(down)[0]["skipped"] is True


async def test_long_cut_off_is_translated_as_far_as_it_goes():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 1
    down, saved = await _router_run(state, ok("और आप ठीक हो जाएंगे…"),
                                    [T("And you'll be fine in."), SleepFrame(sleep=0.2)], hold_secs=0.05)
    assert "And you'll be fine in." in partials
    assert speaks(down) == ["और आप ठीक हो जाएंगे…"]


def test_partial_note_in_the_input():
    from clinic_api.interpreter.translate import PARTIAL_NOTE, build_input
    assert PARTIAL_NOTE in build_input("And you'll be fine in.", "doctor", [], partial=True)
    assert PARTIAL_NOTE not in build_input("And you'll be fine.", "doctor", [])



@pytest.mark.parametrize("text,lang,role", [
    ("Thank you, doctor.", "en-IN", PATIENT), ("Okay doctor, thank you.", "en-IN", PATIENT),
    ("डॉक्टर साहब, धन्यवाद।", "hi-IN", PATIENT), ("Thanks ma'am.", "en-IN", PATIENT),
    ("Thank you.", "en-IN", DOCTOR), ("You're welcome.", "en-IN", DOCTOR),
    ("The doctor will see you.", "en-IN", DOCTOR),
    ("The doctor at the front desk will give you the slip for the test.", "en-IN", DOCTOR),
])
def test_words_addressing_the_doctor_mark_the_patient(text, lang, role):
    s = TurnState("en-IN", "hi-IN")
    s.turns_seen = 3
    s.expected = DOCTOR  # a long pause after the doctor's last words
    assert s.decide(text, lang, 1.0).role == role


def test_first_turn_is_never_the_patient_by_address():
    s = TurnState("en-IN", "hi-IN")
    assert s.decide("Doctor here, what's the problem?", "en-IN").role_source == "first_turn"


async def test_thank_you_doctor_is_the_patient_and_not_relayed():
    state = TurnState("en-IN", "hi-IN")
    state.turns_seen = 3
    down, _ = await _router_run(state, ok("Thank you, doctor."), [T("Thank you, doctor.")])
    t = turns(down)[0]
    assert (t["role"], t["role_source"], t["relayed"]) == ("patient", "addresses_doctor", False)
    assert speaks(down) == []
