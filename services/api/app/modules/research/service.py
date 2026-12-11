"""FR-LEAD-004/009 research workflow: run permitted adapters, keep lineage, let people review facts.

A run executes synchronously and records each adapter's outcome. An adapter that fails produces
no facts and withdraws nothing; facts an adapter stops returning after a successful fetch are
marked `withdrawn` (kept for history, never used for scoring).
"""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.crm import service as crm
from app.modules.crm.models import Lead
from app.modules.research import adapters
from app.modules.research.adapters import FactDraft, LeadSnapshot
from app.modules.research.models import ResearchItem, ResearchRun
from app.modules.research.schemas import (
    AdapterResult,
    ResearchItemOut,
    ResearchOut,
    ResearchRunOut,
)
from app.modules.tenants.dependencies import TenantContext

log = structlog.get_logger(__name__)
FRESHNESS = timedelta(days=180)
RUN_HISTORY = 10


def _snapshot(lead: Lead) -> LeadSnapshot:
    company = lead.company
    return LeadSnapshot(
        title=lead.contact.title,
        contact_country=lead.contact.country,
        company_country=company.country if company else None,
        company_domain=company.domain_norm if company else None,
        company_industry=company.industry if company else None,
        notes=lead.contact.notes,
        source_id=str(lead.source_id),
        source_ref=lead.source_ref,
    )


def _apply(
    db: Session,
    ctx: TenantContext,
    lead: Lead,
    run: ResearchRun,
    adapter: adapters.Adapter,
    drafts: list[FactDraft],
    now: datetime,
) -> int:
    """Upsert the adapter's facts; withdraw this adapter's facts it no longer returns."""
    existing = {
        (i.fact_key, i.source_uri): i
        for i in db.scalars(
            select(ResearchItem).where(
                ResearchItem.tenant_id == ctx.tenant_id,
                ResearchItem.lead_id == lead.id,
                ResearchItem.source_class == adapter.source_class,
            )
        )
    }
    returned: set[tuple[str, str]] = set()
    for d in drafts:
        returned.add((d.key, d.source_uri))
        item = existing.get((d.key, d.source_uri))
        if item is None:
            item = ResearchItem(
                tenant_id=ctx.tenant_id,
                lead_id=lead.id,
                fact_key=d.key,
                source_uri=d.source_uri,
                source_class=adapter.source_class,
                status="unverified",
            )
            db.add(item)
        elif item.status != "rejected" and (
            item.value_json != d.value or item.status == "withdrawn"
        ):
            # A person's rejection is never undone by a refresh, even if the value changes.
            item.status = "unverified"
            item.reviewed_by = None
            item.reviewed_at = None
        item.value_json = d.value
        item.excerpt = d.excerpt
        item.provider = adapter.name
        item.adapter_version = adapter.version
        item.observed_at = d.observed_at
        item.retrieved_at = now
        item.expires_at = now + FRESHNESS
        item.confidence = d.confidence
        item.extraction_method = d.extraction_method
        item.rights_basis = d.rights_basis
        item.run_id = run.id
    withdrawn = 0
    for k, item in existing.items():
        if k not in returned and item.status in ("unverified", "verified"):
            item.status = "withdrawn"
            withdrawn += 1
    return withdrawn


