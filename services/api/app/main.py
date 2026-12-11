"""FastAPI application factory. Run with: uvicorn app.main:create_app --factory"""

from functools import partial

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.health import router as health_router
from app.core.logging import configure_logging
from app.core.request_context import RequestContextMiddleware
from app.db.session import get_engine
from app.modules.knowledge.jobs import process_job
from app.modules.knowledge.storage import ObjectStore
from app.modules.orchestration.worker import run_pending


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="AI Sales Workforce API", version="0.1.0")
    app.state.settings = settings
    app.state.engine = get_engine(settings)
    app.state.object_store = ObjectStore(settings.storage_dir)
    app.state.run_knowledge_job = partial(process_job, app.state.engine, app.state.object_store)
    app.state.run_worker = partial(run_pending, app.state.engine)
    # Order matters: RequestContext is added first so it runs INSIDE CORS; its 500 envelope
    # therefore still gets CORS headers and carries the request's own correlation ID.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router)
    return app
