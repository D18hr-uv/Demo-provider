"""Prompt-injection signals. A flag for review, never the only control (knowledge spec §4)."""

import re

_PATTERNS = [
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)?\s*instructions",
    r"disregard\s+(all\s+|the\s+)?(previous|prior|above)\s+",
    r"system\s+prompt",
    r"you\s+are\s+now\b",
    r"\bgrant\b.{0,40}\b(tool|permission|access)",
]
_RE = re.compile("|".join(_PATTERNS), re.IGNORECASE | re.DOTALL)


def is_suspicious(text: str) -> bool:
    return bool(_RE.search(text))
