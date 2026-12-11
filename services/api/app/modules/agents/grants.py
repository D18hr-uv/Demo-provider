"""Tool grants (P2-04). Only humans holding agent.manage change these, via the API.

There is deliberately no code path by which an agent changes its own or another
agent's grants or autonomy preset (agent spec §4).
"""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.modules.agents.models import Agent, AgentToolGrant
from app.modules.agents.schemas import GrantIn, GrantOut


def grant_rows(db: Session, agent: Agent) -> list[AgentToolGrant]:
    return list(
        db.scalars(
            select(AgentToolGrant)
            .where(AgentToolGrant.tenant_id == agent.tenant_id, AgentToolGrant.agent_id == agent.id)
            .order_by(AgentToolGrant.tool_name)
        )
    )


def list_grants(db: Session, agent: Agent) -> list[GrantOut]:
    return [
        GrantOut(tool_name=g.tool_name, scopes=list(g.scopes), limits=g.limits_json)
        for g in grant_rows(db, agent)
    ]


def replace_grants(db: Session, agent: Agent, grants: list[GrantIn], user_id: uuid.UUID) -> None:
    db.execute(
        delete(AgentToolGrant).where(
            AgentToolGrant.tenant_id == agent.tenant_id, AgentToolGrant.agent_id == agent.id
        )
    )
    for g in grants:
        db.add(
            AgentToolGrant(
                tenant_id=agent.tenant_id,
                agent_id=agent.id,
                tool_name=g.tool_name,
                scopes=list(g.scopes or []),
                limits_json=g.limits,
                granted_by_user_id=user_id,
            )
        )
    db.flush()
