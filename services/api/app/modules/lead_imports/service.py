"""FR-LEAD-001/002/006: import pipeline — upload → mapping → dry-run → review → commit/rollback.

Dry-run and commit share `_evaluate`, so the preview is exactly what commit would do against the
data at that moment; commit re-evaluates under a row lock on the import.
"""

import hashlib
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.crm import normalize
from app.modules.crm import service as crm
from app.modules.crm.models import Activity, Company, Contact, Lead, LeadSource
from app.modules.knowledge.validation import sanitize_filename
from app.modules.lead_imports.models import LeadImport, LeadImportRow
from app.modules.lead_imports.parsing import FIELDS, parse_csv, suggest_mapping
from app.modules.lead_imports.schemas import ImportOut, RowOut
from app.modules.lead_imports.validation import validate_row
from app.modules.tenants.dependencies import TenantContext

SUMMARY_KEYS = ("new", "invalid", "duplicate_existing", "duplicate_in_file", "review")


def _conflict(code: str, message: str) -> AppError:
    return AppError(code, message, 409)


# --- read models ------------------------------------------------------------------------------


def to_out(db: Session, imp: LeadImport) -> ImportOut:
    sample = db.scalars(
        select(LeadImportRow.raw)
        .where(LeadImportRow.import_id == imp.id)
        .order_by(LeadImportRow.row_no)
        .limit(5)
    )
    return ImportOut(
        id=imp.id,
        status=imp.status,
        filename=imp.filename,
        business_id=imp.business_id,
        row_count=imp.row_count,
        headers=imp.headers,
        mapping=imp.mapping,
        suggested_mapping=imp.suggested_mapping,
        warnings=imp.warnings,
        summary=imp.summary,
        sample_rows=list(sample),
        source_id=imp.source_id,
        created_at=imp.created_at,
        committed_at=imp.committed_at,
    )


def require_import(
    db: Session, tenant_id: uuid.UUID, import_id: uuid.UUID, for_update: bool = False
) -> LeadImport:
    stmt = select(LeadImport).where(LeadImport.id == import_id, LeadImport.tenant_id == tenant_id)
    if for_update:
        stmt = stmt.with_for_update()
    imp = db.scalar(stmt)
    if imp is None:
        raise not_found()
    return imp


def get_import(db: Session, tenant_id: uuid.UUID, import_id: uuid.UUID) -> ImportOut:
    return to_out(db, require_import(db, tenant_id, import_id))


def list_imports(db: Session, tenant_id: uuid.UUID) -> list[ImportOut]:
    rows = db.scalars(
        select(LeadImport)
        .where(LeadImport.tenant_id == tenant_id)
        .order_by(LeadImport.created_at.desc())
        .limit(50)
    )
    return [to_out(db, imp) for imp in rows]


def list_rows(
    db: Session,
    tenant_id: uuid.UUID,
    import_id: uuid.UUID,
    outcome: str | None,
    limit: int,
    offset: int,
) -> list[RowOut]:
    require_import(db, tenant_id, import_id)
    stmt = select(LeadImportRow).where(
        LeadImportRow.import_id == import_id, LeadImportRow.tenant_id == tenant_id
    )
    if outcome:
        stmt = stmt.where(LeadImportRow.outcome == outcome)
    rows = db.scalars(stmt.order_by(LeadImportRow.row_no).limit(limit).offset(offset))
    return [
        RowOut(
            row_no=r.row_no,
            outcome=r.outcome,
            raw=r.raw,
            values=r.values,
            errors=r.errors,
            match=r.match,
            decision=r.decision,
            formula_like=r.formula_like,
            result=r.result,
            lead_id=r.created_lead_id,
        )
        for r in rows
    ]


# --- upload -----------------------------------------------------------------------------------


