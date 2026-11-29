"""Language codes, names and script-based language detection."""

HINDI, ODIA, KANNADA, ENGLISH = "hi-IN", "od-IN", "kn-IN", "en-IN"
PATIENT_LANGS = (HINDI, ODIA)
DOCTOR_LANGS = (ENGLISH, KANNADA)

LANG_NAMES = {HINDI: "Hindi", ODIA: "Odia", KANNADA: "Kannada", ENGLISH: "English"}

# Unicode blocks. Devanagari covers Hindi (and Bhojpuri, served as Hindi).
_SCRIPTS = (
    (HINDI, 0x0900, 0x097F),
    (ODIA, 0x0B00, 0x0B7F),
    (KANNADA, 0x0C80, 0x0CFF),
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
    return {"hi": HINDI, "od": ODIA, "or": ODIA, "kn": KANNADA, "en": ENGLISH}.get(base)


def lang_name(code: str) -> str:
    return LANG_NAMES.get(code, code)
