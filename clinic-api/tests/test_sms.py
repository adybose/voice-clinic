from types import SimpleNamespace

from clinic_api.config import Settings
from clinic_api.notify import sms


def test_make_sender_needs_all_twilio_settings(monkeypatch):
    assert sms.make_sender(Settings(twilio_account_sid="AC1", twilio_auth_token="t")) is None
    created = {}

    class FakeClient:
        def __init__(self, sid, token):
            created["auth"] = (sid, token)
            self.messages = SimpleNamespace(create=lambda **kw: created.setdefault("msg", kw) and SimpleNamespace(sid="SM123"))

    monkeypatch.setattr("twilio.rest.Client", FakeClient)
    sender = sms.make_sender(Settings(twilio_account_sid="AC1", twilio_auth_token="t", twilio_phone_number="+15550001111"))
    assert sender.send("+919800000001", "नमस्ते") == "SM123"
    assert created["auth"] == ("AC1", "t")
    assert created["msg"] == {"to": "+919800000001", "from_": "+15550001111", "body": "नमस्ते"}
