import json

import httpx
import pytest

from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable, parse_json_response


def ok(payload, thought=False):
    parts = [{"text": "thinking...", "thought": True}] if thought else []
    parts.append({"text": json.dumps(payload)})
    return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})


def make(settings, responder):
    calls = []

    def handler(request: httpx.Request):
        calls.append(request)
        return responder(request, len(calls))

    s = settings.model_copy(
        update=dict(
            gemini_model="main-model", gemini_fallback_model="backup-model",
            gemini_live_model="live-model", gemini_live_fallback_model="live-backup",
            gemini_live_thinking_level="minimal",
        )
    )
    client = GeminiClient(s, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)), retry_delay_s=0)
    return client, calls


def model_of(request):
    return request.url.path.split("/models/")[1].split(":")[0]


async def test_success_parses_json_and_skips_thoughts(settings):
    client, calls = make(settings, lambda r, n: ok({"translation": "नमस्ते", "unsure": False}, thought=True))
    res = await client.generate_json("hi", system="sys")
    assert res.data == {"translation": "नमस्ते", "unsure": False}
    assert res.model == "main-model" and res.attempts == 1
    body = json.loads(calls[0].content)
    assert calls[0].headers["x-goog-api-key"] == "test-gemini"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["systemInstruction"]["parts"][0]["text"] == "sys"
    assert "thinkingConfig" not in body["generationConfig"]


async def test_live_uses_live_models_and_thinking_level(settings):
    schema = {"type": "object", "properties": {"translation": {"type": "string"}}}
    client, calls = make(settings, lambda r, n: ok({"translation": "x"}))
    res = await client.generate_json("hi", live=True, schema=schema)
    assert res.model == "live-model"
    body = json.loads(calls[0].content)
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    assert body["generationConfig"]["responseJsonSchema"] == schema


async def test_503_then_retry_succeeds(settings):
    client, calls = make(settings, lambda r, n: httpx.Response(503) if n == 1 else ok({"a": 1}))
    res = await client.generate_json("hi")
    assert res.data == {"a": 1}
    assert [model_of(c) for c in calls] == ["main-model", "main-model"]


async def test_429_twice_falls_back_to_second_model(settings):
    client, calls = make(settings, lambda r, n: httpx.Response(429) if n <= 2 else ok({"a": 2}))
    res = await client.generate_json("hi")
    assert res.model == "backup-model" and res.attempts == 3
    assert [model_of(c) for c in calls] == ["main-model", "main-model", "backup-model"]


async def test_timeout_is_retried(settings):
    def responder(request, n):
        if n == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return ok({"a": 3})

    client, _ = make(settings, responder)
    assert (await client.generate_json("hi", live=True)).data == {"a": 3}


async def test_non_retryable_error_skips_to_fallback(settings):
    client, calls = make(settings, lambda r, n: httpx.Response(404) if model_of(r) == "main-model" else ok({"a": 4}))
    res = await client.generate_json("hi")
    assert res.model == "backup-model"
    assert [model_of(c) for c in calls] == ["main-model", "backup-model"]


async def test_all_fail_raises(settings):
    client, calls = make(settings, lambda r, n: httpx.Response(503))
    with pytest.raises(GeminiUnavailable):
        await client.generate_json("hi", live=True)
    assert len(calls) == 4


async def test_invalid_json_goes_to_fallback(settings):
    bad = httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})
    client, _ = make(settings, lambda r, n: bad if model_of(r) == "main-model" else ok({"a": 5}))
    assert (await client.generate_json("hi")).model == "backup-model"


async def test_no_models_configured(settings):
    client = GeminiClient(settings.model_copy(update={"gemini_model": "", "gemini_fallback_model": ""}))
    with pytest.raises(GeminiUnavailable):
        await client.generate_json("hi")


def test_parse_strips_code_fence():
    payload = {"candidates": [{"content": {"parts": [{"text": '```json\n{"x": 1}\n```'}]}}]}
    assert parse_json_response(payload) == {"x": 1}
