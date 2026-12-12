"""P7-05 deterministic reply classification. Opt-out and complaint win over everything else
(spec: "Process opt-out/complaint before normal agent response"); matching errs toward opt-out.
"""

import re
from typing import Literal

Intent = Literal["opt_out", "complaint", "negative", "question", "positive", "other"]

_RULES: tuple[tuple[Intent, re.Pattern[str]], ...] = (
    (
        "opt_out",
        re.compile(
            r"\b(stop|unsubscribe|opt[\s-]?out|remove me|do not (contact|email)"
            r"|don'?t (contact|email))\b",
            re.I,
        ),
    ),
    (
        "complaint",
        re.compile(r"\b(spam|complaint|lawyer|legal action|report you|harass\w*)\b", re.I),
    ),
    ("negative", re.compile(r"\b(not interested|no thanks|no thank you|not a fit)\b", re.I)),
    ("question", re.compile(r"\?|\b(how|what|when|why|which|price|pricing|cost)\b", re.I)),
    (
        "positive",
        re.compile(
            r"\b(interested|sounds good|yes|let'?s talk|book|schedule|demo|tell me more)\b", re.I
        ),
    ),
)
_QUOTE_START = re.compile(r"^(On .+ wrote:|-----Original Message-----|--)\s*$")


def strip_quoted(text: str) -> str:
    """Only the new part of a reply: drop quoted lines and everything after a quote header."""
    kept: list[str] = []
    for line in text.splitlines():
        if _QUOTE_START.match(line.strip()):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def classify(text: str) -> Intent:
    fresh = strip_quoted(text)
    for intent, pattern in _RULES:
        if pattern.search(fresh):
            return intent
    return "other"


INTENT_LABEL: dict[str, str] = {
    "opt_out": "opt-out",
    "complaint": "complaint",
    "negative": "not interested",
    "question": "question",
    "positive": "interested",
    "other": "reply",
}
