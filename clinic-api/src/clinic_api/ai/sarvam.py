"""Sarvam REST calls: translate, text-to-speech to a file, speech-to-text for files.
The live interpreter uses Pipecat's Sarvam services instead (see M5)."""

import base64
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from clinic_api.config import Settings, get_settings

TRANSLATE_MAX_CHARS = 1000
TIMEOUT_S = 30.0


class SarvamError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Sarvam HTTP {status}: {message}")
        self.status = status


@dataclass
class SttResult:
    transcript: str
    language_code: str | None
    language_probability: float | None


def _clean(payload: dict) -> dict:
    """Drop blank optional fields so Sarvam applies its own defaults."""
    return {k: v for k, v in payload.items() if v not in (None, "")}


class SarvamClient:
    def __init__(self, settings: Settings | None = None, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings or get_settings()
        self._http = http
        self.last_latency_ms: int | None = None

    async def _post(self, path: str, **kwargs) -> dict:
        url = f"{self.settings.sarvam_api_base}/{path}"
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        http = self._http or httpx.AsyncClient()
        t0 = time.monotonic()
        try:
            r = await http.post(url, headers=headers, timeout=kwargs.pop("timeout", TIMEOUT_S), **kwargs)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise SarvamError(0, type(e).__name__) from e
        finally:
            if self._http is None:
                await http.aclose()
        self.last_latency_ms = int((time.monotonic() - t0) * 1000)
        if r.status_code != 200:
            raise SarvamError(r.status_code, r.text[:200])
        return r.json()

    async def translate(self, text: str, source: str, target: str, *, mode: str = "formal", timeout: float = TIMEOUT_S) -> str:
        if len(text) > TRANSLATE_MAX_CHARS:
            raise ValueError(f"Sarvam translate takes at most {TRANSLATE_MAX_CHARS} characters")
        payload = _clean(
            {
                "input": text,
                "source_language_code": source,
                "target_language_code": target,
                "mode": mode,
                "model": self.settings.sarvam_translate_model,
            }
        )
        data = await self._post("translate", json=payload, timeout=timeout)
        return data["translated_text"]

    async def transliterate(self, text: str, source: str, target: str = "en-IN") -> str:
        """Same words in another script, e.g. 'आदित्य' -> 'aditya'."""
        data = await self._post(
            "transliterate", json={"input": text, "source_language_code": source, "target_language_code": target}
        )
        return data["transliterated_text"]

    async def tts(self, text: str, language: str, *, codec: str = "wav", speaker: str | None = None) -> bytes:
        payload = _clean(
            {
                "text": text,
                "target_language_code": language,
                "speaker": speaker or self.settings.sarvam_tts_speaker,
                "model": self.settings.sarvam_tts_model,
                "output_audio_codec": codec,
            }
        )
        data = await self._post("text-to-speech", json=payload)
        audios = data.get("audios") or []
        if not audios:
            raise SarvamError(200, "no audio in response")
        return b"".join(base64.b64decode(a) for a in audios)

    async def tts_to_file(self, text: str, language: str, path: Path, *, speaker: str | None = None) -> Path:
        """Synthesize `text` and write it to `path`; the codec follows the suffix (.wav or .mp3)."""
        codec = path.suffix.lstrip(".").lower() or "wav"
        if codec not in {"wav", "mp3"}:
            raise ValueError("audio path must end in .wav or .mp3")
        audio = await self.tts(text, language, codec=codec, speaker=speaker)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(audio)
        return path

    async def stt_file(self, path: Path, *, language: str = "unknown") -> SttResult:
        """Transcribe an audio file. language='unknown' lets Sarvam detect it."""
        form = _clean({"model": self.settings.sarvam_stt_model, "language_code": language})
        with path.open("rb") as f:
            data = await self._post("speech-to-text", data=form, files={"file": (path.name, f.read())})
        return SttResult(data.get("transcript", ""), data.get("language_code"), data.get("language_probability"))
