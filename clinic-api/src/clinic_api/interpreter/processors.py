"""Pipecat processors for the interpreter pipeline.

EchoGate   -- drops microphone input while translated audio plays (FR-C6).
TurnRouter -- decides the speaker, translates, speaks the result in the
              listener's language, saves the turn and tells the app (FR-C4..C10).
TurnClock  -- times the first translated audio of each turn.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    DataFrame,
    Frame,
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    StartFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language

from clinic_api.ai.lang import ENGLISH, HINDI, KANNADA, ODIA
from clinic_api.interpreter.translate import Translation
from clinic_api.interpreter.turns import TurnDecision, TurnState

PIPECAT_LANGUAGE = {HINDI: Language.HI_IN, ODIA: Language.OR_IN, KANNADA: Language.KN_IN, ENGLISH: Language.EN_IN}


def now() -> float:
    return time.monotonic()


class EchoGate(FrameProcessor):
    """Ignore the microphone while the device is speaking, plus a short tail
    so the end of the translation is not picked up as a new turn."""

    DROPPED = (InputAudioRawFrame, InterimTranscriptionFrame, TranscriptionFrame,
               VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame)

    def __init__(self, tail_secs: float = 0.3, clock: Callable[[], float] = now, **kwargs) -> None:
        super().__init__(**kwargs)
        self._tail = tail_secs
        self._clock = clock
        self._speaking = False
        self._open_at = 0.0

    @property
    def muted(self) -> bool:
        return self._speaking or self._clock() < self._open_at

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStartedSpeakingFrame):
            self._speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._speaking = False
            self._open_at = self._clock() + self._tail
        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, self.DROPPED) and self.muted:
            return
        await self.push_frame(frame, direction)


@dataclass
class TurnSpokenFrame(DataFrame):
    """Marks where a turn's translated speech starts, for the TurnClock."""

    turn_id: int = 0
    listener: str = ""
    speech_end: float = 0.0
    spoken_at: float = 0.0


@dataclass
class TurnRecord:
    """What the router hands to storage; the id comes back from `save_turn`."""

    decision: TurnDecision
    source_text: str
    translation: Translation
    stt_ms: int | None
    extra: dict = field(default_factory=dict)


SaveTurn = Callable[[TurnRecord], int]


class TurnRouter(FrameProcessor):
    def __init__(self, state: TurnState, translate, save_turn: SaveTurn, stop_secs: float,
                 clock: Callable[[], float] = now, **kwargs) -> None:
        super().__init__(**kwargs)
        self.state = state
        self._translate = translate
        self._save = save_turn
        self._stop_secs = stop_secs
        self._clock = clock
        self._vad_stop: float | None = None

    async def _status(self, status: str) -> None:
        await self.push_frame(RTVIServerMessageFrame(data={"type": "status", "status": status}))

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, StartFrame):
            await self.push_frame(frame, direction)
            await self._status(f"listening_{self.state.expected}")
            return
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self._vad_stop = self._clock()
        if isinstance(frame, BotStoppedSpeakingFrame):
            await self.push_frame(frame, direction)
            await self._status(f"listening_{self.state.expected}")
            return
        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.DOWNSTREAM:
            await self._handle(frame)
            return
        await self.push_frame(frame, direction)

    async def _handle(self, frame: TranscriptionFrame) -> None:
        text = (frame.text or "").strip()
        if not text:
            return
        vad_stop = self._vad_stop or self._clock()
        self._vad_stop = None
        stt_ms = int((self._clock() - vad_stop) * 1000)
        language = frame.language.value if isinstance(frame.language, Language) else frame.language
        decision = self.state.decide(text, language)
        await self._status("translating")
        result: Translation = await self._translate(text, decision.speaker_lang, decision.listener_lang)
        self.state.complete(decision, result.unsure)

        turn_id = self._save(TurnRecord(decision, text, result, stt_ms))
        await self.push_frame(RTVIServerMessageFrame(data={
            "type": "turn",
            "id": turn_id,
            "role": decision.role,
            "role_source": decision.role_source,
            "detected_lang": decision.detected_lang,
            "source_lang": decision.speaker_lang,
            "target_lang": decision.listener_lang,
            "source_text": text,
            "translated_text": result.text if not result.unsure else None,
            "unsure": result.unsure,
            "reason": result.reason,
            "stt_ms": stt_ms,
            "translate_ms": result.latency_ms,
        }))

        # Unsure: ask the same speaker to repeat, in their own language. Otherwise relay.
        if result.unsure:
            spoken, to_lang, listener = self.state.repeat_line(decision), decision.speaker_lang, decision.role
        else:
            spoken, to_lang, listener = result.text, decision.listener_lang, decision.listener
        logger.info(f"turn {turn_id}: {decision.role}->{listener} unsure={result.unsure} "
                    f"stt={stt_ms}ms translate={result.latency_ms}ms")
        await self.push_frame(TTSUpdateSettingsFrame(delta=SarvamTTSService.Settings(language=PIPECAT_LANGUAGE[to_lang])))
        await self.push_frame(TurnSpokenFrame(turn_id=turn_id, listener=listener,
                                              speech_end=vad_stop - self._stop_secs, spoken_at=self._clock()))
        await self.push_frame(TTSSpeakFrame(spoken, append_to_context=False))


SaveTiming = Callable[[int, int, int], None]


class TurnClock(FrameProcessor):
    """First translated audio of a turn: store tts_first_audio_ms and total_ms
    (from the estimated end of speech, so it includes the end-of-turn silence)."""

    def __init__(self, save_timing: SaveTiming, clock: Callable[[], float] = now, **kwargs) -> None:
        super().__init__(**kwargs)
        self._save = save_timing
        self._clock = clock
        self._pending: TurnSpokenFrame | None = None

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TurnSpokenFrame):
            self._pending = frame
            return  # internal marker, not for the transport
        if isinstance(frame, TTSAudioRawFrame) and self._pending is not None:
            p, self._pending = self._pending, None
            t = self._clock()
            tts_ms, total_ms = int((t - p.spoken_at) * 1000), int((t - p.speech_end) * 1000)
            self._save(p.turn_id, tts_ms, total_ms)
            await self.push_frame(RTVIServerMessageFrame(data={
                "type": "turn_timing", "id": p.turn_id, "tts_first_audio_ms": tts_ms, "total_ms": total_ms,
            }))
            await self.push_frame(RTVIServerMessageFrame(data={
                "type": "status", "status": f"speaking_to_{p.listener}",
            }))
        await self.push_frame(frame, direction)


__all__ = ["EchoGate", "TurnClock", "TurnRecord", "TurnRouter", "TurnSpokenFrame", "PIPECAT_LANGUAGE"]
