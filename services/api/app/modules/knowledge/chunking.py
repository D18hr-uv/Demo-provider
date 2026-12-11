"""P3-04: paragraph-aware chunking with overlap; page numbers carried per chunk."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    chunk_no: int
    page: int | None
    text: str


def _paragraphs(text: str) -> list[str]:
    paras = (re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text))
    return [p for p in paras if p]


def _split_long(para: str, max_chars: int) -> list[str]:
    parts, current = [], ""
    for word in para.split(" "):
        if current and len(current) + 1 + len(word) > max_chars:
            parts.append(current)
            current = word[:max_chars]
        else:
            current = f"{current} {word}" if current else word[:max_chars]
    if current:
        parts.append(current)
    return parts


def _tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return ""
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1 :] if space != -1 else tail


def chunk_pages(
    pages: list[tuple[int | None, str]], max_chars: int = 1000, overlap: int = 150
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for page, text in pages:
        pieces = [s for p in _paragraphs(text) for s in _split_long(p, max_chars)]
        current = ""
        for piece in pieces:
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= max_chars:
                current = candidate
                continue
            chunks.append(Chunk(len(chunks), page, current))
            carry = _tail(current, overlap)
            current = (
                f"{carry} {piece}" if carry and len(carry) + 1 + len(piece) <= max_chars else piece
            )
        if current:
            chunks.append(Chunk(len(chunks), page, current))
    return chunks
