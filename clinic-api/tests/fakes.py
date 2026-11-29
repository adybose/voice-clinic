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
        data = self.data(prompt) if callable(self.data) else self.data
        return GeminiResult(data=data, model="fake", latency_ms=5, attempts=1)


class FakeSarvam:
    def __init__(self):
        self.calls = []

    async def translate(self, text, source, target, **kwargs):
        self.calls.append((text, source, target))
        return f"EN[{text}]"
