"""Parser boundary child process. Run as a standalone script (no app imports, no secrets).

Usage: python -I extract_cli.py <pdf|docx|txt> <path> [max_output_bytes] [cpu_seconds]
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


MEMORY_LIMIT = 1024 * 1024 * 1024  # 1 GiB address space


def _limit_self(max_output: int, cpu_seconds: int) -> None:
    """Best effort: some limits are not enforced on every OS (e.g. RLIMIT_AS on macOS)."""
    import resource

    limits = [
        (resource.RLIMIT_CPU, cpu_seconds),
        (resource.RLIMIT_FSIZE, max_output + 1024),  # stdout is a file: caps what we can write
        (resource.RLIMIT_AS, MEMORY_LIMIT),
        (resource.RLIMIT_DATA, MEMORY_LIMIT),
    ]
    for kind, value in limits:
        try:
            _soft, hard = resource.getrlimit(kind)
            cap = value if hard == resource.RLIM_INFINITY else min(value, hard)
            resource.setrlimit(kind, (cap, hard))
        except (ValueError, OSError):
            pass


def main() -> int:
    kind, path = sys.argv[1], sys.argv[2]
    max_output = int(sys.argv[3]) if len(sys.argv) > 3 else 5 * 1024 * 1024
    cpu_seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 31
    _limit_self(max_output, cpu_seconds)
    try:
        pages = _extract(kind, path)
    except Exception:  # noqa: BLE001 - any parser failure is reported as a code, never a trace
        print(json.dumps({"error": "EXTRACTION_FAILED"}))
        return 2
    print(json.dumps({"pages": pages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
