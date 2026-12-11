"""Tool grants (Task 3). Until grants exist, every agent has no tools."""

from sqlalchemy.orm import Session

from app.modules.agents.models import Agent
from app.modules.agents.schemas import GrantOut


def list_grants(db: Session, agent: Agent) -> list[GrantOut]:
    return []
