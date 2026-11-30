"""Pipecat processors for the interpreter pipeline.

EchoGate   -- drops microphone input while translated audio plays (FR-C6).
TurnRouter -- decides the speaker, translates, speaks the result in the
              listener's language, saves the turn and tells the app (FR-C4..C10).
TurnClock  -- times the first translated audio of each turn.
"""

import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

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

from clinic_api.ai.lang import ENGLISH, HINDI, KANNADA, ODIA, detect_script, normalise_lang
from clinic_api.interpreter.keyterms import echoes_keyterms
from clinic_api.interpreter.translate import ContextTurn, Translation
from clinic_api.interpreter.turns import TurnDecision, TurnState, other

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
    skipped: bool = False
    extra: dict = field(default_factory=dict)


SaveTurn = Callable[[TurnRecord], int]


SENTENCE_END = (".", "?", "!", "।", "॥")
SHORT_WORDS = 2  # an unclear utterance this short is skipped quietly, not answered with "please repeat"
HOLD_SECS = 2.5
CONTEXT_TURNS = 4

# A sentence ending on one of these words was cut off by a pause ("...the course and.").
CONNECTORS = {
    # English
    "and", "or", "but", "so", "because", "for", "to", "with", "of", "the", "a", "an", "your", "my", "this",
    "that", "then", "if", "when", "also",
    # Words a sentence can't end on: a pause cut it ("...it seems like you have.", "I'll just.").
    # "you" is deliberately absent ("Thank you.").
    "i'll", "we'll", "you'll", "i'm", "just", "like", "some", "any", "very", "more", "than", "from", "in",
    "on", "at", "by", "into", "about", "after", "before",
    # Hindi
    "और", "या", "लेकिन", "तो", "कि", "क्योंकि", "के", "की", "का", "में", "से", "को", "भी", "फिर",
    "मैं", "कुछ", "बहुत", "जैसे", "वाला", "वाली",
    # Odia
    "ଆଉ", "କିମ୍ବା", "କିନ୍ତୁ", "ତେବେ", "ଯେ", "ମୁଁ", "କିଛି", "ବହୁତ",
}


# Pure hesitation sounds, after stretched letters are collapsed ("ummmmm" -> "um",
# "aaaaa" -> "a"). Never a turn. Short real answers (yes, ok, हाँ, ना, ହଁ) are not here.
FILLERS = {
    "hm", "m", "mhm", "um", "uhm", "uh", "a", "ah", "er", "erm", "eh", "oh", "huh",
    "हम्म", "हम्", "हम", "हूँ", "हूं", "अं", "अ", "आ", "उम्म", "उम्", "उं", "म्म", "म्",
    "ଅଁ", "ହୁଁ", "ହମ୍", "ଆ",
}
# Helpers that end a short answer ("You can.", "Yes, I have.") but leave a longer sentence hanging.
AUXILIARIES = {"have", "has", "had", "is", "are", "was", "were", "will", "would", "can", "could", "should", "must"}
AUX_MIN_WORDS = 4

# Pure hesitation, never a word or an instruction: removed anywhere in a sentence ("no problem. uh, I'll…").
HESITATIONS = {"uh", "um", "uhm", "er", "erm", "hm", "mhm", "हम्म", "हम्", "उम्म", "उम्"}
CONTEXT_MAX_WORDS = 5
REJOIN_SECS = 10.0  # a skipped cut-off can still be joined with the same speaker's next words this long
STT_GRACE_SECS = 3.0  # after the speaker stops again, how long to wait for that speech's transcript
LOW_RECOGNITION = 0.3
PHANTOM_CONFIDENCE = 0.8  # a 1-2 word unclear turn below this is a sound turned into a word ("aaaa" -> "जी")
PARTIAL_MIN_WORDS = 4  # a cut-off this long that nobody continued is translated as far as it goes  # Sarvam language_probability below this: the recogniser barely heard words  # the translator's "who said it" can relabel only turns this short

# Not stripped from the start or end of a longer sentence: real words there ("A tablet…", "आ गया").
KEEP_AT_EDGE = {"a", "अ", "आ", "ଆ"}
_PUNCT = ".,!?।॥…-\"'—:;"


