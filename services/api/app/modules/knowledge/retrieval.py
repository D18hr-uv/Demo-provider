"""P3-06/07: hybrid retrieval with evidence objects and abstention (FR-KNOW-005..008).

Retrieved text is untrusted data: it is returned as evidence, never executed or obeyed.
"""

import re
import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.modules.knowledge.embeddings import EmbeddingProvider, HashingEmbedder, tokens

MIN_SCORE = 0.3
MIN_COVERAGE = 0.5
MAX_EVIDENCE = 5
_PRICE_WORDS = {"price", "prices", "pricing", "cost", "costs", "fee", "fees", "much"}
_GENERIC_PRICE_WORDS = {"per", "user", "month", "year", "learner", "seat", "plan", "current"}


class Evidence(BaseModel):
    kind: Literal["document", "structured_fact"]
    source_id: uuid.UUID | None
    title: str
    version: int | None
    chunk_no: int | None
    page: int | None
    text: str
    score: float
    suspicious: bool = False


class SearchResult(BaseModel):
    status: Literal["ANSWERED", "ABSTAINED"]
    reason: str | None
    answer: str | None
    evidence: list[Evidence]


def _stem(token: str) -> str:
    return token[:-1] if len(token) > 3 and token.endswith("s") else token


def _terms(text_: str) -> set[str]:
    return {_stem(t) for t in tokens(text_)}


def _coverage(query_terms: set[str], chunk: str) -> float:
    return len(query_terms & _terms(chunk)) / len(query_terms) if query_terms else 0.0


def _best_sentences(chunk: str, query_terms: set[str], limit: int = 2) -> str:
    """Quote the statements that best match the query. Headings and questions are skipped:
    they tend to echo the query rather than answer it."""
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n+", chunk)
        if s.strip() and not s.lstrip().startswith("#") and not s.strip().endswith("?")
    ]
    if not sentences:
        return chunk.strip()
    ranked = sorted(range(len(sentences)), key=lambda i: -len(query_terms & _terms(sentences[i])))
    keep = sorted(i for i in ranked[:limit] if query_terms & _terms(sentences[i]))
    return " ".join(sentences[i] for i in keep) or sentences[0]


_SQL = text(
    """
    SELECT c.source_id, s.title, c.source_version, c.chunk_no, c.page, c.text, c.suspicious,
           -- A chunk with no searchable words has a zero vector; cosine is NaN. Treat as 0 so
           -- such chunks can never outrank (or crowd out) real matches.
           0.6 * COALESCE(NULLIF(1 - (c.embedding <=> CAST(:qvec AS vector)), 'NaN'), 0)
             + 0.4 * LEAST(1.0, ts_rank_cd(c.tsv, to_tsquery('english', :tsq)) * 10) AS score
    FROM knowledge_chunks c
    JOIN knowledge_sources s ON s.id = c.source_id AND s.tenant_id = c.tenant_id
    WHERE c.tenant_id = :tenant_id
      AND s.status <> 'deleted'
      AND s.approved_version IS NOT NULL
      AND c.source_version = s.approved_version
      AND (s.expires_at IS NULL OR s.expires_at > now())
      AND (CAST(:business_ids AS uuid[]) IS NULL
           OR s.business_id = ANY(CAST(:business_ids AS uuid[])))
      AND (CAST(:source_ids AS uuid[]) IS NULL OR s.id = ANY(CAST(:source_ids AS uuid[])))
    ORDER BY score DESC, c.source_id, c.chunk_no
    LIMIT 20
    """
).bindparams(bindparam("business_ids"), bindparam("source_ids"))


def _structured_prices(
    db: Session, tenant_id: uuid.UUID, business_ids: list[uuid.UUID], on: date
) -> list[Evidence]:
    from app.modules.catalog.service import business_facts

    out = []
    for business_id in business_ids:
        facts = business_facts(db, tenant_id, business_id, on)
        for p in facts.products:
            if p.current_price is None:
                continue
            price = p.current_price
            out.append(
                Evidence(
                    kind="structured_fact",
                    source_id=None,
                    title=f"{p.name} — current price",
                    version=None,
                    chunk_no=None,
                    page=None,
                    text=(
                        f"{p.name}: {price.currency} {price.amount:.2f} {price.unit} "
                        f"(current since {price.valid_from.isoformat()})"
                    ),
                    score=1.0,
                )
            )
    return out


def search(
    db: Session,
    tenant_id: uuid.UUID,
    query: str,
    *,
    business_ids: list[uuid.UUID] | None,
    source_ids: list[uuid.UUID] | None,
    fact_business_ids: list[uuid.UUID] | None = None,
    embedder: EmbeddingProvider | None = None,
) -> SearchResult:
    embedder = embedder or HashingEmbedder()
    query_tokens = tokens(query)
    query_terms = {_stem(t) for t in query_tokens}
    if not query_terms:
        return SearchResult(
            status="ABSTAINED", reason="INSUFFICIENT_EVIDENCE", answer=None, evidence=[]
        )
    params: dict[str, Any] = {
        "tenant_id": tenant_id,
        "qvec": str(embedder.embed([query])[0]),
        "tsq": " | ".join(sorted(set(query_tokens))),
        "business_ids": business_ids,
        "source_ids": source_ids,
    }
    rows = db.execute(_SQL, params).all()
    documents = [
        Evidence(
            kind="document",
            source_id=r.source_id,
            title=r.title,
            version=r.source_version,
            chunk_no=r.chunk_no,
            page=r.page,
            text=r.text,
            score=round(float(r.score), 4),
            suspicious=r.suspicious,
        )
        for r in rows
        if float(r.score) >= MIN_SCORE and _coverage(query_terms, r.text) >= MIN_COVERAGE
    ][:MAX_EVIDENCE]

    facts: list[Evidence] = []
    asks_price = bool(set(query_tokens) & _PRICE_WORDS) or "much" in query.lower()
    fact_ids = fact_business_ids if fact_business_ids is not None else business_ids
    if asks_price and fact_ids:
        # The product must be named: at least half the query's content words appear in the
        # product name. A question with no content words ("what is the price?") gets all.
        content = query_terms - {_stem(w) for w in _PRICE_WORDS | _GENERIC_PRICE_WORDS}
        facts = [
            f
            for f in _structured_prices(db, tenant_id, fact_ids, date.today())
            if not content
            or len(content & (_terms(f.title) - {"current", "price"})) / len(content)
            >= MIN_COVERAGE
        ]
    evidence = (facts + documents)[:MAX_EVIDENCE]
    if not evidence:
        return SearchResult(
            status="ABSTAINED", reason="INSUFFICIENT_EVIDENCE", answer=None, evidence=[]
        )
    top = evidence[0]
    answer_text = (
        top.text if top.kind == "structured_fact" else _best_sentences(top.text, query_terms)
    )
    return SearchResult(
        status="ANSWERED", reason=None, answer=f"{answer_text} [1]", evidence=evidence
    )