def create_import(
    db: Session,
    ctx: TenantContext,
    data: bytes,
    filename: str,
    business_id: uuid.UUID | None,
) -> ImportOut:
    crm.require_business(db, ctx.tenant_id, business_id)
    parsed = parse_csv(data)
    sha = hashlib.sha256(data).hexdigest()
    warnings: list[dict[str, str]] = []
    previous = db.scalar(
        select(LeadImport.committed_at)
        .where(
            LeadImport.tenant_id == ctx.tenant_id,
            LeadImport.sha256 == sha,
            LeadImport.status == "committed",
        )
        .order_by(LeadImport.committed_at.desc())
        .limit(1)
    )
    if previous is not None:
        warnings.append(
            {
                "code": "SAME_FILE_ALREADY_IMPORTED",
                "message": f"This exact file was already imported on {previous:%d %b %Y}. "
                "Its rows will show as duplicates.",
            }
        )
    imp = LeadImport(
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        filename=sanitize_filename(filename or "leads.csv"),
        sha256=sha,
        size_bytes=len(data),
        delimiter=parsed.delimiter,
        headers=parsed.headers,
        row_count=len(parsed.rows),
        suggested_mapping=suggest_mapping(parsed.headers),
        warnings=warnings,
        summary={"total": len(parsed.rows)},
        created_by=ctx.user_id,
    )
    db.add(imp)
    db.flush()
    db.execute(
        insert(LeadImportRow),
        [
            {"tenant_id": ctx.tenant_id, "import_id": imp.id, "row_no": n, "raw": raw}
            for n, raw in parsed.rows
        ],
    )
    return to_out(db, imp)


# --- mapping and evaluation -------------------------------------------------------------------


def _validate_mapping(mapping: dict[str, str], headers: list[str]) -> None:
    problems: list[dict[str, str]] = []
    for field, header in mapping.items():
        if field not in FIELDS:
            problems.append({"code": "UNKNOWN_FIELD", "field": field, "message": "Unknown field."})
        elif header not in headers:
            problems.append(
                {"code": "UNKNOWN_COLUMN", "field": field, "message": f"No column '{header}'."}
            )
    used = [h for h in mapping.values()]
    for header in {h for h in used if used.count(h) > 1}:
        problems.append(
            {"code": "COLUMN_REUSED", "field": header, "message": "A column can map to one field."}
        )
    if "full_name" not in mapping and "first_name" not in mapping:
        problems.append(
            {"code": "NAME_UNMAPPED", "field": "full_name", "message": "Map the name column."}
        )
    if problems:
        raise AppError("MAPPING_INVALID", "The column mapping needs attention.", 422, problems)


def _summary(rows: Sequence[LeadImportRow]) -> dict[str, int]:
    out = {
        "total": len(rows),
        **{k: 0 for k in SUMMARY_KEYS},
        "review_undecided": 0,
        "review_create": 0,
    }
    for r in rows:
        out[r.outcome] = out.get(r.outcome, 0) + 1
        if r.outcome == "review" and r.decision is None:
            out["review_undecided"] += 1
        if r.outcome == "review" and r.decision == "create":
            out["review_create"] += 1
    return out


def _same_company(
    domain: str | None, ckey: str | None, other_domain: str | None, other_key: str | None
) -> bool:
    """Conservative candidate signal: same company by exact domain or normalised name."""
    return bool((domain and domain == other_domain) or (ckey and ckey == other_key))


