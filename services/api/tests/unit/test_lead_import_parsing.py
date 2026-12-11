"""FR-LEAD-001: CSV parsing, header suggestion and row validation."""

import pytest

from app.core.errors import AppError
from app.modules.lead_imports.parsing import parse_csv, suggest_mapping
from app.modules.lead_imports.validation import validate_row


def test_bom_semicolons_quotes_and_blank_lines() -> None:
    data = '﻿Full Name;E-mail;Notes\r\n"Rao, Asha";asha@example.test;"line1\nline2"\r\n\r\n;;\r\n'
    parsed = parse_csv(data.encode())
    assert parsed.delimiter == ";"
    assert parsed.headers == ["Full Name", "E-mail", "Notes"]
    assert parsed.rows == [
        (2, {"Full Name": "Rao, Asha", "E-mail": "asha@example.test", "Notes": "line1\nline2"})
    ]


def test_tab_delimited_and_duplicate_blank_headers() -> None:
    parsed = parse_csv(b"name\temail\temail\t\nA\ta@x.test\tb@x.test\tz\n")
    assert parsed.delimiter == "\t"
    assert parsed.headers == ["name", "email", "email (2)", "Column 4"]


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "EMPTY_FILE"),
        (b"\n\n", "EMPTY_FILE"),
        ("name,email\nJosé,j@x.test\n".encode("latin-1"), "UNSUPPORTED_FILE_TYPE"),
        (b"MZ\x90\x00\x03\x00\x00\x00", "UNSUPPORTED_FILE_TYPE"),
        (b"name,email\n", "NO_ROWS"),
        (("c," * 51 + "\n" + "x," * 51 + "\n").encode(), "TOO_MANY_COLUMNS"),
        (("name\n" + "a\n" * 5001).encode(), "TOO_MANY_ROWS"),
    ],
)
def test_rejections(data: bytes, code: str) -> None:
    with pytest.raises(AppError) as e:
        parse_csv(data)
    assert e.value.code == code


def test_unicode_preserved() -> None:
    parsed = parse_csv("name,email\nप्रिया शर्मा,p@x.test\nJosé Ramírez,j@x.test\n".encode())
    assert [r[1]["name"] for r in parsed.rows] == ["प्रिया शर्मा", "José Ramírez"]


def test_suggest_mapping() -> None:
    headers = [
        "Contact Name",
        "Work Email",
        "Mobile",
        "Job Title",
        "Organisation",
        "Website",
        "Country",
        "Comments",
        "Ignored",
    ]
    assert suggest_mapping(headers) == {
        "full_name": "Contact Name",
        "email": "Work Email",
        "phone": "Mobile",
        "title": "Job Title",
        "company_name": "Organisation",
        "company_domain": "Website",
        "country": "Country",
        "notes": "Comments",
    }
    assert suggest_mapping(["First_Name", "last-name", "EMAIL"]) == {
        "first_name": "First_Name",
        "last_name": "last-name",
        "email": "EMAIL",
    }


M = {
    "full_name": "name",
    "email": "email",
    "phone": "phone",
    "country": "country",
    "company_domain": "web",
    "notes": "notes",
}


def codes(raw: dict[str, str], mapping: dict[str, str] = M) -> list[str]:
    return [e["code"] for e in validate_row(raw, mapping, "IN").errors]


def test_valid_row_is_normalised() -> None:
    check = validate_row(
        {
            "name": "  Asha   Rao ",
            "email": "ASHA@Example.test",
            "phone": "98765 43210",
            "country": "in",
            "web": "https://www.acme.example/x",
        },
        M,
        "US",
    )
    assert check.errors == []
    assert check.values["full_name"] == "Asha Rao"
    assert check.values["email"] == "asha@example.test"
    assert check.values["phone"] == "+919876543210"  # row country wins over default region
    assert check.values["country"] == "IN"
    assert check.values["company_domain"] == "acme.example"


def test_row_errors() -> None:
    assert codes({"name": "", "email": "a@x.test"}) == ["NAME_REQUIRED"]
    assert codes({"name": "A", "email": "", "phone": ""}) == ["CONTACT_METHOD_REQUIRED"]
    assert codes({"name": "A", "email": "bad"}) == ["EMAIL_INVALID"]
    assert codes({"name": "A", "email": "a@x.test", "phone": "12"}) == ["PHONE_INVALID"]
    assert codes({"name": "A", "email": "a@x.test", "country": "Narnia"}) == ["COUNTRY_INVALID"]
    assert codes({"name": "A", "email": "a@x.test", "web": "not a site"}) == ["DOMAIN_INVALID"]
    assert codes({"name": "A" * 301, "email": "a@x.test"}) == ["VALUE_TOO_LONG"]
    assert codes({"name": "A", "email": "a@x.test", "notes": "n" * 2001}) == ["VALUE_TOO_LONG"]


def test_country_names_accepted() -> None:
    assert (
        validate_row({"name": "A", "email": "a@x.test", "country": "India"}, M, "IN").values[
            "country"
        ]
        == "IN"
    )


def test_first_and_last_name_are_combined() -> None:
    check = validate_row(
        {"f": "Asha", "l": "Rao", "e": "a@x.test"},
        {"first_name": "f", "last_name": "l", "email": "e"},
        "IN",
    )
    assert check.values["full_name"] == "Asha Rao"


def test_formula_like_values_are_flagged_and_kept_verbatim() -> None:
    check = validate_row(
        {"name": '=HYPERLINK("http://evil")', "email": "a@x.test", "phone": "+91 98765 43210"},
        M,
        "IN",
    )
    assert check.formula_like is True
    assert check.values["full_name"] == '=HYPERLINK("http://evil")'
    assert (
        validate_row(
            {"name": "A", "email": "a@x.test", "phone": "+91 98765 43210"}, M, "IN"
        ).formula_like
        is False
    )
