"""FR-LEAD-006: normalisation used for exact matching."""

import pytest

from app.modules.crm import normalize


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(" Asha@Example.TEST ", "asha@example.test"), ("", None), ("   ", None)],
)
def test_email(raw: str, expected: str | None) -> None:
    assert normalize.email(raw) == expected


@pytest.mark.parametrize("raw", ["not-an-email", "a@", "a b@example.test"])
def test_email_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize.email(raw)


@pytest.mark.parametrize(
    ("raw", "region", "expected"),
    [
        ("+91 98765 43210", "US", "+919876543210"),
        ("098765-43210", "IN", "+919876543210"),
        ("(415) 555-2671", "US", "+14155552671"),
        ("", "IN", None),
    ],
)
def test_phone(raw: str, region: str, expected: str | None) -> None:
    assert normalize.phone(raw, region) == expected


@pytest.mark.parametrize("raw", ["12", "abc", "+99 123"])
def test_phone_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize.phone(raw, "IN")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://www.Northstar.example/about", "northstar.example"),
        ("WWW.acme.example", "acme.example"),
        ("acme.example.", "acme.example"),
        ("", None),
    ],
)
def test_domain(raw: str, expected: str | None) -> None:
    assert normalize.domain(raw) == expected


@pytest.mark.parametrize("raw", ["localhost", "not a domain", "http://"])
def test_domain_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize.domain(raw)


def test_name_key_ignores_case_accents_and_spacing() -> None:
    assert normalize.name_key("  José   Ramírez ") == normalize.name_key("jose ramirez")
    assert normalize.name_key("प्रिया शर्मा") == normalize.name_key("प्रिया  शर्मा")
    assert normalize.name_key("Priya Sharma") != normalize.name_key("Priya Verma")


def test_clean_name_preserves_unicode() -> None:
    assert normalize.clean_text("  प्रिया   शर्मा ") == "प्रिया शर्मा"
    assert normalize.clean_text("Zoë​ Müller") == "Zoë Müller"


def test_company_key_drops_legal_suffixes() -> None:
    assert normalize.company_key("Acme Pvt. Ltd.") == normalize.company_key("ACME")
    assert normalize.company_key("Acme Inc") == normalize.company_key("acme")
