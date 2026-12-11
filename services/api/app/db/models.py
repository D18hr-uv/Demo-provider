"""Import every module's models so Base.metadata is complete (Alembic, tests)."""

from app.modules.agents.models import Agent, AgentToolGrant, AgentVersion
from app.modules.businesses.models import BusinessProfile
from app.modules.catalog.models import Claim, PriceFact, ProductService
from app.modules.identity.models import User, UserSession
from app.modules.tenants.models import Membership, Tenant, Workspace

__all__ = [
    "Agent",
    "AgentToolGrant",
    "AgentVersion",
    "BusinessProfile",
    "Claim",
    "PriceFact",
    "ProductService",
    "Membership",
    "Tenant",
    "User",
    "UserSession",
    "Workspace",
]
