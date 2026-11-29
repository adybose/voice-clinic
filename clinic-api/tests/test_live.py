"""Opt-in checks against the real APIs: `uv run pytest -m live -q`. Uses the root .env."""

import pytest

from clinic_api.ai.gemini import GeminiClient
from clinic_api.ai.lang import detect_script
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import get_settings

pytestmark = pytest.mark.live


async def test_gemini_live_json_translation():
    s = get_settings()
    if not s.gemini_api_key:
        pytest.skip("GEMINI_API_KEY not set")
    schema = {
        "type": "object",
        "properties": {"translation": {"type": "string"}, "unsure": {"type": "boolean"}, "reason": {"type": "string"}},
        "required": ["translation", "unsure", "reason"],
    }
    res = await GeminiClient(s).generate_json(
        "Take one tablet after dinner for five days.",
        system="Translate the user's words from English to simple spoken Hindi. Reply as JSON.",
        schema=schema,
        live=True,
    )
    print(f"\nGemini {res.model}: {res.latency_ms} ms, {res.data}")
    assert detect_script(res.data["translation"]) == "hi-IN"


async def test_sarvam_translate():
    s = get_settings()
    if not s.sarvam_api_key:
        pytest.skip("SARVAM_API_KEY not set")
    client = SarvamClient(s)
    out = await client.translate("Take one tablet after dinner for five days.", "en-IN", "od-IN")
    print(f"\nSarvam translate: {client.last_latency_ms} ms, {out}")
    assert detect_script(out) == "od-IN"


async def test_sarvam_tts_then_stt_round_trip(tmp_path):
    s = get_settings()
    if not s.sarvam_api_key:
        pytest.skip("SARVAM_API_KEY not set")
    client = SarvamClient(s)
    path = await client.tts_to_file("रात के खाने के बाद एक गोली लीजिए।", "hi-IN", tmp_path / "rx.wav")
    tts_ms = client.last_latency_ms
    assert path.stat().st_size > 1000
    res = await client.stt_file(path)
    print(f"\nSarvam TTS {tts_ms} ms ({path.stat().st_size} bytes); STT {client.last_latency_ms} ms: {res}")
    assert res.language_code == "hi-IN"
    assert detect_script(res.transcript) == "hi-IN"
