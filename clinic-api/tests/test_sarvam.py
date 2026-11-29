import base64
import json

import httpx
import pytest

from clinic_api.ai.sarvam import SarvamClient, SarvamError


def make(settings, responder, **overrides):
    calls = []

    def handler(request):
        calls.append(request)
        return responder(request)

    s = settings.model_copy(update=overrides)
    return SarvamClient(s, http=httpx.AsyncClient(transport=httpx.MockTransport(handler))), calls


async def test_translate_payload_and_result(settings):
    client, calls = make(settings, lambda r: httpx.Response(200, json={"translated_text": "एक गोली लें", "source_language_code": "en-IN"}))
    out = await client.translate("Take one tablet", "en-IN", "hi-IN")
    assert out == "एक गोली लें"
    req = calls[0]
    assert req.url.path == "/translate"
    assert req.headers["api-subscription-key"] == "test-sarvam"
    assert json.loads(req.content) == {
        "input": "Take one tablet", "source_language_code": "en-IN", "target_language_code": "hi-IN", "mode": "formal",
    }


async def test_translate_includes_model_when_set(settings):
    client, calls = make(settings, lambda r: httpx.Response(200, json={"translated_text": "x"}), sarvam_translate_model="mayura:v1")
    await client.translate("a", "en-IN", "od-IN")
    assert json.loads(calls[0].content)["model"] == "mayura:v1"


async def test_translate_rejects_long_text(settings):
    client, calls = make(settings, lambda r: httpx.Response(200))
    with pytest.raises(ValueError):
        await client.translate("a" * 1001, "en-IN", "hi-IN")
    assert calls == []


async def test_tts_to_file_writes_decoded_audio(settings, tmp_path):
    audio = b"RIFF....WAVEfmt "
    client, calls = make(
        settings,
        lambda r: httpx.Response(200, json={"audios": [base64.b64encode(audio).decode()]}),
        sarvam_tts_model="bulbul:v3", sarvam_tts_speaker="shubh",
    )
    path = await client.tts_to_file("नमस्ते", "hi-IN", tmp_path / "rx" / "1.mp3")
    assert path.read_bytes() == audio
    body = json.loads(calls[0].content)
    assert calls[0].url.path == "/text-to-speech"
    assert body == {"text": "नमस्ते", "target_language_code": "hi-IN", "speaker": "shubh", "model": "bulbul:v3", "output_audio_codec": "mp3"}


async def test_tts_rejects_unknown_suffix(settings, tmp_path):
    client, _ = make(settings, lambda r: httpx.Response(200))
    with pytest.raises(ValueError):
        await client.tts_to_file("x", "hi-IN", tmp_path / "a.ogg")


async def test_stt_file_returns_language(settings, tmp_path):
    f = tmp_path / "q.wav"
    f.write_bytes(b"RIFFdata")
    client, calls = make(
        settings,
        lambda r: httpx.Response(200, json={"transcript": "पेट में दर्द", "language_code": "hi-IN", "language_probability": 0.97}),
    )
    res = await client.stt_file(f)
    assert (res.transcript, res.language_code, res.language_probability) == ("पेट में दर्द", "hi-IN", 0.97)
    req = calls[0]
    assert req.url.path == "/speech-to-text"
    assert req.headers["content-type"].startswith("multipart/form-data")
    assert b'name="language_code"' in req.content and b"unknown" in req.content
    assert b'name="file"; filename="q.wav"' in req.content


async def test_error_raises_with_status(settings):
    client, _ = make(settings, lambda r: httpx.Response(403, json={"error": {"code": "invalid_api_key_error"}}))
    with pytest.raises(SarvamError) as e:
        await client.translate("a", "en-IN", "hi-IN")
    assert e.value.status == 403


async def test_timeout_raises_sarvam_error(settings):
    def responder(request):
        raise httpx.ConnectTimeout("down", request=request)

    client, _ = make(settings, responder)
    with pytest.raises(SarvamError) as e:
        await client.translate("a", "en-IN", "hi-IN")
    assert e.value.status == 0