def _evaluate(db: Session, imp: LeadImport) -> list[LeadImportRow]:
    """Validate and classify every row against the tenant's current data (FR-LEAD-006)."""
    rows = list(
        db.scalars(
            select(LeadImportRow)
            .where(LeadImportRow.import_id == imp.id)
            .order_by(LeadImportRow.row_no)
        )
    )
    region = crm.tenant_region(db, imp.tenant_id)
    checks = {r.row_no: validate_row(r.raw, imp.mapping, region) for r in rows}
    valid = [checks[r.row_no].values for r in rows if not checks[r.row_no].errors]
    emails = {v["email"] for v in valid if v.get("email")}
    phones = {v["phone"] for v in valid if v.get("phone")}
    keys = {normalize.name_key(v["full_name"]) for v in valid}

    def contacts_where(*cond: Any) -> list[Contact]:
        return list(
            db.scalars(select(Contact).where(Contact.tenant_id == imp.tenant_id, *cond)).unique()
        )

    by_email = (
        {c.email_norm: c for c in contacts_where(Contact.email_norm.in_(emails))} if emails else {}
    )
    by_phone = (
        {c.phone_e164: c for c in contacts_where(Contact.phone_e164.in_(phones))} if phones else {}
    )
    by_name: dict[str, list[Contact]] = {}
    for c in contacts_where(Contact.name_key.in_(keys)) if keys else []:
        by_name.setdefault(c.name_key, []).append(c)
    known = {c.id for c in [*by_email.values(), *by_phone.values(), *sum(by_name.values(), [])]}
    lead_of = (
        dict(
            db.execute(
                select(Lead.contact_id, Lead.id).where(
                    Lead.tenant_id == imp.tenant_id, Lead.contact_id.in_(known)
                )
            ).all()
        )
        if known
        else {}
    )

    def existing(c: Contact, **extra: str) -> dict[str, Any]:
        lead = lead_of.get(c.id)
        return {**extra, "lead_id": str(lead) if lead else None, "contact_id": str(c.id)}

    seen_email: dict[str, int] = {}
    seen_phone: dict[str, int] = {}
    seen_name: dict[str, list[tuple[int, str | None, str | None]]] = {}
    for row in rows:
        check = checks[row.row_no]
        row.values, row.errors, row.formula_like = check.values, check.errors, check.formula_like
        previous_outcome, previous_match, row.match = row.outcome, row.match, None
        v = check.values
        email, phone = v.get("email"), v.get("phone")
        if check.errors:
            row.outcome = "invalid"
        elif email and email in by_email:
            row.outcome, row.match = "duplicate_existing", existing(by_email[email], field="email")
        elif phone and phone in by_phone:
            row.outcome, row.match = "duplicate_existing", existing(by_phone[phone], field="phone")
        elif email and email in seen_email:
            row.outcome = "duplicate_in_file"
            row.match = {"field": "email", "row_no": seen_email[email]}
        elif phone and phone in seen_phone:
            row.outcome = "duplicate_in_file"
            row.match = {"field": "phone", "row_no": seen_phone[phone]}
        else:
            key = normalize.name_key(v["full_name"])
            domain = v.get("company_domain")
            ckey = normalize.company_key(v["company_name"]) if v.get("company_name") else None

            candidate = next(
                (
                    c
                    for c in by_name.get(key, [])
                    if c.company
                    and _same_company(domain, ckey, c.company.domain_norm, c.company.name_key)
                ),
                None,
            )
            earlier = next(
                (n for n, d, k in seen_name.get(key, []) if _same_company(domain, ckey, d, k)),
                None,
            )
            if candidate is not None:
                row.outcome = "review"
                row.match = existing(candidate, reason="SAME_NAME_AND_COMPANY")
            elif earlier is not None:
                row.outcome = "review"
                row.match = {"reason": "SAME_NAME_AND_COMPANY", "row_no": earlier}
            else:
                row.outcome = "new"
            if email:
                seen_email[email] = row.row_no
            if phone:
                seen_phone[phone] = row.row_no
            seen_name.setdefault(key, []).append((row.row_no, domain, ckey))
        # A decision stands only for the candidate the person actually saw.
        if row.outcome != "review" or previous_outcome != "review" or row.match != previous_match:
            row.decision = None
    imp.summary = _summary(rows)
    db.flush()
    return rows


def _require_editable(imp: LeadImport) -> None:
    if imp.status not in ("uploaded", "previewed"):
        raise _conflict("IMPORT_NOT_EDITABLE", f"This import is {imp.status.replace('_', ' ')}.")


def set_mapping(
    db: Session, ctx: TenantContext, import_id: uuid.UUID, mapping: dict[str, str]
) -> ImportOut:
    imp = require_import(db, ctx.tenant_id, import_id, for_update=True)
    _require_editable(imp)
    _validate_mapping(mapping, imp.headers)
    imp.mapping = mapping
    _evaluate(db, imp)
    imp.status = "previewed"
    db.flush()
    return to_out(db, imp)


