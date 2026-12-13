"""Record usage exactly once per logical action (NFR-COST-001)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.demos.invites import iso
from app.modules.usage import rates
from app.modules.usage.models import UsageEvent


def record(
    db: Session,
    tenant_id: uuid.UUID,
    feature: str,
    provider: str,
    mode: str,
    unit: str,
    quantity: int,
    idempotency_key: str,
    source_ref: str | None = None,
    metadata: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> UsageEvent:
    """Insert the event, or return the one already recorded under this key."""
    cost, charge = rates.price(feature, quantity)
    at = now or datetime.now(UTC)
    db.execute(
        insert(UsageEvent)
        .values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            period=at.astimezone(UTC).strftime("%Y-%m"),
            feature=feature,
            provider=provider,
            mode=mode,
            unit=unit,
            quantity=quantity,
            rate_card_version=rates.RATE_CARD_VERSION,
            estimated_cost_minor=cost,
            customer_charge_minor=charge,
            currency=rates.CURRENCY,
            source_ref=source_ref,
            idempotency_key=idempotency_key,
            occurred_at=at,
            metadata_redacted=metadata or {},
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "idempotency_key"])
    )
    row = db.scalar(
        select(UsageEvent).where(
            UsageEvent.tenant_id == tenant_id, UsageEvent.idempotency_key == idempotency_key
        )
    )
    assert row is not None
    return row


def events(
    db: Session,
    tenant_id: uuid.UUID,
    feature: str | None = None,
    source_ref: str | None = None,
    limit: int = 200,
) -> list[UsageEvent]:
    q = select(UsageEvent).where(UsageEvent.tenant_id == tenant_id)
    if feature:
        q = q.where(UsageEvent.feature == feature)
    if source_ref:
        q = q.where(UsageEvent.source_ref == source_ref)
    q = q.order_by(UsageEvent.occurred_at.desc(), UsageEvent.id).limit(max(1, min(limit, 500)))
    return list(db.scalars(q))


def out(e: UsageEvent) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "period": e.period,
        "feature": e.feature,
        "provider": e.provider,
        "mode": e.mode,
        "unit": e.unit,
        "quantity": e.quantity,
        "rate_card_version": e.rate_card_version,
        "estimated_cost_minor": e.estimated_cost_minor,
        "customer_charge_minor": e.customer_charge_minor,
        "currency": e.currency,
        "source_ref": e.source_ref,
        "status": e.status,
        "occurred_at": iso(e.occurred_at),
    }


COST_BASIS = "prototype rate card estimate, not invoice-reconciled"


def month_start(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month(at: datetime) -> datetime:
    start = month_start(at)
    return (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )


def summary(db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    """Usage in [start, end) grouped by feature, provider and mode (FR-AN-002)."""
    q = (
        select(
            UsageEvent.feature,
            UsageEvent.unit,
            UsageEvent.provider,
            UsageEvent.mode,
            func.sum(UsageEvent.quantity),
            func.sum(UsageEvent.estimated_cost_minor),
            func.sum(UsageEvent.customer_charge_minor),
        )
        .where(
            UsageEvent.tenant_id == tenant_id,
            UsageEvent.occurred_at >= start,
            UsageEvent.occurred_at < end,
        )
        .group_by(UsageEvent.feature, UsageEvent.unit, UsageEvent.provider, UsageEvent.mode)
        .order_by(UsageEvent.feature, UsageEvent.provider)
    )
    rows = [
        {
            "feature": f,
            "unit": u,
            "provider": p,
            "mode": m,
            "quantity": int(qty),
            "estimated_cost_minor": int(cost),
            "customer_charge_minor": int(charge),
        }
        for f, u, p, m, qty, cost, charge in db.execute(q)
    ]
    return {
        "period": {"from": iso(start), "to": iso(end), "timezone": "UTC"},
        "currency": rates.CURRENCY,
        "rate_card_version": rates.RATE_CARD_VERSION,
        "rows": rows,
        "totals": {
            "estimated_cost_minor": sum(r["estimated_cost_minor"] for r in rows),
            "customer_charge_minor": sum(r["customer_charge_minor"] for r in rows),
        },
        "cost_basis": COST_BASIS,
        "computed_at": iso(datetime.now(UTC)),
    }


def rate_card() -> dict[str, Any]:
    return {
        "version": rates.RATE_CARD_VERSION,
        "currency": rates.CURRENCY,
        "rates": [
            {"feature": f, "unit": u, "cost_minor": c, "charge_minor": ch}
            for f, (u, c, ch) in rates.RATES.items()
        ],
    }
