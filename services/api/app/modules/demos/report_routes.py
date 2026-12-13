"""P10-06/07 report endpoints."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.envelope import ok
from app.modules.demos import reports
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["demo-reports"])
Reader = Annotated[TenantContext, Depends(require_permission("demo.read"))]
Editor = Annotated[TenantContext, Depends(require_permission("demo.schedule"))]
LeadWriter = Annotated[TenantContext, Depends(require_permission("lead.write"))]
LeadReader = Annotated[TenantContext, Depends(require_permission("lead.read"))]


class ReportEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["interested", "follow_up", "not_qualified", "unknown"] | None = None
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    follow_up_due: datetime | None = None


@router.get("/demo-sessions/{session_id}/report")
def get_report(session_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(reports.out(reports.get(db, ctx.tenant_id, session_id)))


@router.patch("/demo-sessions/{session_id}/report")
def edit_report(session_id: uuid.UUID, body: ReportEdit, ctx: Editor, db: DbDep) -> dict[str, Any]:
    changes = body.model_dump(mode="json", exclude_none=True)
    return ok(reports.out(reports.edit(db, ctx.tenant_id, ctx.user_id, session_id, changes)))


@router.post("/demo-sessions/{session_id}/report/approve-crm")
def approve_crm(session_id: uuid.UUID, ctx: LeadWriter, db: DbDep) -> dict[str, Any]:
    return ok(reports.out(reports.approve_crm(db, ctx.tenant_id, ctx.user_id, session_id)))


@router.get("/leads/{lead_id}/tasks")
def lead_tasks(lead_id: uuid.UUID, ctx: LeadReader, db: DbDep) -> dict[str, Any]:
    return ok(reports.lead_tasks(db, ctx.tenant_id, lead_id))
