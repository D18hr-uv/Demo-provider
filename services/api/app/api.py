"""Versioned API router: every business route lives under /api/v1."""

from fastapi import APIRouter

from app.modules.businesses.routes import router as businesses_router
from app.modules.identity.routes import router as identity_router
from app.modules.tenants.routes import router as tenants_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(identity_router)
api_router.include_router(tenants_router)
api_router.include_router(businesses_router)