def _norm_sound(word: str) -> str:
    w = word.strip(_PUNCT).lower()
    w = re.sub(r"(.)\1+", r"\1", w)  # aaaaa -> a, hmmmm -> hm
    return re.sub(r"(..)\1+", r"\1", w)  # उम्म्म्म -> उम्, म्म्म -> म्


def _is_sound(word: str) -> bool:
    w = _norm_sound(word)
    return w in FILLERS or (w + w[-1:]) in FILLERS


def is_filler(text: str) -> bool:
    words = [w for w in text.split() if w.strip(_PUNCT)]
    return bool(words) and all(_is_sound(w) for w in words)


def strip_fillers(text: str) -> str:
    """'Hmm, it seems like you have.' -> 'it seems like you have.'; 'uh,' anywhere."""
    words = text.split()
    kept = []
    for w in words:
        if _norm_sound(w) in HESITATIONS and len(words) > 1:
            end = w.strip(",;:")[-1:]
            if end in SENTENCE_END and kept and not kept[-1].endswith(SENTENCE_END):
                kept[-1] = kept[-1].rstrip(",;:") + end
            continue
        kept.append(w)
    words = kept or words
    while len(words) > 1 and _is_sound(words[0]) and _norm_sound(words[0]) not in KEEP_AT_EDGE:
        words.pop(0)
    # At the end only when set off by a comma ("…take this, hmm."), so "say ah." keeps its "ah".
    while (len(words) > 1 and words[-2].endswith(",") and _is_sound(words[-1])
           and _norm_sound(words[-1]) not in KEEP_AT_EDGE):
        end = words.pop()[-1:]
        if end in SENTENCE_END and words and not words[-1].endswith(SENTENCE_END):
            words[-1] = words[-1].rstrip(",;:") + end
    return " ".join(words)


def join_fragments(held: str, text: str) -> str:
    """'You take them for 5 days and.' + 'You'll be fine again.' ->
    'You take them for 5 days and you'll be fine again.' (no stray full stop inside)."""
    held, text = held.rstrip(), text.strip()
    if not is_unfinished(held):
        return f"{held} {text}"
    held = held.rstrip(".।")
    first = text.split(" ", 1)[0]
    if first[:1].isascii() and first[:1].isupper() and first not in ("I",) and not first.startswith(("I'", "I’")):
        text = text[:1].lower() + text[1:]
    return f"{held} {text}"


def _probability(frame) -> float | None:
    """Sarvam's language_probability from the STT result, when present."""
    result = getattr(frame, "result", None)
    if isinstance(result, list):
        result = result[0] if result else None
    if isinstance(result, dict):
        p = result.get("language_probability")
        return float(p) if isinstance(p, (int, float)) else None
    return None


def word_count(text: str) -> int:
    return len(text.split())


