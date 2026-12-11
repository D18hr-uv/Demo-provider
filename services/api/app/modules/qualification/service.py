"""FR-BIZ-003, FR-LEAD-008/009: ICP versions, scoring and overrides (tenant scoped)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.businesses.models import BusinessProfile
from app.modules.crm import service as crm
from app.modules.crm.models import Lead
from app.modules.qualification import engine
from app.modules.qualification.engine import Criterion, Fact
from app.modules.qualification.models import IcpProfile, LeadScore, ScoreOverride
from app.modules.qualification.rules import IcpRules, IcpSave, check_rules
from app.modules.qualification.schemas import IcpOut, OverrideIn, OverrideOut, ScoreOut
from app.modules.research import service as research
from app.modules.tenants.dependencies import TenantContext

# --- ICP versions --------------------------------------------------------------------------------


def _require_business(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, lock: bool = False
) -> BusinessProfile:
    stmt = select(BusinessProfile).where(
        BusinessProfile.id == business_id, BusinessProfile.tenant_id == tenant_id
    )
    if lock:
        stmt = stmt.with_for_update()
    business = db.scalar(stmt)
    if business is None:
        raise not_found()
    return business


def rules_of(icp: IcpProfile) -> IcpRules:
    return IcpRules.model_validate({**icp.rules_json, "weights": icp.score_weights_json})


def icp_out(icp: IcpProfile) -> IcpOut:
    return IcpOut(
        id=icp.id,
        business_id=icp.business_id,
        name=icp.name,
        version=icp.version,
        status=icp.status,
        rules=rules_of(icp).model_dump(mode="json"),
        created_by=icp.created_by,
        created_at=icp.created_at,
    )


def active_icp(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> IcpProfile | None:
    return db.scalar(
        select(IcpProfile).where(
            IcpProfile.tenant_id == tenant_id,
            IcpProfile.business_id == business_id,
            IcpProfile.status == "active",
        )
    )


def get_icp(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> IcpOut | None:
    _require_business(db, tenant_id, business_id)
    icp = active_icp(db, tenant_id, business_id)
    return icp_out(icp) if icp else None


def list_versions(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> list[IcpOut]:
    _require_business(db, tenant_id, business_id)
    rows = db.scalars(
        select(IcpProfile)
        .where(IcpProfile.tenant_id == tenant_id, IcpProfile.business_id == business_id)
        .order_by(IcpProfile.version.desc())
    )
    return [icp_out(r) for r in rows]


def save_icp(db: Session, ctx: TenantContext, business_id: uuid.UUID, body: IcpSave) -> IcpOut:
    """Every save is a new immutable version that becomes active (FR-LEAD-009 rule version)."""
    check_rules(body)
    _require_business(db, ctx.tenant_id, business_id, lock=True)
    latest = db.scalar(
        select(func.max(IcpProfile.version)).where(
            IcpProfile.tenant_id == ctx.tenant_id, IcpProfile.business_id == business_id
        )
    )
    db.execute(
        update(IcpProfile)
        .where(
            IcpProfile.tenant_id == ctx.tenant_id,
            IcpProfile.business_id == business_id,
            IcpProfile.status == "active",
        )
        .values(status="archived")
    )
    data = body.model_dump(mode="json", exclude={"name", "weights"})
    icp = IcpProfile(
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        name=body.name,
        version=(latest or 0) + 1,
        status="active",
        rules_json=data,
        score_weights_json=body.weights.model_dump(),
        created_by=ctx.user_id,
    )
    db.add(icp)
    db.flush()
    db.refresh(icp)
    return icp_out(icp)


# --- scoring -------------------------------------------------------------------------------------

RESULT_LABELS: dict[str, str] = {
    "qualified": "Qualified",
    "needs_research": "Needs research",
    "not_qualified": "Not qualified",
    "excluded": "Excluded",
}


def today() -> date:
    """The as-of date for a new score (UTC). Tests pin it so time-window rules stay repeatable."""
    return datetime.now(UTC).date()


def _facts(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> list[Fact]:
    return [
        Fact(
            item_id=str(i.id),
            key=i.fact_key,
            value=i.value_json,
            confidence=i.confidence,
            status=i.status,
            observed_at=i.observed_at,
            expires_at=i.expires_at,
            source_uri=i.source_uri,
            excerpt=i.excerpt,
            retrieved_at=i.retrieved_at,
        )
        for i in research.lead_items(db, tenant_id, lead_id)
    ]


def _icp_for(db: Session, tenant_id: uuid.UUID, lead: Lead) -> IcpProfile:
    icp: IcpProfile | None = None
    if lead.business_id is not None:
        icp = active_icp(db, tenant_id, lead.business_id)
    else:
        actives = list(
            db.scalars(
                select(IcpProfile)
                .where(IcpProfile.tenant_id == tenant_id, IcpProfile.status == "active")
                .limit(2)
            )
        )
        icp = actives[0] if len(actives) == 1 else None
    if icp is None:
        raise AppError(
            "ICP_NOT_CONFIGURED",
            "Set up an ideal customer profile for this lead's business before qualifying.",
            422,
        )
    return icp


def _criterion_json(c: Criterion) -> dict[str, Any]:
    return {
        "code": c.code,
        "label": c.label,
        "weight": c.weight,
        "sub_score": float(c.sub_score),
        "points": float(c.points),
        "status": c.status,
        "explanation": c.explanation,
        "evidence": [{**e, "confidence": float(e["confidence"])} for e in c.evidence],
        "missing_weight": float(c.missing_weight.quantize(Decimal("0.01"))),
    }


def _overrides(
    db: Session, tenant_id: uuid.UUID, score_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[ScoreOverride]]:
    grouped: dict[uuid.UUID, list[ScoreOverride]] = {}
    if not score_ids:
        return grouped
    for o in db.scalars(
        select(ScoreOverride)
        .where(ScoreOverride.tenant_id == tenant_id, ScoreOverride.score_id.in_(score_ids))
        .order_by(ScoreOverride.created_at, ScoreOverride.id)
    ):
        grouped.setdefault(o.score_id, []).append(o)
    return grouped


def score_out(
    s: LeadScore,
    overrides: list[ScoreOverride],
    threshold: int | None,
    evidence_changed: bool = False,
) -> ScoreOut:
    return ScoreOut(
        id=s.id,
        lead_id=s.lead_id,
        score=s.score,
        scale=s.scale,
        confidence=float(s.confidence),
        result=s.result,
        effective_result=overrides[-1].result if overrides else s.result,
        criteria=s.criteria_json,
        missing=s.missing_json,
        reason_codes=s.reason_codes,
        exclusions=s.exclusions_json,
        missing_potential=float(s.missing_potential),
        icp_profile_id=s.icp_profile_id,
        rule_version=s.rule_version,
        qualify_threshold=threshold,
        engine_version=s.engine_version,
        as_of=s.as_of,
        input_hash=s.input_hash,
        evidence_changed=evidence_changed,
        overrides=[
            OverrideOut(
                id=o.id,
                from_result=o.from_result,
                result=o.result,
                reason=o.reason,
                carried_from_score_id=o.carried_from_score_id,
                created_by=o.created_by,
                created_at=o.created_at,
            )
            for o in overrides
        ],
        created_by=s.created_by,
        created_at=s.created_at,
    )


def _thresholds(db: Session, tenant_id: uuid.UUID, icp_ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = db.scalars(
        select(IcpProfile).where(IcpProfile.tenant_id == tenant_id, IcpProfile.id.in_(icp_ids))
    )
    return {r.id: int(r.rules_json.get("qualify_threshold", 0)) for r in rows}


def current_evidence_hash(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> str:
    return engine.evidence_hash(_facts(db, tenant_id, lead_id), today())


def evidence_changed(db: Session, tenant_id: uuid.UUID, s: LeadScore) -> bool:
    """True when the usable evidence differs from what this score was computed from."""
    if s.evidence_hash is None:
        return False
    return current_evidence_hash(db, tenant_id, s.lead_id) != s.evidence_hash


def _out(db: Session, tenant_id: uuid.UUID, s: LeadScore) -> ScoreOut:
    threshold = _thresholds(db, tenant_id, {s.icp_profile_id}).get(s.icp_profile_id)
    return score_out(
        s,
        _overrides(db, tenant_id, [s.id]).get(s.id, []),
        threshold,
        evidence_changed(db, tenant_id, s),
    )


def qualify(db: Session, ctx: TenantContext, lead_id: uuid.UUID) -> tuple[ScoreOut, bool]:
    """Score the lead with its business's active ICP. Returns (score, created).

    The same evidence, ICP version and as-of date give the same input hash; then the latest
    score is returned unchanged instead of appending a duplicate.
    """
    lead = crm.require_lead(db, ctx.tenant_id, lead_id, for_update=True)
    icp = _icp_for(db, ctx.tenant_id, lead)
    result = engine.score(_facts(db, ctx.tenant_id, lead.id), rules_of(icp), icp.version, today())
    if lead.latest_score_id is not None:
        latest = db.get(LeadScore, lead.latest_score_id)
        if (
            latest is not None
            and latest.input_hash == result.input_hash
            and latest.icp_profile_id == icp.id
        ):
            return _out(db, ctx.tenant_id, latest), False
    row = LeadScore(
        tenant_id=ctx.tenant_id,
        lead_id=lead.id,
        icp_profile_id=icp.id,
        rule_version=icp.version,
        engine_version=result.engine_version,
        score=result.score,
        scale=result.scale,
        confidence=result.confidence,
        result=result.result,
        criteria_json=[_criterion_json(c) for c in result.criteria],
        missing_json=result.missing,
        reason_codes=result.reason_codes,
        exclusions_json=result.exclusions,
        missing_potential=result.missing_potential,
        as_of=result.as_of,
        input_hash=result.input_hash,
        evidence_hash=result.evidence_hash,
        created_by=ctx.user_id,
    )
    db.add(row)
    db.flush()
    previous_id = lead.latest_score_id
    previous_effective = lead.qualification
    lead.latest_score_id = row.id
    lead.qualification = row.result
    carried = _carry_override(db, ctx, previous_id, previous_effective, row)
    if carried is not None:
        lead.qualification = carried.result
    if lead.qualification == "qualified" and lead.stage.code in ("new", "researched"):
        crm.move_stage(db, ctx.tenant_id, lead, "qualified", ctx.user_id)
    crm.record_activity(
        db,
        ctx.tenant_id,
        "lead",
        lead.id,
        "lead.qualified",
        ctx.user_id,
        f"Scored {row.score}/{row.scale} — {RESULT_LABELS[row.result]} "
        f"(ICP version {icp.version}, confidence {row.confidence})"
        + (f"; override to {RESULT_LABELS[carried.result]} kept" if carried else ""),
        ref_id=row.id,
        details={
            "score_id": str(row.id),
            "result": row.result,
            "score": row.score,
            "override_kept": carried.result if carried else None,
        },
    )
    db.flush()
    db.refresh(row)
    return _out(db, ctx.tenant_id, row), True


def _carry_override(
    db: Session,
    ctx: TenantContext,
    previous_id: uuid.UUID | None,
    previous_effective: str | None,
    row: LeadScore,
) -> ScoreOverride | None:
    """Keep a person's override when the lead is re-scored, unless the new score agrees with it.

    The carried override is a new append-only row that names the score it came from, so the
    decision stays visible and auditable instead of silently disappearing.
    """
    if previous_id is None:
        return None
    latest = _overrides(db, ctx.tenant_id, [previous_id]).get(previous_id, [])
    if not latest or latest[-1].result != previous_effective or row.result == latest[-1].result:
        return None
    source = latest[-1]
    carried = ScoreOverride(
        tenant_id=ctx.tenant_id,
        score_id=row.id,
        lead_id=row.lead_id,
        from_result=row.result,
        result=source.result,
        reason=source.reason,
        carried_from_score_id=previous_id,
        created_by=source.created_by,
    )
    db.add(carried)
    db.flush()
    return carried


def list_scores(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> list[ScoreOut]:
    crm.require_lead(db, tenant_id, lead_id)
    rows = list(
        db.scalars(
            select(LeadScore)
            .where(LeadScore.tenant_id == tenant_id, LeadScore.lead_id == lead_id)
            .order_by(LeadScore.created_at.desc(), LeadScore.id)
        )
    )
    overrides = _overrides(db, tenant_id, [r.id for r in rows])
    thresholds = _thresholds(db, tenant_id, {r.icp_profile_id for r in rows})
    changed = evidence_changed(db, tenant_id, rows[0]) if rows else False
    return [
        score_out(r, overrides.get(r.id, []), thresholds.get(r.icp_profile_id), n == 0 and changed)
        for n, r in enumerate(rows)
    ]


MIN_REASON = 10


def override(
    db: Session, ctx: TenantContext, lead_id: uuid.UUID, score_id: uuid.UUID, body: OverrideIn
) -> ScoreOut:
    """FR-LEAD-009 human override: recorded with its reason; the computed score is untouched."""
    reason = " ".join(body.reason.split())
    if len(reason) < MIN_REASON:
        raise AppError(
            "REASON_REQUIRED",
            f"Explain the override in at least {MIN_REASON} characters.",
            422,
            [{"code": "REASON_REQUIRED", "field": "reason", "message": "Reason is too short."}],
        )
    lead = crm.require_lead(db, ctx.tenant_id, lead_id, for_update=True)
    score = db.scalar(
        select(LeadScore).where(
            LeadScore.id == score_id,
            LeadScore.tenant_id == ctx.tenant_id,
            LeadScore.lead_id == lead.id,
        )
    )
    if score is None:
        raise not_found()
    if lead.latest_score_id != score.id:
        raise AppError(
            "SCORE_SUPERSEDED",
            "A newer score exists for this lead; review that one instead.",
            409,
        )
    current = lead.qualification or score.result
    if body.result == current:
        raise AppError(
            "OVERRIDE_UNCHANGED",
            f"The lead is already {RESULT_LABELS[current].lower()}.",
            422,
            [{"code": "OVERRIDE_UNCHANGED", "field": "result", "message": "No change."}],
        )
    db.add(
        ScoreOverride(
            tenant_id=ctx.tenant_id,
            score_id=score.id,
            lead_id=lead.id,
            from_result=current,
            result=body.result,
            reason=reason,
            created_by=ctx.user_id,
        )
    )
    lead.qualification = body.result
    if body.result == "qualified" and lead.stage.code in ("new", "researched"):
        crm.move_stage(db, ctx.tenant_id, lead, "qualified", ctx.user_id)
    crm.record_activity(
        db,
        ctx.tenant_id,
        "lead",
        lead.id,
        "lead.score_overridden",
        ctx.user_id,
        f"Qualification overridden: {RESULT_LABELS[current]} → {RESULT_LABELS[body.result]}",
        ref_id=score.id,
        details={"score_id": str(score.id), "from": current, "to": body.result, "reason": reason},
    )
    db.flush()
    return _out(db, ctx.tenant_id, score)
