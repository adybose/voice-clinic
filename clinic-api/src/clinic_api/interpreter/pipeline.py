"""Builds one interpreter pipeline per session:

transport.input -> EchoGate -> VAD (Silero) -> Sarvam STT (auto language)
  -> TurnRouter (role, translate, speak) -> Sarvam TTS -> TurnClock -> transport.output
"""

from dataclasses import dataclass

import httpx
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.audio.vad_processor import VADProcessor
from pipecat.services.sarvam.stt import SarvamHttpSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import Settings
from clinic_api.interpreter import store
from clinic_api.interpreter.keyterms import keyterms_for
from clinic_api.interpreter.processors import PIPECAT_LANGUAGE, EchoGate, TurnClock, TurnRouter
from clinic_api.interpreter.translate import translate_turn
from clinic_api.interpreter.turns import TurnState


@dataclass(frozen=True)
class SessionInfo:
    session_id: int
    appointment_id: int
    kind: str
    doctor_lang: str
    patient_lang: str
    doctor_gender: str | None = None
    patient_gender: str | None = None
    prescription_lines: tuple[str, ...] = ()  # kind=prescription: what the doctor wrote, for consistent terms
    patient_names: tuple[str, ...] = ()  # name as booked and in English, to spot the doctor addressing them


def voices(info: SessionInfo, settings: Settings) -> dict[str, str | None]:
    """The voice that speaks each person's words: female or male, by that person's gender.
    Unknown gender: female for the patient, male for the doctor (only matters if unset)."""
    by_gender = {"female": settings.interpreter_voice_female or None, "male": settings.interpreter_voice_male or None}
    return {
        "doctor": by_gender[info.doctor_gender if info.doctor_gender in by_gender else "male"],
        "patient": by_gender[info.patient_gender if info.patient_gender in by_gender else "female"],
    }


def build_task(connection: SmallWebRTCConnection, info: SessionInfo, settings: Settings) -> PipelineTask:
    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    stop_secs = settings.interpreter_vad_stop_secs
    vad = VADProcessor(vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=stop_secs)))
    stt_settings = SarvamHttpSTTService.Settings(model=settings.interpreter_stt_model) if settings.interpreter_stt_model else None
    terms = keyterms_for(info.doctor_lang, info.patient_lang)
    stt = SarvamHttpSTTService(api_key=settings.sarvam_api_key, settings=stt_settings,
                                keyterms=terms)
    tts = SarvamTTSService(
        api_key=settings.sarvam_api_key,
        voice_id=settings.sarvam_tts_speaker or None,
        settings=SarvamTTSService.Settings(language=PIPECAT_LANGUAGE[info.patient_lang]),
    )
    # One keep-alive HTTP client per session: no new TLS handshake on every turn.
    http = httpx.AsyncClient(timeout=None, limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120))
    gemini, sarvam = GeminiClient(settings, http=http), SarvamClient(settings, http=http)

    background = None
    if info.kind == "prescription" and info.prescription_lines:
        background = "The doctor is explaining this written prescription:\n" + "\n".join(info.prescription_lines)

    async def translate(text: str, src: str, dst: str, role: str, context, gender: str | None, partial: bool = False):
        return await translate_turn(text, src, dst, gemini, sarvam, role=role, context=context,
                                    speaker_gender=gender, background=background, partial=partial)

    router = TurnRouter(
        TurnState(info.doctor_lang, info.patient_lang, info.patient_names),
        translate,
        save_turn=lambda record: store.save_turn(info.session_id, record),
        stop_secs=stop_secs,
        voices=voices(info, settings),
        genders={"doctor": info.doctor_gender, "patient": info.patient_gender},
        hold_secs=settings.interpreter_hold_secs,
        keyterms=terms,
        delete_turn=store.delete_turn,
    )
    clock = TurnClock(save_timing=store.save_timing)
    pipeline = Pipeline([transport.input(), EchoGate(), vad, stt, router, tts, clock, transport.output()])
    task = PipelineTask(
        pipeline,
        params=PipelineParams(enable_metrics=True),
        idle_timeout_secs=30 * 60,
        name=f"interpreter-{info.session_id}",
    )

    @task.event_handler("on_pipeline_started")
    async def _warm(_task, _frame):
        await gemini.warm(live=True)

    @task.event_handler("on_pipeline_finished")
    async def _close(_task, _frame):
        await http.aclose()

    @transport.event_handler("on_client_disconnected")
    async def _on_disconnected(_transport, _client):
        await task.cancel()

    return task
