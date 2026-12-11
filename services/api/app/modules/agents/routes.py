import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.modules.agents import service
from app.modules.agents.schemas import AgentCreate, AgentUpdate, GrantsReplace
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission
from app.modules.tools.routes import tool_json

router = APIRouter(prefix="/agents", tags=["agents"])
Reader = Annotated[TenantContext, Depends(require_permission("agent.read"))]
Manager = Annotated[TenantContext, Depends(require_permission("agent.manage"))]


@router.post("", status_code=201)
def create_agent(body: AgentCreate, ctx: Manager, db: DbDep) -> dict[str, Any]:
    return ok(service.create_agent(db, ctx.tenant_id, ctx.user_id, body).model_dump(mode="json"))


@router.get("")
def list_agents(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([a.model_dump(mode="json") for a in service.list_agents(db, ctx.tenant_id)])


@router.get("/{agent_id}")
def get_agent(agent_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_agent(db, ctx.tenant_id, agent_id).model_dump(mode="json"))


@router.patch("/{agent_id}")
def update_agent(agent_id: uuid.UUID, body: AgentUpdate, ctx: Manager, db: DbDep) -> dict[str, Any]:
    out = service.update_agent(db, ctx.tenant_id, agent_id, ctx.user_id, body)
    return ok(out.model_dump(mode="json"))


@router.get("/{agent_id}/versions")
def list_versions(agent_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(
        [v.model_dump(mode="json") for v in service.list_versions(db, ctx.tenant_id, agent_id)]
    )


@router.put("/{agent_id}/grants")
def replace_grants(
    agent_id: uuid.UUID, body: GrantsReplace, ctx: Manager, db: DbDep
) -> dict[str, Any]:
    out = service.replace_grants(db, ctx.tenant_id, agent_id, ctx.user_id, body)
    return ok(out.model_dump(mode="json"))


@router.get("/{agent_id}/tools")
def granted_tools(agent_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([tool_json(t) for t in service.granted_tools(db, ctx.tenant_id, agent_id)])
