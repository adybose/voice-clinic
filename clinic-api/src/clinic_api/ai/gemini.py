"""Gemini JSON calls over REST with retry and model fallback.

Order: primary model, retried once after ~300 ms on 503/429/5xx/timeout, then
the fallback model (same retry). Live calls use the GEMINI_LIVE_* models, the
live thinking level and a 4 s timeout. If every attempt fails, raises
GeminiUnavailable; live translation callers then fall back to Sarvam translate.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx

from clinic_api.config import Settings, get_settings

log = logging.getLogger(__name__)

LIVE_TIMEOUT_S = 4.0
DEFAULT_TIMEOUT_S = 30.0
RETRY_DELAY_S = 0.3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GeminiUnavailable(Exception):
    """Every model and retry failed."""


@dataclass
class GeminiResult:
    data: Any
    model: str
    latency_ms: int
    attempts: int


class _Retryable(Exception):
    pass


class GeminiClient:
    def __init__(
        self,
        settings: Settings | None = None,
        http: httpx.AsyncClient | None = None,
        retry_delay_s: float = RETRY_DELAY_S,
    ) -> None:
        self.settings = settings or get_settings()
        self._http = http
        self.retry_delay_s = retry_delay_s

    async def warm(self, live: bool = True) -> None:
        """Open (and keep) the HTTPS connection before the first real call. Costs no tokens."""
        models = self._models(live)
        if not models or self._http is None:
            return
        try:
            await self._http.get(
                f"{self.settings.gemini_api_base}/models/{models[0]}",
                headers={"x-goog-api-key": self.settings.gemini_api_key},
                timeout=5.0,
            )
        except httpx.HTTPError as e:
            log.info("gemini warm-up failed (the first turn will connect instead): %s", e)

    def _models(self, live: bool) -> list[str]:
        s = self.settings
        pair = [s.gemini_live_model, s.gemini_live_fallback_model] if live else [s.gemini_model, s.gemini_fallback_model]
        return [m for m in dict.fromkeys(pair) if m]

    def _body(self, prompt: str, system: str | None, schema: dict | None, live: bool) -> dict:
        gen: dict[str, Any] = {"responseMimeType": "application/json"}
        if schema:
            gen["responseJsonSchema"] = schema
        if live and self.settings.gemini_live_thinking_level:
            gen["thinkingConfig"] = {"thinkingLevel": self.settings.gemini_live_thinking_level}
        body: dict[str, Any] = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": gen}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    async def _call(self, http: httpx.AsyncClient, model: str, body: dict, timeout: float) -> Any:
        url = f"{self.settings.gemini_api_base}/models/{model}:generateContent"
        try:
            r = await http.post(
                url, json=body, timeout=timeout, headers={"x-goog-api-key": self.settings.gemini_api_key}
            )
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise _Retryable(f"{type(e).__name__}") from e
        if r.status_code in RETRYABLE_STATUS:
            raise _Retryable(f"HTTP {r.status_code}")
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        return parse_json_response(r.json())

    async def generate_json(
        self,
        prompt: str,
        *,
        system: str | None = None,
        schema: dict | None = None,
        live: bool = False,
        timeout_s: float | None = None,
    ) -> GeminiResult:
        models = self._models(live)
        if not models:
            raise GeminiUnavailable("no Gemini model configured")
        body = self._body(prompt, system, schema, live)
        timeout = timeout_s or (LIVE_TIMEOUT_S if live else DEFAULT_TIMEOUT_S)
        t0 = time.monotonic()
        attempts = 0
        errors: list[str] = []
        http = self._http or httpx.AsyncClient()
        try:
            for model in models:
                for retry in range(2):
                    attempts += 1
                    try:
                        data = await self._call(http, model, body, timeout)
                        return GeminiResult(data, model, int((time.monotonic() - t0) * 1000), attempts)
                    except _Retryable as e:
                        errors.append(f"{model}: {e}")
                        log.warning("gemini %s retryable failure: %s", model, e)
                        if retry == 0:
                            await asyncio.sleep(self.retry_delay_s)
                    except (RuntimeError, ValueError) as e:
                        errors.append(f"{model}: {e}")
                        log.warning("gemini %s failed: %s", model, e)
                        break  # not worth retrying the same model
        finally:
            if self._http is None:
                await http.aclose()
        raise GeminiUnavailable("; ".join(errors))


def parse_json_response(payload: dict) -> Any:
    """Join the non-thought text parts of the first candidate and parse them as JSON."""
    try:
        parts = payload["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as e:
        raise ValueError(f"no candidate in response: {str(payload)[:200]}") from e
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON from model: {text[:200]}") from e
