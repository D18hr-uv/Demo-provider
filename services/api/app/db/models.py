"""Import every module's models so Base.metadata is complete (Alembic, tests)."""

from app.modules.agents.models import Agent, AgentToolGrant, AgentVersion
from app.modules.businesses.models import BusinessProfile
from app.modules.catalog.models import Claim, PriceFact, ProductService
from app.modules.conversations.models import (
    ChatWidget,
    CommunicationAttempt,
    Conversation,
    Message,
    SuppressionRecord,
    WebhookEvent,
)
from app.modules.crm.models import (
    Activity,
    Company,
    Contact,
    FollowUpTask,
    Lead,
    LeadSource,
    PipelineStage,
)
from app.modules.demos.models import (
    BookingLink,
    DemoAsset,
    DemoConfig,
    DemoEvent,
    DemoInvite,
    DemoNotification,
    DemoParticipant,
    DemoReport,
    DemoSession,
    DemoShot,
    DemoStep,
    DemoVersion,
)
from app.modules.governance.models import PolicyDecision
from app.modules.identity.models import User, UserSession
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeJob, KnowledgeSource
from app.modules.lead_imports.models import LeadImport, LeadImportRow
from app.modules.orchestration.models import (
    AgentRun,
    AgentRunStep,
    ApprovalRequest,
    EmergencyStop,
    SimulatedMessage,
    Task,
    ToolExecution,
)
from app.modules.qualification.models import IcpProfile, LeadScore, ScoreOverride
from app.modules.research.models import ResearchItem, ResearchRun
from app.modules.scheduling.models import AvailabilitySchedule, Booking
from app.modules.tenants.models import Membership, Tenant, Workspace
from app.modules.usage.models import UsageEvent

__all__ = [
    "DemoReport",
    "DemoShot",
    "FollowUpTask",
    "UsageEvent",
    "AvailabilitySchedule",
    "Booking",
    "BookingLink",
    "DemoAsset",
    "DemoConfig",
    "DemoEvent",
    "DemoInvite",
    "DemoNotification",
    "DemoParticipant",
    "DemoSession",
    "DemoStep",
    "DemoVersion",
    "ChatWidget",
    "CommunicationAttempt",
    "Conversation",
    "Message",
    "SuppressionRecord",
    "WebhookEvent",
    "Activity",
    "Company",
    "Contact",
    "Lead",
    "LeadImport",
    "LeadImportRow",
    "LeadSource",
    "PipelineStage",
    "Agent",
    "AgentToolGrant",
    "AgentVersion",
    "BusinessProfile",
    "Claim",
    "KnowledgeChunk",
    "KnowledgeJob",
    "KnowledgeSource",
    "IcpProfile",
    "LeadScore",
    "ScoreOverride",
    "PolicyDecision",
    "ResearchItem",
    "ResearchRun",
    "PriceFact",
    "ProductService",
    "Membership",
    "AgentRun",
    "AgentRunStep",
    "ApprovalRequest",
    "EmergencyStop",
    "SimulatedMessage",
    "Task",
    "ToolExecution",
    "Tenant",
    "User",
    "UserSession",
    "Workspace",
]
