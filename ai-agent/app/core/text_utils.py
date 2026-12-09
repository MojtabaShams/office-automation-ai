"""Small input-normalisation helpers (Persian digits, mobile numbers, names)."""

from __future__ import annotations

import re

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_SPACES = re.compile(r"\s+")


def to_ascii_digits(value: str) -> str:
    return (value or "").translate(_DIGIT_MAP)


def normalize_mobile(value: str) -> str:
    """Return a canonical ``09xxxxxxxxx`` mobile number (or the trimmed input)."""
    digits = re.sub(r"\D", "", to_ascii_digits(value or ""))
    if digits.startswith("0098"):
        digits = "0" + digits[4:]
    elif digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif digits.startswith("9") and len(digits) == 10:
        digits = "0" + digits
    return digits


def normalize_national_id(value: str) -> str:
    return to_ascii_digits(value or "")


def normalize_username(value: str) -> str:
    return (value or "").strip().lower()


def normalize_person_name(value: str) -> str:
    return _SPACES.sub(" ", (value or "").strip())


def is_valid_mobile(value: str) -> bool:
    return bool(re.fullmatch(r"09\d{9}", value or ""))


def is_valid_national_id(value: str) -> bool:
    """National IDs contain exactly ten digits, without separators or checksum rules."""
    code = normalize_national_id(value)
    return bool(re.fullmatch(r"[0-9]{10}", code))


def is_valid_username(value: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9._-]{3,32}", normalize_username(value)))
