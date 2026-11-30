import pytest

from clinic_api.ai.lang import detect_script, lang_name, normalise_lang


@pytest.mark.parametrize(
    "text,expected",
    [
        ("3 दिन से पेट में दर्द है, बुखार भी है", "hi-IN"),
        ("ମୋର ପେଟ ବିନ୍ଧୁଛି", "od-IN"),
        ("ನನಗೆ ಜ್ವರ ಇದೆ", "kn-IN"),
        ("What is the problem?", "en-IN"),
        ("मुझे BP है और sugar भी", "hi-IN"),
        ("", None),
        ("123 ... !!", None),
        ("hello नमस्ते", None),
    ],
)
def test_detect_script(text, expected):
    assert detect_script(text) == expected


@pytest.mark.parametrize("code,expected", [("hi-IN", "hi-IN"), ("or-IN", "od-IN"), ("od", "od-IN"), ("KN-in", "kn-IN"), ("ta-IN", "ta-IN"), ("xx-IN", None), (None, None)])
def test_normalise_lang(code, expected):
    assert normalise_lang(code) == expected


def test_lang_name():
    assert lang_name("od-IN") == "Odia"
