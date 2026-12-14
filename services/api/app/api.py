"""Versioned API router: every business route lives under /api/v1."""

from fastapi import APIRouter

from app.core.capability_routes import router as capability_router
from app.modules.agents.routes import router as agents_router
from app.modules.analytics.routes import router as analytics_router
from app.modules.businesses.routes import router as businesses_router
from app.modules.catalog.routes import router as catalog_router
from app.modules.conversations.chat_routes import router as chat_router
from app.modules.conversations.routes import router as conversations_router
from app.modules.crm.routes import router as crm_router
from app.modules.demos.public_routes import router as public_demo_router
from app.modules.demos.report_routes import router as demo_reports_router
from app.modules.demos.routes import router as demos_router
from app.modules.demos.session_routes import router as demo_sessions_router
from app.modules.governance.routes import router as governance_router
from app.modules.identity.routes import router as identity_router
from app.modules.knowledge.routes import router as knowledge_router
from app.modules.lead_imports.routes import router as lead_imports_router
from app.modules.meeting.public_routes import router as public_meeting_router
from app.modules.meeting.routes import router as meeting_router
from app.modules.orchestration.routes import router as orchestration_router
from app.modules.qualification.routes import router as qualification_router
from app.modules.research.routes import router as research_router
from app.modules.scheduling.public_routes import router as public_booking_router
from app.modules.scheduling.routes import router as scheduling_router
from app.modules.tenants.routes import router as tenants_router
from app.modules.tools.routes import router as tools_router
from app.modules.usage.routes import router as usage_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(identity_router)
api_router.include_router(tenants_router)
api_router.include_router(businesses_router)
api_router.include_router(catalog_router)
api_router.include_router(agents_router)
api_router.include_router(tools_router)
api_router.include_router(governance_router)
api_router.include_router(knowledge_router)
api_router.include_router(lead_imports_router)
api_router.include_router(crm_router)
api_router.include_router(research_router)
api_router.include_router(qualification_router)
api_router.include_router(orchestration_router)
api_router.include_router(conversations_router)
api_router.include_router(chat_router)
api_router.include_router(demos_router)
api_router.include_router(demo_sessions_router)
api_router.include_router(scheduling_router)
api_router.include_router(public_booking_router)
api_router.include_router(public_demo_router)
api_router.include_router(meeting_router)
api_router.include_router(public_meeting_router)
api_router.include_router(usage_router)
api_router.include_router(analytics_router)
api_router.include_router(capability_router)
api_router.include_router(demo_reports_router)
