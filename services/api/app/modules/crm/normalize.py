"""FR-LEAD-006: normalisation for exact matching and conservative candidate keys.

Blank input normalises to None; malformed input raises ValueError with a user-facing message.
"""

import re
import unicodedata

import phonenumbers
from email_validator import EmailNotValidError, validate_email

_INVISIBLE = dict.fromkeys(map(ord, "​﻿⁠­"))
_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_LEGAL_SUFFIXES = {
    "pvt", "private", "ltd", "limited", "inc", "incorporated", "llc", "llp", "corp",
    "corporation", "co", "company", "gmbh", "plc", "pte", "sa", "ag",
}  # fmt: skip


def clean_text(value: str) -> str:
    """Trim, drop invisible/control characters, collapse whitespace. Unicode letters kept."""
    value = value.translate(_INVISIBLE)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Cc" or ch in " \t\n")
    return " ".join(value.split())


def email(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        result = validate_email(value, check_deliverability=False, test_environment=True)
    except EmailNotValidError as exc:
        raise ValueError("Enter a valid email address.") from exc
    return result.normalized.lower()


def phone(value: str | None, region: str | None) -> str | None:
    value = clean_text(value or "")
    if not value:
        return None
    try:
        parsed = phonenumbers.parse(value, (region or "IN").upper())
    except phonenumbers.NumberParseException as exc:
        raise ValueError("Enter a valid phone number, e.g. +91 98765 43210.") from exc
    if not phonenumbers.is_valid_number(parsed):
        raise ValueError("Enter a valid phone number, e.g. +91 98765 43210.")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def domain(value: str | None) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", raw.lower())
    host = re.split(r"[/?#]", host, maxsplit=1)[0]
    host = host.rsplit("@", 1)[-1].split(":", 1)[0].rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not _DOMAIN.fullmatch(host):
        raise ValueError("Enter a company domain such as acme.example.")
    return host


def name_key(value: str) -> str:
    """Case-, accent- and spacing-insensitive key for candidate matching (never auto-merge)."""
    decomposed = unicodedata.normalize("NFKD", clean_text(value))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.casefold().split())


def company_key(value: str) -> str:
    words = re.sub(r"[^\w\s]", " ", name_key(value)).split()
    while len(words) > 1 and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)