def run_research(db: Session, ctx: TenantContext, lead_id: uuid.UUID) -> ResearchRunOut:
    lead = crm.require_lead(db, ctx.tenant_id, lead_id, for_update=True)
    run = ResearchRun(tenant_id=ctx.tenant_id, lead_id=lead.id, requested_by=ctx.user_id)
    db.add(run)
    db.flush()
    snapshot = _snapshot(lead)
    now = datetime.now(UTC)
    results: list[AdapterResult] = []
    for adapter in adapters.ADAPTERS:
        try:
            fetched = adapter.fetch(snapshot)
        except Exception:
            log.warning("research.adapter_failed", adapter=adapter.name, exc_info=True)
            results.append(
                AdapterResult(
                    name=adapter.name,
                    version=adapter.version,
                    status="failed",
                    facts=0,
                    dropped=0,
                    withdrawn=0,
                    error_code="ADAPTER_FAILED",
                )
            )
            continue
        withdrawn = _apply(db, ctx, lead, run, adapter, fetched.drafts, now)
        results.append(
            AdapterResult(
                name=adapter.name,
                version=adapter.version,
                status="completed",
                facts=len(fetched.drafts),
                dropped=fetched.dropped,
                withdrawn=withdrawn,
                error_code=None,
            )
        )
    ok = [r for r in results if r.status == "completed"]
    run.status = "completed" if len(ok) == len(results) else ("partial" if ok else "failed")
    run.adapters_json = [r.model_dump() for r in results]
    run.finished_at = datetime.now(UTC)
    facts = sum(r.facts for r in ok)
    if ok and lead.stage.code == "new":
        crm.move_stage(db, ctx.tenant_id, lead, "researched", ctx.user_id)
    crm.record_activity(
        db,
        ctx.tenant_id,
        "lead",
        lead.id,
        "lead.researched",
        ctx.user_id,
        f"Research {run.status}: {facts} facts from {len(ok)} of {len(results)} sources",
        ref_id=run.id,
        details={"run_id": str(run.id), "status": run.status},
    )
    db.flush()
    return _run_out(run)


def _run_out(run: ResearchRun) -> ResearchRunOut:
    return ResearchRunOut(
        id=run.id,
        status=run.status,
        adapters=[AdapterResult(**a) for a in run.adapters_json],
        requested_by=run.requested_by,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def item_out(i: ResearchItem) -> ResearchItemOut:
    return ResearchItemOut(
        id=i.id,
        run_id=i.run_id,
        fact_key=i.fact_key,
        value=i.value_json,
        excerpt=i.excerpt,
        source_class=i.source_class,
        provider=i.provider,
        adapter_version=i.adapter_version,
        source_uri=i.source_uri,
        observed_at=i.observed_at,
        retrieved_at=i.retrieved_at,
        expires_at=i.expires_at,
        confidence=float(i.confidence),
        extraction_method=i.extraction_method,
        rights_basis=i.rights_basis,
        status=i.status,
        reviewed_by=i.reviewed_by,
        reviewed_at=i.reviewed_at,
        simulated=i.source_class == "synthetic_web",
    )


def lead_items(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> list[ResearchItem]:
    return list(
        db.scalars(
            select(ResearchItem)
            .where(ResearchItem.tenant_id == tenant_id, ResearchItem.lead_id == lead_id)
            .order_by(ResearchItem.fact_key, ResearchItem.retrieved_at.desc(), ResearchItem.id)
        )
    )


def get_research(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> ResearchOut:
    crm.require_lead(db, tenant_id, lead_id)
    runs = db.scalars(
        select(ResearchRun)
        .where(ResearchRun.tenant_id == tenant_id, ResearchRun.lead_id == lead_id)
        .order_by(ResearchRun.started_at.desc(), ResearchRun.id)
        .limit(RUN_HISTORY)
    )
    return ResearchOut(
        runs=[_run_out(r) for r in runs],
        items=[item_out(i) for i in lead_items(db, tenant_id, lead_id)],
    )


def review_item(
    db: Session, ctx: TenantContext, lead_id: uuid.UUID, item_id: uuid.UUID, status: str
) -> ResearchItemOut:
    # Lock the lead so a review cannot interleave with a research run or a scoring.
    crm.require_lead(db, ctx.tenant_id, lead_id, for_update=True)
    item = db.scalar(
        select(ResearchItem)
        .where(
            ResearchItem.id == item_id,
            ResearchItem.tenant_id == ctx.tenant_id,
            ResearchItem.lead_id == lead_id,
        )
        .with_for_update()
    )
    if item is None:
        raise not_found()
    if item.status != status:
        previous = item.status
        item.status = status
        item.reviewed_by = ctx.user_id
        item.reviewed_at = func.now()
        crm.record_activity(
            db,
            ctx.tenant_id,
            "lead",
            lead_id,
            f"research.fact_{status}",
            ctx.user_id,
            f"Research fact {item.fact_key} marked {status}",
            ref_id=item.id,
            details={"from": previous, "to": status, "fact_key": item.fact_key},
        )
        db.flush()
        db.refresh(item)
    return item_out(item)
