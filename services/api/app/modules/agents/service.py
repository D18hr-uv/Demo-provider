"""Agent use cases (FR-AGENT-001/002/004). Every change writes an immutable version."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.agents import grants, repository
from app.modules.agents.models import Agent, AgentVersion
from app.modules.agents.schemas import (
    AgentCreate,
    AgentOut,
    AgentUpdate,
    AgentVersionOut,
    GrantOut,
    GrantsReplace,
)
from app.modules.businesses import repository as business_repository
from app.modules.tenants import repository as tenant_repository
from app.modules.tools.manifest import ToolSpec, get_tool

SNAPSHOT_FIELDS = (
    "business_id",
    "name",
    "role",
    "objective",
    "language",
    "tone",
    "disclosure",
    "autonomy_preset",
    "knowledge_scope",
    "status",
    "prompt_version",
)


def grants_for(db: Session, agent: Agent) -> list[GrantOut]:
    return grants.list_grants(db, agent)


def snapshot(db: Session, agent: Agent) -> dict[str, Any]:
    data = {f: getattr(agent, f) for f in SNAPSHOT_FIELDS}
    data["business_id"] = str(agent.business_id) if agent.business_id else None
    data["grants"] = [g.model_dump() for g in grants_for(db, agent)]
    return data


def record_version(db: Session, agent: Agent, user_id: uuid.UUID | None) -> None:
    db.flush()
    db.add(
        AgentVersion(
            tenant_id=agent.tenant_id,
            agent_id=agent.id,
            version=agent.current_version,
            config=snapshot(db, agent),
            prompt_version=agent.prompt_version,
            created_by_user_id=user_id,
        )
    )
    db.flush()


def bump_version(db: Session, agent: Agent, user_id: uuid.UUID | None) -> None:
    agent.current_version = agent.current_version + 1
    record_version(db, agent, user_id)


def to_out(db: Session, agent: Agent) -> AgentOut:
    db.refresh(agent)
    return AgentOut(
        id=agent.id,
        business_id=agent.business_id,
        name=agent.name,
        role=agent.role,
        objective=agent.objective,
        language=agent.language,
        tone=agent.tone,
        disclosure=agent.disclosure,
        autonomy_preset=agent.autonomy_preset,
        knowledge_scope=agent.knowledge_scope,
        status=agent.status,
        prompt_version=agent.prompt_version,
        current_version=agent.current_version,
        grants=grants_for(db, agent),
        updated_at=agent.updated_at,
    )


def require_agent(
    db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID, *, for_update: bool = False
) -> Agent:
    agent = repository.get_agent(db, tenant_id, agent_id, for_update=for_update)
    if agent is None:
        raise not_found()
    return agent


def _default_disclosure(db: Session, tenant_id: uuid.UUID, data: AgentCreate) -> str:
    if data.business_id is not None:
        business = business_repository.get_for_tenant(db, tenant_id, data.business_id)
        if business is None:
            raise not_found()
        owner = business.display_name
    else:
        tenant = tenant_repository.get_tenant(db, tenant_id)
        owner = tenant.name if tenant else "this business"
    return f"I'm {data.name}, an AI assistant for {owner}."


def create_agent(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, data: AgentCreate
) -> AgentOut:
    disclosure = _default_disclosure(db, tenant_id, data)
    fields = data.model_dump(exclude={"disclosure"})
    agent = Agent(
        tenant_id=tenant_id,
        disclosure=data.disclosure or disclosure,
        status="draft",
        prompt_version="v1",
        current_version=1,
        **fields,
    )
    db.add(agent)
    record_version(db, agent, user_id)
    return to_out(db, agent)


def update_agent(
    db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID, user_id: uuid.UUID, data: AgentUpdate
) -> AgentOut:
    agent = require_agent(db, tenant_id, agent_id, for_update=True)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(agent, field, value)
    bump_version(db, agent, user_id)
    return to_out(db, agent)


def get_agent(db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID) -> AgentOut:
    return to_out(db, require_agent(db, tenant_id, agent_id))


def list_agents(db: Session, tenant_id: uuid.UUID) -> list[AgentOut]:
    return [to_out(db, a) for a in repository.list_agents(db, tenant_id)]


def list_versions(db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID) -> list[AgentVersionOut]:
    require_agent(db, tenant_id, agent_id)
    return [AgentVersionOut.model_validate(v) for v in repository.versions(db, tenant_id, agent_id)]


def replace_grants(
    db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID, user_id: uuid.UUID, data: GrantsReplace
) -> AgentOut:
    agent = require_agent(db, tenant_id, agent_id, for_update=True)
    grants.replace_grants(db, agent, data.grants, user_id)
    bump_version(db, agent, user_id)
    return to_out(db, agent)


def granted_tools(db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID) -> list[ToolSpec]:
    """The only tools this agent can see (FR-AGENT-001, least privilege)."""
    agent = require_agent(db, tenant_id, agent_id)
    specs = (get_tool(g.tool_name) for g in grants.grant_rows(db, agent))
    return [s for s in specs if s is not None]
