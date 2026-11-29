"""Phone number normalisation. Patients are keyed by E.164 numbers."""

import re


def normalise_phone(raw: str | None) -> str:
    """Return an E.164 number. Bare 10-digit and 0-prefixed numbers are Indian (+91)."""
    if not raw or not raw.strip():
        raise ValueError("phone number is empty")
    text = raw.strip()
    digits = re.sub(r"\D", "", text)
    if not digits:
        raise ValueError(f"no digits in phone number: {raw!r}")
    if text.startswith("+"):
        return "+" + digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "+91" + digits[1:]
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return "+" + digits
