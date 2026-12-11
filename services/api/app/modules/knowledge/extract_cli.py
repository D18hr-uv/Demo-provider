"""Parser boundary child process. Run as a standalone script (no app imports, no secrets).

Usage: python -I extract_cli.py <pdf|docx|txt> <path>
Prints JSON {"pages": [[page_or_null, text], ...]} or {"error": CODE} with exit status 2.
"""

import json
import sys


def _extract(kind: str, path: str) -> list[tuple[int | None, str]]:
    if kind == "txt":
        with open(path, encoding="utf-8") as f:
            return [(None, f.read())]
    if kind == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(path, strict=False)
        return [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, start=1)]
    if kind == "docx":
        import docx

        document = docx.Document(path)
        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
        return [(None, "\n\n".join(paragraphs))]
    raise ValueError(kind)


def main() -> int:
    kind, path = sys.argv[1], sys.argv[2]
    try:
        pages = _extract(kind, path)
    except Exception:  # noqa: BLE001 - any parser failure is reported as a code, never a trace
        print(json.dumps({"error": "EXTRACTION_FAILED"}))
        return 2
    print(json.dumps({"pages": pages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