def decide_row(
    db: Session, ctx: TenantContext, import_id: uuid.UUID, row_no: int, decision: str
) -> RowOut:
    imp = require_import(db, ctx.tenant_id, import_id, for_update=True)
    if imp.status != "previewed":
        raise _conflict("IMPORT_NOT_EDITABLE", "Preview the import first.")
    row = db.scalar(
        select(LeadImportRow).where(
            LeadImportRow.import_id == imp.id, LeadImportRow.row_no == row_no
        )
    )
    if row is None:
        raise not_found()
    if row.outcome != "review":
        raise _conflict("ROW_NOT_REVIEWABLE", "Only possible duplicates need a decision.")
    row.decision = decision
    db.flush()
    imp.summary = _summary(
        list(db.scalars(select(LeadImportRow).where(LeadImportRow.import_id == imp.id)))
    )
    return RowOut(
        row_no=row.row_no,
        outcome=row.outcome,
        raw=row.raw,
        values=row.values,
        errors=row.errors,
        match=row.match,
        decision=row.decision,
        formula_like=row.formula_like,
        result=row.result,
        lead_id=row.created_lead_id,
    )


def decide_all(db: Session, ctx: TenantContext, import_id: uuid.UUID, decision: str) -> ImportOut:
    """Apply one decision to every possible duplicate that has no decision yet."""
    imp = require_import(db, ctx.tenant_id, import_id, for_update=True)
    if imp.status != "previewed":
        raise _conflict("IMPORT_NOT_EDITABLE", "Preview the import first.")
    rows = list(db.scalars(select(LeadImportRow).where(LeadImportRow.import_id == imp.id)))
    for row in rows:
        if row.outcome == "review" and row.decision is None:
            row.decision = decision
    imp.summary = _summary(rows)
    db.flush()
    return to_out(db, imp)


# --- commit / rollback / cancel ------------------------------------------------------------------


def commit(db: Session, ctx: TenantContext, import_id: uuid.UUID) -> ImportOut:
    imp = require_import(db, ctx.tenant_id, import_id, for_update=True)
    if imp.status == "committed":
        return to_out(db, imp)  # idempotent: a retry or double click creates nothing
    if imp.status != "previewed":
        raise _conflict("IMPORT_NOT_READY", f"This import is {imp.status.replace('_', ' ')}.")
    rows = _evaluate(db, imp)
    if imp.summary["review_undecided"]:
        db.commit()  # keep the refreshed preview so the person sees what needs a decision
        raise _conflict("IMPORT_NEEDS_REVIEW", "Decide on every possible duplicate first.")
    tenant_id = imp.tenant_id
    source = LeadSource(
        tenant_id=tenant_id,
        source_type="csv_import",
        provider="csv",
        provenance_json={
            "import_id": str(imp.id),
            "filename": imp.filename,
            "sha256": imp.sha256,
            "row_count": imp.row_count,
            "mapping": imp.mapping,
            "uploaded_by": str(imp.created_by) if imp.created_by else None,
            "committed_by": str(ctx.user_id),
        },
    )
    db.add(source)
    db.flush()
    stage_id = crm.stage_by_code(db, tenant_id, "new").id
    try:
        created = _create_records(db, ctx, imp, rows, source.id, stage_id)
    except IntegrityError:
        # Another request saved a matching contact/company after our check. Nothing from this
        # commit is kept (the transaction rolls back); committing again re-checks and succeeds.
        raise _conflict(
            "IMPORT_DATA_CHANGED",
            "Some of these contacts were saved by someone else just now. Import again to re-check.",
        ) from None
    imp.summary = {
        **imp.summary,
        "created": created,
        "skipped": sum(1 for r in rows if r.result == "skipped"),
    }
    imp.status = "committed"
    imp.committed_at = datetime.now(UTC)
    imp.committed_by = ctx.user_id
    imp.source_id = source.id
    crm.record_activity(
        db,
        tenant_id,
        "lead_import",
        imp.id,
        "import.committed",
        ctx.user_id,
        f"Imported {created} leads from {imp.filename}",
        details=imp.summary,
    )
    db.flush()
    return to_out(db, imp)


