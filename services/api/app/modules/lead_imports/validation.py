"""FR-LEAD-001: per-row validation and normalisation (same function for dry-run and commit)."""

from dataclasses import dataclass, field
from typing import Any

import phonenumbers

from app.modules.crm import normalize

MAX_VALUE = 300
MAX_NOTES = 2000

_COUNTRY_NAMES = {
    "india": "IN", "bharat": "IN", "united states": "US", "usa": "US",
    "united states of america": "US",
    "united kingdom": "GB", "uk": "GB", "great britain": "GB", "england": "GB",
    "united arab emirates": "AE", "uae": "AE", "singapore": "SG", "australia": "AU",
    "canada": "CA", "germany": "DE", "france": "FR", "japan": "JP", "nepal": "NP",
    "bangladesh": "BD", "sri lanka": "LK", "saudi arabia": "SA", "netherlands": "NL",
}  # fmt: skip

MESSAGES = {
    "NAME_REQUIRED": "Name is missing.",
    "CONTACT_METHOD_REQUIRED": "Give an email address or a phone number.",
    "EMAIL_INVALID": "The email address is not valid.",
    "PHONE_INVALID": "The phone number is not valid.",
    "DOMAIN_INVALID": "The company website/domain is not valid.",
    "COUNTRY_INVALID": "Use a country name or two-letter code, e.g. IN.",
    "VALUE_TOO_LONG": "The value is too long.",
}


@dataclass
class RowCheck:
    values: dict[str, Any]
    errors: list[dict[str, str]] = field(default_factory=list)
    formula_like: bool = False

    def error(self, code: str, field_name: str) -> None:
        self.errors.append({"code": code, "field": field_name, "message": MESSAGES[code]})


def _country(value: str) -> str | None:
    value = normalize.clean_text(value)
    if not value:
        return None
    if len(value) == 2 and value.upper() in phonenumbers.SUPPORTED_REGIONS:
        return value.upper()
    found = _COUNTRY_NAMES.get(value.casefold())
    if found is None:
        raise ValueError(value)
    return found


def _is_formula_like(value: str) -> bool:
    v = value.strip()
    if not v:
        return False
    if v[0] in "=@":
        return True
    return v[0] in "+-" and not all(ch in "+-0123456789 ().\t" for ch in v)


def validate_row(raw: dict[str, str], mapping: dict[str, str], default_region: str) -> RowCheck:
    def get(name: str) -> str:
        header = mapping.get(name)
        return raw.get(header, "") if header else ""

    check = RowCheck(values={})
    check.formula_like = any(_is_formula_like(raw.get(h, "")) for h in mapping.values())

    for name in ("full_name", "first_name", "last_name", "email", "phone", "title",
                 "company_name", "company_domain", "country", "notes"):  # fmt: skip
        limit = MAX_NOTES if name == "notes" else MAX_VALUE
        if len(get(name)) > limit:
            check.error("VALUE_TOO_LONG", name)
    if check.errors:
        return check

    full = normalize.clean_text(get("full_name"))
    if not full:
        full = normalize.clean_text(f"{get('first_name')} {get('last_name')}")
    check.values["full_name"] = full or None
    if not full:
        check.error("NAME_REQUIRED", "full_name")

    try:
        check.values["country"] = _country(get("country"))
    except ValueError:
        check.values["country"] = None
        check.error("COUNTRY_INVALID", "country")

    email_raw, phone_raw = get("email").strip(), normalize.clean_text(get("phone"))
    try:
        check.values["email"] = normalize.email(email_raw)
    except ValueError:
        check.values["email"] = None
        check.error("EMAIL_INVALID", "email")
    try:
        check.values["phone"] = normalize.phone(
            phone_raw, check.values["country"] or default_region
        )
    except ValueError:
        check.values["phone"] = None
        check.error("PHONE_INVALID", "phone")
    if not email_raw and not phone_raw:
        check.error("CONTACT_METHOD_REQUIRED", "email")

    try:
        check.values["company_domain"] = normalize.domain(get("company_domain"))
    except ValueError:
        check.values["company_domain"] = None
        check.error("DOMAIN_INVALID", "company_domain")

    for name in ("title", "company_name", "notes"):
        check.values[name] = normalize.clean_text(get(name)) or None
    return check