def has_letters(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


def is_unfinished(text: str) -> bool:
    """A pause cut the sentence: no sentence-ending punctuation (Sarvam punctuates
    finished sentences), or it ends on a connector ('...the course and.')."""
    stripped = text.rstrip()
    if not stripped.endswith(SENTENCE_END):
        return True
    if stripped.endswith(("?", "!")):
        return False  # "…help you with?" is a whole question
    words = stripped.rstrip(".?!।॥ ").split()
    if not words:
        return False
    last = words[-1].strip(",;:\"'").lower()
    return last in CONNECTORS or (last in AUXILIARIES and len(words) >= AUX_MIN_WORDS)


class TurnRouter(FrameProcessor):
    """Relays each utterance: who spoke, translate (with recent context), speak it
    to the listener in the speaker's voice, save it, and tell the app.

    Noise without letters is dropped. An unfinished sentence (no sentence end, or
    ending on a connector) is held up to the hold window and joined with the next
    utterance; if nothing follows it is relayed as it is. A short or unfinished
    utterance the translator is unsure about is skipped quietly; longer, finished
    unclear ones get a "please repeat" in the speaker's language (FR-C9)."""

    def __init__(self, state: TurnState, translate, save_turn: SaveTurn, stop_secs: float,
                 clock: Callable[[], float] = now, voices: dict[str, str | None] | None = None,
                 genders: dict[str, str | None] | None = None, hold_secs: float = HOLD_SECS,
                 keyterms: list[str] | None = None, delete_turn: Callable[[int], None] | None = None,
                 **kwargs) -> None:
        super().__init__(**kwargs)
        self._delete_turn = delete_turn
        # A cut-off that was skipped (nothing spoken): text, language, turn id, when.
        self._orphan: tuple[str, str | None, int, float] | None = None
        self._keyterms = keyterms or []
        self.state = state
        self._translate = translate
        self._save = save_turn
        self._stop_secs = stop_secs
        self._clock = clock
        self._voices = voices or {}
        self._genders = genders or {}
        self._hold_secs = hold_secs
        self._vad_stop: float | None = None
        # text, language, vad_stop, held_at, prior unsure translation (None for a cut-off sentence)
        self._held: tuple[str, str | None, float, float, Translation | None] | None = None
        self._flush_task = None
        self._continuing = False  # the speaker started talking again while words were held
        # Follow-ons: (role, speech end) of the previous turn, and when audio / speech last started.
        self._prev_turn: tuple[str, float] | None = None
        self._bot_started_at: float | None = None
        self._speech_started_at: float | None = None
        self._history: list[ContextTurn] = []

    async def _status(self, status: str) -> None:
        await self.push_frame(RTVIServerMessageFrame(data={"type": "status", "status": status}))

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, StartFrame):
            await self.push_frame(frame, direction)
            await self._status(f"listening_{self.state.expected}")
            return
        if isinstance(frame, BotStartedSpeakingFrame):
            self._bot_started_at = self._clock()
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self._speech_started_at = self._clock()
        if isinstance(frame, VADUserStartedSpeakingFrame) and self._held is not None and self._flush_task is not None:
            # More speech while words are held ("…inflammation in your" … "throat and some redness"):
            # wait for its transcript instead of flushing the held part alone.
            self._cancel_flush()
            self._continuing = True
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self._vad_stop = self._clock()
            if self._held is not None and self._continuing and self._flush_task is None:
                self._flush_task = self.create_task(self._flush_later(STT_GRACE_SECS), name="flush_after_grace")
        if isinstance(frame, BotStoppedSpeakingFrame):
            await self.push_frame(frame, direction)
            await self._status(f"listening_{self.state.expected}")
            return
        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.DOWNSTREAM:
            await self._on_transcript(frame)
            return
        await self.push_frame(frame, direction)

    async def _on_transcript(self, frame: TranscriptionFrame) -> None:
        text = (frame.text or "").strip()
        vad_stop = self._vad_stop or self._clock()
        self._vad_stop = None
        if self._keyterms and echoes_keyterms(text, self._keyterms):
            logger.warning(f"dropping a transcript that echoes the STT hint list: {text!r}")
            self._vad_stop = None
            return
        if not has_letters(text) or is_filler(text):
            logger.debug(f"dropping noise or filler: {text!r}")
            return
        text = strip_fillers(text)
        language = frame.language.value if isinstance(frame.language, Language) else frame.language
        text, language = await self._rejoin_orphan(text, language)
        if self._held is not None:
            held_text, held_lang, held_vad, held_at, prior = self._held
            self._cancel_flush()
            self._held = None
            continuing, self._continuing = self._continuing, False
            same_speaker = self._lang_of(held_text, held_lang) == self._lang_of(text, language)
            if same_speaker and (continuing or self._clock() - held_at <= self._hold_secs):
                text = join_fragments(held_text, text)
                language = language or held_lang
            else:
                # Another language means another speaker: the held words go on their own
                # (an unclear held fragment is then skipped quietly, without a new translation).
                await self._relay(held_text, held_lang, held_vad, unfinished=True, prior=prior)
        self._probability = _probability(frame)
        self._turn_follow_on = self._follow_on_role()
        if is_unfinished(text):
            self._held = (text, language, vad_stop, self._clock(), None)
            self._flush_task = self.create_task(self._flush_later(), name="flush_held_fragment")
            logger.debug(f"holding unfinished sentence {text!r}")
            return
        await self._relay(text, language, vad_stop)

    def _who_said_it(self, decision: TurnDecision, result: Translation, text: str) -> tuple[TurnDecision, Translation]:
        """The translator's view of who spoke, for short turns only, never over the first
        turn, a name or a quick follow-on.
        - Unclear turn: just relabelled (and skipped later).
        - Clear words in the patient's script that the translator says are the doctor's
          ("से आ" for "Say aa", "लेट्स सी"): the doctor's English written in Devanagari.
          It becomes a doctor turn: shown as the translator's English (heard: से आ) and
          spoken to the patient in their language.
        Clear English is never moved to the patient: a polite "thank you" is no real clue."""
        hint = result.speaker
        if (hint not in ("doctor", "patient") or hint == decision.role
                or decision.role_source in ("first_turn", "name", "follow_on") or word_count(text) > CONTEXT_MAX_WORDS):
            return decision, result
        if result.unsure:
            logger.info(f"relabelling unclear {text!r} {decision.role}->{hint} from the conversation")
            return replace(decision, role=hint, role_source="context"), result
        words_lang = self._lang_of(text, decision.detected_lang)
        if hint == "doctor" and words_lang == self.state.patient_lang and self.state.doctor_lang != self.state.patient_lang:
            english = result.text  # translated into the doctor's language: what the doctor said
            spoken = result.corrected_source or text  # already in the patient's language
            logger.info(f"doctor's words written in the patient's script: {text!r} -> {english!r}")
            doctor = replace(decision, role="doctor", role_source="context", speaker_lang=self.state.doctor_lang,
                             listener_lang=self.state.patient_lang)
            return doctor, replace(result, text=spoken, corrected_source=english)
        return decision, result

    async def _rejoin_orphan(self, text: str, language: str | None) -> tuple[str, str | None]:
        """'Yeah, so I've written it this you just need to' (skipped after a long pause) +
        'take it for 5 days…' -> one sentence; the skipped turn is removed."""
        orphan, self._orphan = self._orphan, None
        if orphan is None or self._held is not None:
            return text, language
        o_text, o_lang, o_id, o_at = orphan
        if self._clock() - o_at > REJOIN_SECS or self._lang_of(o_text, o_lang) != self._lang_of(text, language):
            return text, language
        logger.info(f"rejoining skipped cut-off {o_text!r} with {text!r}")
        if self._delete_turn is not None:
            self._delete_turn(o_id)
        await self.push_frame(RTVIServerMessageFrame(data={"type": "turn_removed", "id": o_id}))
        return join_fragments(o_text, text), language or o_lang

    def _follow_on_role(self) -> str | None:
        """The previous speaker, if this speech started after their turn ended but before
        any translation audio was played (the listener hadn't heard anything to answer)."""
        if self._prev_turn is None or self._speech_started_at is None:
            return None
        role, prev_end = self._prev_turn
        if self._speech_started_at < prev_end:
            return None
        bot = self._bot_started_at
        if bot is not None and prev_end <= bot <= self._speech_started_at:
            return None
        return role

    @staticmethod
    def _lang_of(text: str, language: str | None) -> str | None:
        return normalise_lang(language) or detect_script(text)

    def _cancel_flush(self) -> None:
        if self._flush_task is not None and not self._flush_task.done():
            self._flush_task.cancel()
        self._flush_task = None

    async def _flush_later(self, delay: float | None = None) -> None:
        await asyncio.sleep(self._hold_secs if delay is None else delay)
        held, self._held = self._held, None
        self._flush_task = None
        self._continuing = False
        if held is not None:
            text, language, vad_stop, _, prior = held
            if prior is None and word_count(text) <= SHORT_WORDS:
                # A lone cut-off ("That.", "And"): never guessed at, not translated.
                prior = Translation("", True, "cut off", "none", 0)
            # An unclear turn nobody continued: now ask to repeat (prior result, no new translation).
            # A long cut-off nobody continued: translate what is there ("…you'll be fine in…").
            await self._relay(text, language, vad_stop, unfinished=prior is None or prior.source == "none",
                              prior=prior, may_wait=False,
                              partial=prior is None and word_count(text) >= PARTIAL_MIN_WORDS)

    async def _relay(self, text: str, language: str | None, vad_stop: float, unfinished: bool = False,
                     prior: Translation | None = None, may_wait: bool = True, partial: bool = False) -> None:
        stt_ms = int((self._clock() - vad_stop) * 1000)
        decision = self.state.decide(text, language, getattr(self, "_probability", None),
                                     getattr(self, "_turn_follow_on", None))
        if prior is not None:
            result = prior
        else:
            await self._status("translating")
            extra = {"partial": True} if partial else {}
            result = await self._translate(
                text, decision.speaker_lang, decision.listener_lang, decision.role, list(self._history),
                self._genders.get(decision.role), **extra,
            )
        decision, result = self._who_said_it(decision, result, text)
        # The patient said it in the doctor's language ("Thank you"): the doctor understood it.
        understood = (not result.unsure and decision.role == "patient" and self.state.doctor_lang != self.state.patient_lang
                      and self._lang_of(text, decision.detected_lang) == self.state.doctor_lang)
        low = decision.language_probability is not None and decision.language_probability < LOW_RECOGNITION
        skipped = result.unsure and (unfinished or word_count(text) <= SHORT_WORDS or decision.role_source == "context"
                                     or low)
        if result.unsure and not skipped and may_wait:
            # The speaker may only have paused: wait for more before interrupting with "please repeat".
            self.state.turns_seen -= 1  # decided again when relayed
            self._held = (text, language, vad_stop, self._clock(), result)
            self._flush_task = self.create_task(self._flush_later(), name="flush_unclear_turn")
            logger.debug(f"unclear, waiting for more: {text!r}")
            await self._status(f"listening_{decision.role}")
            return
        p = decision.language_probability
        if (skipped and not unfinished and word_count(text) <= SHORT_WORDS and p is not None
                and p < PHANTOM_CONFIDENCE):
            # "aaaa" recognised as "जी।": a sound, not a word. Not saved or shown.
            logger.info(f"dropping a likely phantom word {text!r} (confidence {p:.2f})")
            await self._status(f"listening_{self.state.expected}")
            return
        if skipped:
            result.reason = result.reason or "too short to translate"
        else:
            self.state.complete(decision, result.unsure)

        self._prev_turn = (decision.role, vad_stop)
        speaker_voice = self._voices.get(decision.role)
        turn_id = self._save(TurnRecord(decision, text, result, stt_ms, skipped=skipped))
        # A skipped cut-off may still be finished after a long pause; anything else ends that chance.
        self._orphan = (text, language, turn_id, self._clock()) if skipped and unfinished else None
        await self.push_frame(RTVIServerMessageFrame(data={
            "type": "turn",
            "id": turn_id,
            "role": decision.role,
            "role_source": decision.role_source,
            "detected_lang": decision.detected_lang,
            "source_lang": decision.speaker_lang,
            "lang_guessed": decision.language_guessed,
            "lang_probability": decision.language_probability,
            "target_lang": decision.listener_lang,
            "source_text": text,
            "corrected_text": result.corrected_source,
            "translated_text": result.text if not result.unsure else None,
            "unsure": result.unsure,
            "skipped": skipped,
            "reason": result.reason,
            "voice": None if skipped or understood else speaker_voice,
            "relayed": not (skipped or understood),
            "stt_ms": stt_ms,
            "translate_ms": result.latency_ms,
        }))
        if skipped or understood:
            if understood:
                # The listener understood these words directly (the doctor spoke Hindi to a Hindi patient).
                self._history = (self._history + [ContextTurn(decision.role, text)])[-CONTEXT_TURNS:]
            logger.info(f"turn {turn_id}: not relayed ({'understood' if understood else 'short and unclear'}): {text!r}")
            await self._status(f"listening_{self.state.expected}")
            return
        if not result.unsure:
            heard = result.corrected_source or text
            self._history = (self._history + [ContextTurn(decision.role, heard)])[-CONTEXT_TURNS:]

        # Unsure: ask the same speaker to repeat, in their own language. Otherwise relay.
        # Either way the words are spoken in the speaker's voice.
        if result.unsure:
            spoken, to_lang, listener = self.state.repeat_line(decision), self.state.spoken_lang(decision), decision.role
        else:
            spoken, to_lang, listener = result.text, decision.listener_lang, decision.listener
        voice = speaker_voice
        logger.info(f"turn {turn_id}: {decision.role}->{listener} voice={voice} unsure={result.unsure} "
                    f"stt={stt_ms}ms translate={result.latency_ms}ms")
        tts = SarvamTTSService.Settings(language=PIPECAT_LANGUAGE[to_lang])
        if voice:
            tts.voice = voice
        await self.push_frame(TTSUpdateSettingsFrame(delta=tts))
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
