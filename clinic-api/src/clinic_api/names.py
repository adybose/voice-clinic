"""Script-independent name keys, so one person is recognised whether the agent
wrote their name as "Aditya", "आदित्य" or "ଆଦିତ୍ୟ".

The key is a consonant skeleton: vowels, vowel signs, aspiration (h) and y are
dropped, similar sounds are merged (sh/s, v/w/b, f/p, z/j, q/k), and doubled
letters collapse. It is a heuristic for telling apart the few people who share
one family phone, not a general name matcher.
"""

import re
import unicodedata

# Devanagari consonants (and their Odia twins at codepoint - 0x200).
_INDIC = {
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n",
    "च": "c", "छ": "c", "ज": "j", "झ": "j", "ञ": "n",
    "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n",
    "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n", "ऩ": "n",
    "प": "p", "फ": "p", "ब": "b", "भ": "b", "म": "m",
    "य": "", "र": "r", "ऱ": "r", "ल": "l", "ळ": "l", "ऴ": "l", "व": "v",
    "श": "s", "ष": "s", "स": "s", "ह": "",
    "क़": "k", "ख़": "k", "ग़": "g", "ज़": "j", "ड़": "d", "ढ़": "d", "फ़": "p", "य़": "",
    "ं": "n",
}
_ODIA_EXTRA = {"ୟ": "", "ୱ": "v", "ଡ଼": "d", "ଢ଼": "d", "ଂ": "n"}

HONORIFICS = {
    "ji", "jee", "shri", "sri", "shree", "smt", "shrimati", "mr", "mrs", "ms", "dr", "kumari",
    "जी", "श्री", "श्रीमती", "कुमारी", "डॉ", "ଜୀ", "ଜି", "ଶ୍ରୀ", "ଶ୍ରୀମତୀ",
}

_LATIN_MAP = str.maketrans({"f": "p", "z": "j", "q": "k", "x": "k"})


_VIRAMAS = {"\u094d", "\u0b4d"}
_NUKTAS = {"\u093c", "\u0b3c"}


def _indic_letter(ch: str) -> str | None:
    """Latin letter for a consonant, "" for a silent one, None for anything else."""
    cp = ord(ch)
    if 0x0B00 <= cp <= 0x0B7F:  # Odia: use the parallel Devanagari letter
        if ch in _ODIA_EXTRA:
            return _ODIA_EXTRA[ch]
        ch = chr(cp - 0x200)
    return _INDIC.get(ch)


def _romanise(word: str) -> str:
    """Rough romanisation that keeps vowel positions as 'a', so clusters (त्त)
    and separate letters (न…न) stay distinguishable."""
    chars = [c for c in unicodedata.normalize("NFC", word) if c not in _NUKTAS]
    out = []
    for i, ch in enumerate(chars):
        if ch.isascii():
            if ch.isalpha():
                out.append(ch.lower())
            continue
        letter = _indic_letter(ch)
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if letter is None:  # vowels and vowel signs
            if ch not in _VIRAMAS and unicodedata.category(ch) in ("Lo", "Mc", "Mn"):
                out.append("a")
            continue
        out.append(letter)
        if ch not in ("ं", "ଂ") and nxt not in _VIRAMAS:
            out.append("a")  # inherent vowel (or the following vowel sign)
    return "".join(out)


def _word_key(word: str) -> str:
    text = _romanise(word).translate(_LATIN_MAP)
    text = re.sub(r"(?<=[aeiou])w", "", text)  # "ow" in Gowda is a vowel
    text = re.sub(r"(.)\1+", r"\1", text)  # Adittya, अन्ना
    text = re.sub(r"[aeiouhy]", "", text)
    return text.replace("w", "b").replace("v", "b")  # Odia writes v as ବ


def name_key(name: str | None) -> str:
    """Space-separated skeletons of the name's words, honorifics removed."""
    if not name:
        return ""
    words = [w for w in re.split(r"[\s,.।]+", unicodedata.normalize("NFC", name)) if w]
    keys = [_word_key(w) for w in words if w.lower() not in HONORIFICS]
    return " ".join(k for k in keys if k)


def same_person(key_a: str, key_b: str) -> bool:
    """Match on the first name: "Ruby" and "Ruby Sharma" are the same caller's mother."""
    if not key_a or not key_b:
        return False
    return key_a.split()[0] == key_b.split()[0]
