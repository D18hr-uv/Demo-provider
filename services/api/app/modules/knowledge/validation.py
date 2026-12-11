"""P3-02: upload checks. File type is decided by content, never by the filename."""

import io
import re
import unicodedata
import zipfile
from typing import Literal

FileType = Literal["pdf", "docx", "txt"]

# The industry-standard antivirus test string. Real scanning is SIMULATED locally (no scanner).
EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
SCAN_MODE = "SIMULATED"


def has_malware_signature(data: bytes) -> bool:
    return EICAR in data


def _is_docx(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "word/document.xml" in z.namelist()
    except zipfile.BadZipFile:
        return False


_ALLOWED_CONTROLS = {"\t", "\n", "\r", "\f"}


MAX_DOCX_UNCOMPRESSED = 100 * 1024 * 1024


def docx_uncompressed_size(data: bytes) -> int:
    """Declared total size of all members (zipfile never reads past a member's declared size)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return sum(info.file_size for info in z.infolist())


def _is_text(data: bytes) -> bool:
    """UTF-8 with no control characters except tab/newline/CR/form feed (rejects binaries)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not any((ord(ch) < 32 or ord(ch) == 127) and ch not in _ALLOWED_CONTROLS for ch in text)


def sniff_type(data: bytes) -> FileType | None:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "docx" if _is_docx(data) else None
    if _is_text(data):
        return "txt"
    return None


_MAX_NAME = 200


def sanitize_filename(name: str) -> str:
    """Display-only name: last path segment, no control characters, at most 200 chars."""
    base = re.split(r"[\\/]", name)[-1]
    base = "".join(ch for ch in base if unicodedata.category(ch)[0] != "C").strip()
    if base in {"", ".", ".."}:
        return "upload"
    if len(base) > _MAX_NAME:
        stem, dot, ext = base.rpartition(".")
        if dot and len(ext) <= 10:
            base = stem[: _MAX_NAME - len(ext) - 1] + "." + ext
        else:
            base = base[:_MAX_NAME]
    return base
