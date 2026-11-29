from clinic_api.ai.glossary import LANGUAGES, TERMS, glossary_text, terms_for
from clinic_api.ai.lang import detect_script

REQUIRED = {"tablet", "capsule", "syrup", "injection", "before food", "after food", "morning", "afternoon",
            "night", "days", "dizziness", "fever", "pain", "blood pressure", "sugar (diabetes)", "follow-up visit"}


def test_every_term_in_every_language():
    assert REQUIRED <= set(TERMS)
    for key, forms in TERMS.items():
        assert set(forms) == set(LANGUAGES), key


def test_terms_are_in_the_right_script():
    for lang in LANGUAGES:
        for key, word in terms_for(lang).items():
            assert detect_script(word) == lang, (lang, key, word)


def test_glossary_text_pairs():
    text = glossary_text("en-IN", "hi-IN")
    assert "tablet = गोली" in text
    assert "after food = खाना खाने के बाद" in text
    assert len(text.splitlines()) == len(TERMS)
    assert "गोली = ବଟିକା" in glossary_text("hi-IN", "od-IN")
