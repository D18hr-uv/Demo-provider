"""FR-LEAD-001: CSV parsing. Values stay text; nothing is evaluated."""

import csv
import io
import re
from dataclasses import dataclass

from app.core.errors import AppError

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 50
DELIMITERS = (",", ";", "\t")

FIELDS = (
    "full_name",
    "first_name",
    "last_name",
    "email",
    "phone",
    "title",
    "company_name",
    "company_domain",
    "country",
    "notes",
)

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "full_name": ("name", "full name", "contact name", "contact", "person", "lead name", "lead"),
    "first_name": ("first name", "firstname", "given name", "forename"),
    "last_name": ("last name", "lastname", "surname", "family name"),
    "email": ("email", "e mail", "email address", "work email", "mail", "email id"),
    "phone": (
        "phone", "phone number", "mobile", "mobile number", "telephone", "tel",
        "contact number", "cell", "mobile no", "phone no",
    ),
    "title": ("title", "job title", "designation", "role", "position"),
    "company_name": (
        "company", "company name", "organisation", "organization", "account", "employer",
        "business", "org",
    ),
    "company_domain": ("domain", "website", "company website", "company domain", "url", "web"),
    "country": ("country", "country code", "nation"),
    "notes": ("notes", "note", "comments", "comment", "remarks"),
}  # fmt: skip


@dataclass(frozen=True)
class ParsedCsv:
    headers: list[str]
    rows: list[tuple[int, dict[str, str]]]  # (spreadsheet row number, header -> value)
    delimiter: str


def _reject(code: str, message: str, status: int = 422) -> AppError:
    return AppError(code, message, status)


def _decode(data: bytes) -> str:
    if b"\x00" in data:
        raise _reject("UNSUPPORTED_FILE_TYPE", "This is not a CSV text file.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _reject(
            "UNSUPPORTED_FILE_TYPE",
            "The file is not UTF-8 text. In your spreadsheet choose Save As → CSV UTF-8.",
        ) from None


def _delimiter(first_line: str) -> str:
    counts = {d: first_line.count(d) for d in DELIMITERS}
    best = max(DELIMITERS, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def _unique_headers(raw: list[str]) -> list[str]:
    out: list[str] = []
    seen: dict[str, int] = {}
    for i, h in enumerate(raw, start=1):
        name = " ".join(h.split()) or f"Column {i}"
        key = name.casefold()
        seen[key] = seen.get(key, 0) + 1
        out.append(name if seen[key] == 1 else f"{name} ({seen[key]})")
    return out


def parse_csv(data: bytes) -> ParsedCsv:
    if len(data) > MAX_BYTES:
        raise _reject("FILE_TOO_LARGE", "The file is larger than 2 MB.", 413)
    text = _decode(data)
    if not text.strip():
        raise _reject("EMPTY_FILE", "The file is empty.")
    first_line = text.lstrip("\r\n").split("\n", 1)[0]
    delimiter = _delimiter(first_line)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    headers: list[str] | None = None
    rows: list[tuple[int, dict[str, str]]] = []
    try:
        for row_no, record in enumerate(reader, start=1):
            if headers is None:
                if not any(cell.strip() for cell in record):
                    continue
                if len(record) > MAX_COLUMNS:
                    raise _reject(
                        "TOO_MANY_COLUMNS", f"The file has more than {MAX_COLUMNS} columns."
                    )
                headers = _unique_headers(record)
                continue
            if not any(cell.strip() for cell in record):
                continue
            if len(rows) >= MAX_ROWS:
                raise _reject("TOO_MANY_ROWS", f"The file has more than {MAX_ROWS:,} rows.")
            values = {h: (record[i] if i < len(record) else "") for i, h in enumerate(headers)}
            rows.append((row_no, values))
    except csv.Error:
        raise _reject("UNSUPPORTED_FILE_TYPE", "The file could not be read as CSV.") from None
    if headers is None:
        raise _reject("EMPTY_FILE", "The file is empty.")
    if not rows:
        raise _reject("NO_ROWS", "The file has a header row but no data rows.")
    return ParsedCsv(headers=headers, rows=rows, delimiter=delimiter)


def _key(header: str) -> str:
    return " ".join(re.sub(r"[_\-.]+", " ", header).casefold().split())


def suggest_mapping(headers: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for field in FIELDS:
        for header in headers:
            if header not in used and _key(header) in _SYNONYMS[field]:
                mapping[field] = header
                used.add(header)
                break
    if "full_name" in mapping and "first_name" in mapping:
        del mapping["first_name"]
        mapping.pop("last_name", None)
    return mapping
