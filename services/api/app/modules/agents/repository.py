import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.agents.models import Agent, AgentVersion


def get_agent(
    db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID, *, for_update: bool = False
) -> Agent | None:
    query = select(Agent).where(Agent.tenant_id == tenant_id, Agent.id == agent_id)
    if for_update:
        query = query.with_for_update()  # serialise writers so version numbers never collide
    return db.scalar(query)


def list_agents(db: Session, tenant_id: uuid.UUID) -> list[Agent]:
    return list(
        db.scalars(select(Agent).where(Agent.tenant_id == tenant_id).order_by(Agent.name, Agent.id))
    )


def versions(db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID) -> list[AgentVersion]:
    return list(
        db.scalars(
            select(AgentVersion)
            .where(AgentVersion.tenant_id == tenant_id, AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.version.desc())
        )
    )
