from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from clinic_api.phone import normalise_phone
from clinic_api.speech import booking_sms, date_phrase, time_phrase

IST = ZoneInfo("Asia/Kolkata")


@pytest.mark.parametrize("raw,expected", [
    ("+91 98765 43210", "+919876543210"), ("9876543210", "+919876543210"), ("09876543210", "+919876543210"),
    ("919876543210", "+919876543210"), ("0091-98765-43210", "+919876543210"), ("+1 (555) 010-0000", "+15550100000"),
])
def test_normalise_phone(raw, expected):
    assert normalise_phone(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", None, "abc"])
def test_normalise_phone_rejects(raw):
    with pytest.raises(ValueError):
        normalise_phone(raw)


def test_time_phrases():
    t = datetime(2026, 12, 1, 9, 15, tzinfo=IST)
    assert time_phrase(t, "hi-IN") == "सुबह 9 बजकर 15 मिनट"
    assert time_phrase(t.replace(minute=0), "hi-IN") == "सुबह 9 बजे"
    assert time_phrase(t.replace(hour=12, minute=30), "od-IN") == "ମଧ୍ୟାହ୍ନ 12ଟା 30 ମିନିଟ"


def test_date_phrases():
    today = date(2026, 11, 30)
    assert date_phrase(date(2026, 12, 1), today, "hi-IN") == "कल, मंगलवार 1 दिसंबर"
    assert date_phrase(date(2026, 11, 30), today, "od-IN") == "ଆଜି, ସୋମବାର 30 ନଭେମ୍ବର"
    assert date_phrase(date(2026, 12, 9), today, "hi-IN") == "बुधवार 9 दिसंबर"


def test_booking_sms():
    text = booking_sms(lang="od-IN", hospital="ସିଟି ହସ୍ପିଟାଲ", patient_name="ରୁବି", token=4, doctor_local="ଅନନ୍ୟା ରାଓ",
                       start_local=datetime(2026, 12, 1, 10, 45, tzinfo=IST))
    assert text == "ସିଟି ହସ୍ପିଟାଲ: ରୁବି ଜୀ, ଟୋକନ ନମ୍ବର 4। ଡାକ୍ତର ଅନନ୍ୟା ରାଓ, 1 ଡିସେମ୍ବର, ସକାଳ 10:45। ପନ୍ଦର ମିନିଟ ଆଗରୁ ଆସିବେ।"
