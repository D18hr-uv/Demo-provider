"""P3-02: type is decided by content; filenames are only metadata."""

import io
import zipfile

import pytest

from app.modules.knowledge.validation import (
    EICAR,
    has_malware_signature,
    sanitize_filename,
    sniff_type,
)


def _docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


def _zip_not_docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("evil.sh", "rm -rf /")
    return buf.getvalue()


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"%PDF-1.4\n...", "pdf"),
        (_docx(), "docx"),
        ("Hello — café\n".encode(), "txt"),
        (b"# Heading\n\nMarkdown body", "txt"),
        (b"MZ\x90\x00\x03\x00\x00\x00", None),  # Windows executable
        (b"\x7fELF\x02\x01", None),
        (b"text with a NUL\x00byte", None),
        (b"\xff\xfe\xfa invalid utf8", None),
        (_zip_not_docx(), None),
    ],
)
def test_sniff_type(data: bytes, expected: str | None) -> None:
    assert sniff_type(data) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\deck.docx", "deck.docx"),
        ("bad\x00name\n.txt", "badname.txt"),
        ("", "upload"),
        ("..", "upload"),
        ("a" * 300 + ".txt", "a" * 196 + ".txt"),
    ],
)
def test_sanitize_filename(raw: str, expected: str) -> None:
    assert sanitize_filename(raw) == expected


def test_eicar_detected() -> None:
    assert has_malware_signature(b"prefix " + EICAR + b" suffix")
    assert not has_malware_signature(b"ordinary text")
