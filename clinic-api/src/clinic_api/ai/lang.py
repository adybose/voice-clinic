"""Language codes, names and script-based language detection."""

HINDI, ODIA, KANNADA, ENGLISH = "hi-IN", "od-IN", "kn-IN", "en-IN"
# Other Indian languages a patient may slip into; recognised (and translated from),
# but not offered as session languages.
BENGALI, GUJARATI, PUNJABI, TAMIL, TELUGU, MALAYALAM = "bn-IN", "gu-IN", "pa-IN", "ta-IN", "te-IN", "ml-IN"
PATIENT_LANGS = (HINDI, ODIA)
DOCTOR_LANGS = (ENGLISH, KANNADA)
INDIAN_LANGS = (HINDI, ODIA, KANNADA, BENGALI, GUJARATI, PUNJABI, TAMIL, TELUGU, MALAYALAM)

LANG_NAMES = {
    HINDI: "Hindi", ODIA: "Odia", KANNADA: "Kannada", ENGLISH: "English", BENGALI: "Bengali",
    GUJARATI: "Gujarati", PUNJABI: "Punjabi", TAMIL: "Tamil", TELUGU: "Telugu", MALAYALAM: "Malayalam",
}

# Unicode blocks. Devanagari covers Hindi (and Bhojpuri and Marathi, served as Hindi).
_SCRIPTS = (
    (HINDI, 0x0900, 0x097F),
    (BENGALI, 0x0980, 0x09FF),
    (PUNJABI, 0x0A00, 0x0A7F),
    (GUJARATI, 0x0A80, 0x0AFF),
    (ODIA, 0x0B00, 0x0B7F),
    (TAMIL, 0x0B80, 0x0BFF),
    (TELUGU, 0x0C00, 0x0C7F),
    (KANNADA, 0x0C80, 0x0CFF),
    (MALAYALAM, 0x0D00, 0x0D7F),
)

MIN_SHARE = 0.6


def _script_of(ch: str) -> str | None:
    cp = ord(ch)
    for code, lo, hi in _SCRIPTS:
        if lo <= cp <= hi:
            return code
    if ch.isascii() and ch.isalpha():
        return ENGLISH
    return None


def _word_script(word: str) -> str | None:
    counts: dict[str, int] = {}
    for ch in word:
        code = _script_of(ch)
        if code:
            counts[code] = counts.get(code, 0) + 1
    return max(counts, key=counts.get) if counts else None


def detect_script(text: str, min_share: float = MIN_SHARE) -> str | None:
    """Language code of the dominant script, or None if the text is empty or too mixed.

    Counts words, not letters, so code-mixed speech ("मुझे BP है") still reads
    as Hindi. Words with no letters (digits, punctuation) are ignored. A script
    must hold at least `min_share` of the words to win.
    """
    counts: dict[str, int] = {}
    for word in text.split():
        code = _word_script(word)
        if code:
            counts[code] = counts.get(code, 0) + 1
    total = sum(counts.values())
    if not total:
        return None
    code, n = max(counts.items(), key=lambda kv: kv[1])
    return code if n / total >= min_share else None


def normalise_lang(code: str | None) -> str | None:
    """Map STT language codes (e.g. 'hi', 'or-IN', 'HI-in') to our codes."""
    if not code:
        return None
    base = code.split("-")[0].lower()
    return {
        "hi": HINDI, "mr": HINDI, "od": ODIA, "or": ODIA, "kn": KANNADA, "en": ENGLISH, "bn": BENGALI,
        "gu": GUJARATI, "pa": PUNJABI, "ta": TAMIL, "te": TELUGU, "ml": MALAYALAM,
    }.get(base)


def lang_name(code: str) -> str:
    return LANG_NAMES.get(code, code)
