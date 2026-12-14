"""GET /capabilities: the truth matrix and which local services answer right now (P11-07,
spec "Demo environment status badges")."""

import socket
from dataclasses import asdict
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request

from app.core.capabilities import CAPABILITIES
from app.core.config import get_settings
from app.core.envelope import ok
from app.db.session import check_database
from app.modules.identity.dependencies import CurrentUserDep

router = APIRouter(tags=["operations"])


def _reachable(url: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname or "127.0.0.1"
    port = parts.port or (443 if parts.scheme in ("https", "wss") else 80)
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return "up"
    except OSError:
        return "down"


@router.get("/capabilities")
def capabilities(request: Request, _user: CurrentUserDep) -> dict[str, Any]:
    s = get_settings()
    sandbox = s.demo_sandbox_origins[0] if s.demo_sandbox_origins else ""
    env = {
        "api": "up",
        "database": "up" if check_database(request.app.state.engine) else "down",
        "mailpit": _reachable(s.mailpit_api_url),
        "livekit": _reachable(s.livekit_api_url),
        "sample_product": _reachable(sandbox) if sandbox else "down",
    }
    return ok({"capabilities": [asdict(c) for c in CAPABILITIES], "environment": env})
