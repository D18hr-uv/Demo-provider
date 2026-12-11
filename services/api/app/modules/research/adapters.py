"""FR-LEAD-004 permitted research adapters.

Adapters are pure: they read a snapshot of the lead and return fact drafts; they never write to the
database. Stage A ships two:

- `crm_record`: facts the customer supplied with the lead (title, country, company, notes).
- `synthetic_web`: prepared synthetic evidence per company domain from seed_data/research/
  (SIMULATED — no network, no scraping). An unknown domain returns nothing; facts are never
  invented.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from app.modules.research.vocabulary import MAX_TEXT, coerce

RESEARCH_DIR = Path(__file__).resolve().parents[3] / "seed_data" / "research"
MAX_FIXTURE_BYTES = 256 * 1024
_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")


@dataclass(frozen=True)
class LeadSnapshot:
    title: str | None
    contact_country: str | None
    company_country: str | None
    company_domain: str | None
    company_industry: str | None
    notes: str | None
    source_id: str
    source_ref: str | None


@dataclass(frozen=True)
class FactDraft:
    key: str
    value: Any
    source_uri: str
    excerpt: str | None
    observed_at: date | None
    confidence: Decimal
    extraction_method: str
    rights_basis: str


@dataclass
class FetchResult:
    drafts: list[FactDraft] = field(default_factory=list)
    dropped: int = 0


class Adapter(Protocol):
    name: str
    version: str
    source_class: str

    def fetch(self, lead: LeadSnapshot) -> FetchResult: ...


class CrmRecordAdapter:
    name = "crm_record"
    version = "crm-record/1"
    source_class = "crm_record"

    def fetch(self, lead: LeadSnapshot) -> FetchResult:
        uri = f"lead-source:{lead.source_id}#{lead.source_ref or 'manual'}"
        candidates: list[tuple[str, Any, str, str]] = [
            ("job_title", lead.title, "Job title", "0.90"),
            ("country", lead.company_country or lead.contact_country, "Country", "0.90"),
            ("company_domain", lead.company_domain, "Company website", "0.90"),
            ("industry", lead.company_industry, "Industry", "0.90"),
            ("stated_need", (lead.notes or "")[:MAX_TEXT] or None, "Notes", "0.60"),
        ]
        result = FetchResult()
        for key, raw, label, conf in candidates:
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                continue
            try:
                value = coerce(key, raw)
            except ValueError:
                result.dropped += 1
                continue
            result.drafts.append(
                FactDraft(
                    key=key,
                    value=value,
                    source_uri=uri,
                    excerpt=f"{label}: {value}",
                    observed_at=None,
                    confidence=Decimal(conf),
                    extraction_method="crm_field",
                    rights_basis="customer_upload",
                )
            )
        return result


def load_fixture(path: Path) -> tuple[list[FactDraft], int]:
    """Parse one prepared-evidence file; facts with a disallowed key or bad value are dropped."""
    if path.stat().st_size > MAX_FIXTURE_BYTES:
        raise ValueError("research fixture too large")
    doc = json.loads(path.read_text(encoding="utf-8"))
    drafts: list[FactDraft] = []
    seen: set[tuple[str, str]] = set()
    dropped = 0
    for raw in doc.get("facts", []):
        try:
            key = str(raw["key"])
            uri = str(raw["source_uri"])
            if not uri.startswith("https://") or (key, uri) in seen:
                raise ValueError("bad or repeated source")
            confidence = Decimal(str(raw.get("confidence", "0.5"))).quantize(Decimal("0.01"))
            if not Decimal(0) <= confidence <= Decimal(1):
                raise ValueError("confidence out of range")
            observed = raw.get("observed_at")
            excerpt = raw.get("excerpt")
            draft = FactDraft(
                key=key,
                value=coerce(key, raw["value"]),
                source_uri=uri,
                excerpt=str(excerpt)[:MAX_TEXT] if excerpt else None,
                observed_at=date.fromisoformat(observed) if observed else None,
                confidence=confidence,
                extraction_method="structured_fixture",
                rights_basis="synthetic_demo",
            )
        except (KeyError, TypeError, ValueError, ArithmeticError):
            dropped += 1
            continue
        seen.add((key, uri))
        drafts.append(draft)
    return drafts, dropped


class SyntheticWebAdapter:
    name = "synthetic_web"
    version = "synthetic-web/1"
    source_class = "synthetic_web"

    def fetch(self, lead: LeadSnapshot) -> FetchResult:
        domain = lead.company_domain
        if not domain or not _DOMAIN.match(domain):
            return FetchResult()
        path = RESEARCH_DIR / f"{domain}.json"
        if not path.is_file():
            return FetchResult()
        drafts, dropped = load_fixture(path)
        return FetchResult(drafts=drafts, dropped=dropped)


ADAPTERS: list[Adapter] = [CrmRecordAdapter(), SyntheticWebAdapter()]