def _create_records(
    db: Session,
    ctx: TenantContext,
    imp: LeadImport,
    rows: list[LeadImportRow],
    source_id: uuid.UUID,
    stage_id: uuid.UUID,
) -> int:
    tenant_id = imp.tenant_id
    created = 0
    for row in rows:
        take = row.outcome == "new" or (row.outcome == "review" and row.decision == "create")
        if not take:
            row.result = None if row.outcome == "invalid" else "skipped"
            continue
        v = row.values
        company, company_created = crm.get_or_create_company(
            db, tenant_id, v.get("company_name"), v.get("company_domain"), v.get("country")
        )
        contact = Contact(
            tenant_id=tenant_id,
            company_id=company.id if company else None,
            full_name=v["full_name"],
            name_key=normalize.name_key(v["full_name"]),
            email_norm=v.get("email"),
            phone_e164=v.get("phone"),
            title=v.get("title"),
            country=v.get("country"),
            notes=v.get("notes"),
        )
        db.add(contact)
        db.flush()
        lead = Lead(
            tenant_id=tenant_id,
            business_id=imp.business_id,
            company_id=contact.company_id,
            contact_id=contact.id,
            source_id=source_id,
            source_ref=f"row {row.row_no}",
            stage_id=stage_id,
            owner_id=ctx.user_id,
            jurisdiction=v.get("country"),
        )
        db.add(lead)
        db.flush()
        crm.record_activity(
            db,
            tenant_id,
            "lead",
            lead.id,
            "lead.imported",
            ctx.user_id,
            f"Imported from {imp.filename}, row {row.row_no}",
            ref_id=imp.id,
            details={"import_id": str(imp.id), "row_no": row.row_no},
        )
        row.result = "created"
        row.created_lead_id, row.created_contact_id = lead.id, contact.id
        row.created_company_id = company.id if company and company_created else None
        created += 1
    db.flush()
    return created


def rollback(db: Session, ctx: TenantContext, import_id: uuid.UUID) -> ImportOut:
    imp = require_import(db, ctx.tenant_id, import_id, for_update=True)
    if imp.status != "committed":
        raise _conflict("IMPORT_NOT_COMMITTED", "Only a committed import can be rolled back.")
    tenant_id = imp.tenant_id
    rows = list(
        db.scalars(
            select(LeadImportRow).where(
                LeadImportRow.import_id == imp.id, LeadImportRow.created_lead_id.is_not(None)
            )
        )
    )
    removed = kept = 0
    for row in rows:
        lead = db.scalar(
            select(Lead)
            .where(Lead.id == row.created_lead_id, Lead.tenant_id == tenant_id)
            .with_for_update(of=Lead)
        )
        if lead is None:
            continue
        touched = db.scalar(
            select(func.count())
            .select_from(Activity)
            .where(
                Activity.tenant_id == tenant_id,
                Activity.entity_type == "lead",
                Activity.entity_id == lead.id,
                Activity.activity_type != "lead.imported",
            )
        )
        if lead.stage.code != "new" or touched:
            kept += 1
            continue
        db.execute(delete(Lead).where(Lead.id == lead.id))
        row.result = "rolled_back"
        removed += 1
    db.flush()
    contact_ids = [r.created_contact_id for r in rows if r.created_contact_id]
    if contact_ids:
        db.execute(
            delete(Contact).where(
                Contact.tenant_id == tenant_id,
                Contact.id.in_(contact_ids),
                ~select(Lead.id).where(Lead.contact_id == Contact.id).exists(),
            )
        )
    company_ids = [r.created_company_id for r in rows if r.created_company_id]
    if company_ids:
        db.execute(
            delete(Company).where(
                Company.tenant_id == tenant_id,
                Company.id.in_(company_ids),
                ~select(Contact.id).where(Contact.company_id == Company.id).exists(),
                ~select(Lead.id).where(Lead.company_id == Company.id).exists(),
            )
        )
    imp.summary = {**imp.summary, "rolled_back": removed, "kept": kept}
    imp.status = "rolled_back"
    crm.record_activity(
        db,
        tenant_id,
        "lead_import",
        imp.id,
        "import.rolled_back",
        ctx.user_id,
        f"Rolled back {removed} leads; kept {kept} that were already worked on",
        details={"rolled_back": removed, "kept": kept},
    )
    db.flush()
    return to_out(db, imp)


def cancel(db: Session, ctx: TenantContext, import_id: uuid.UUID) -> ImportOut:
    imp = require_import(db, ctx.tenant_id, import_id, for_update=True)
    _require_editable(imp)
    imp.status = "cancelled"
    db.flush()
    return to_out(db, imp)
