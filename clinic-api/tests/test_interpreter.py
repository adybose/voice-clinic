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
from pipecat.tests.utils import run_test
from pipecat.transcriptions.language import Language
from sqlmodel import Session, select

from clinic_api.interpreter.manager import SessionManager
from clinic_api.interpreter.processors import EchoGate, TurnClock, TurnRouter, TurnSpokenFrame
from clinic_api.interpreter.translate import Translation, system_prompt, translate_turn
from clinic_api.interpreter.turns import DOCTOR, PATIENT, TurnState
from clinic_api.models import Appointment, InterpreterSession

from .fakes import FakeGemini, FakeSarvam

# --- turn rules ----------------------------------------------------------------


def test_doctor_speaks_first_then_alternation():
    s = TurnState("en-IN", "hi-IN")
    d = s.decide("hmm", None)  # no language signal: the doctor opens
    assert (d.role, d.role_source, d.listener_lang) == (DOCTOR, "alternation", "hi-IN")
    s.complete(d, unsure=False)
    d = s.decide("...", None)
    assert d.role == PATIENT and d.listener_lang == "en-IN"


def test_language_overrides_the_expected_speaker():
    s = TurnState("en-IN", "hi-IN")
    d = s.decide("पेट में दर्द है", None)  # patient speaks before the doctor
    assert (d.role, d.role_source) == (PATIENT, "language_check")
    s.complete(d, unsure=False)  # now the doctor is expected
    s.complete(s.decide("What is the problem?", "en-IN"), unsure=False)  # doctor; patient expected
    d = s.decide("And since when?", "en-IN")  # doctor speaks twice in a row
    assert (d.role, d.role_source) == (DOCTOR, "language_check")


def test_stt_language_code_beats_script_and_odia_code_is_mapped():
    s = TurnState("en-IN", "od-IN")
    assert s.decide("ok", "or-IN").role == PATIENT
    assert s.decide("ମୋ ପେଟ ବିନ୍ଧୁଛି", None).role == PATIENT


def test_unknown_language_falls_back_to_alternation():
    s = TurnState("kn-IN", "od-IN")
    d = s.decide("पेट दर्द", "hi-IN")  # Hindi: neither party's language
    assert (d.role, d.role_source) == (DOCTOR, "alternation")


def test_unsure_keeps_the_same_speaker_and_repeats_in_their_language():
    s = TurnState("en-IN", "hi-IN")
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


async def _router_run(state, translation: Translation, frames):
    saved = []

    async def translate(text, src, dst):
        saved.append(("translate", text, src, dst))
        return translation

    def save(record):
        saved.append(record)
        return 42

    t = [10.0]
    router = TurnRouter(state, translate, save, stop_secs=0.8, clock=lambda: t[0])
    down, _ = await run_test(router, frames_to_send=frames)
    return down, saved


async def test_router_relays_a_doctor_turn_in_hindi():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(
        state,
        Translation("आपको क्या परेशानी है?", False, "", "gemini", 900),
        [VADUserStoppedSpeakingFrame(), TranscriptionFrame("What is the problem?", "u", "now", Language.EN_IN)],
    )
    assert saved[0] == ("translate", "What is the problem?", "en-IN", "hi-IN")
    record = saved[1]
    assert record.decision.role == DOCTOR and record.source_text == "What is the problem?"
    kinds = [type(f) for f in down]
    assert TTSUpdateSettingsFrame in kinds and TTSSpeakFrame in kinds and TurnSpokenFrame in kinds
    settings = next(f for f in down if isinstance(f, TTSUpdateSettingsFrame))
    assert settings.delta.language == Language.HI_IN
    assert next(f for f in down if isinstance(f, TTSSpeakFrame)).text == "आपको क्या परेशानी है?"
    msgs = [f.data for f in down if isinstance(f, RTVIServerMessageFrame)]
    turn = next(m for m in msgs if m["type"] == "turn")
    assert turn["id"] == 42 and turn["role"] == "doctor" and turn["translated_text"] == "आपको क्या परेशानी है?"
    assert {"type": "status", "status": "translating"} in msgs
    assert state.expected == PATIENT


async def test_router_asks_the_same_speaker_to_repeat_when_unsure():
    state = TurnState("en-IN", "hi-IN")
    down, saved = await _router_run(
        state,
        Translation("", True, "unclear", "gemini", 700),
        [TranscriptionFrame("पेट", "u", "now", Language.HI_IN)],
    )
    speak = next(f for f in down if isinstance(f, TTSSpeakFrame))
    assert speak.text == "माफ़ कीजिए, कृपया फिर से बोलिए।"
    assert next(f for f in down if isinstance(f, TTSUpdateSettingsFrame)).delta.language == Language.HI_IN
    turn = next(f.data for f in down if isinstance(f, RTVIServerMessageFrame) and f.data["type"] == "turn")
    assert turn["unsure"] is True and turn["translated_text"] is None and turn["role"] == "patient"
    assert state.expected == PATIENT  # same speaker again


async def test_router_never_speaks_anything_but_translation_or_repeat():
    state = TurnState("en-IN", "hi-IN")
    down, _ = await _router_run(state, Translation("नमस्ते", False, "", "gemini", 500),
                                [TranscriptionFrame("Hello", "u", "now", Language.EN_IN),
                                 TranscriptionFrame("   ", "u", "now", Language.EN_IN)])
    assert [f.text for f in down if isinstance(f, TTSSpeakFrame)] == ["नमस्ते"]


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
