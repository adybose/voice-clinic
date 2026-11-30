"""Fake AI clients for API tests."""

from clinic_api.ai.gemini import GeminiResult, GeminiUnavailable


class FakeGemini:
    def __init__(self, data=None, fail=False):
        self.data = data or {}
        self.fail = fail
        self.calls = []

    async def generate_json(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        if self.fail:
            raise GeminiUnavailable("fake outage")
        if "reads only English" in (kwargs.get("system") or ""):
            data = english_from_prompt(prompt)
        else:
            data = self.data(prompt) if callable(self.data) else self.data
        return GeminiResult(data=data, model="fake", latency_ms=5, attempts=1)

    @property
    def triage_calls(self):
        return [c for c in self.calls if "reads only English" not in (c[1].get("system") or "")]


def english_from_prompt(prompt: str) -> dict:
    """Fake English details: 'EN:<original>' for each field, or '' when empty."""
    fields = dict(line.split(": ", 1) for line in prompt.splitlines() if ": " in line)
    def en(key):
        value = fields.get(key, "").strip()
        return f"EN:{value}" if value else ""
    name = fields.get("Patient's name", "")
    gender = "female" if name.strip().lower().startswith(("ruby", "रूबी", "ରୁବି", "meera", "sita")) else "male" if name else "unknown"
    return {"name_en": en("Patient's name"), "since_when_en": en("Since when"),
            "current_medicines_en": en("Current medicines"), "gender": gender}


class FakeSarvam:
    def __init__(self):
        self.calls = []

    async def translate(self, text, source, target, **kwargs):
        self.calls.append((text, source, target))
        return f"EN[{text}]"

    async def tts(self, text, language, *, codec="wav", speaker=None):
        import io
        import wave
        self.calls.append(("tts", text, language, speaker))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 2205)  # 0.1 s of silence
        return buf.getvalue()

    async def transliterate(self, text, source, target="en-IN"):
        self.calls.append((text, source, target))
        return f"translit {text}"


class FakeSmsSender:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.sent = []

    def send(self, to, body):
        if self.error:
            raise self.error
        self.sent.append((to, body))
        return f"SM{len(self.sent):032d}"
