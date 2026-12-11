from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.modules.tenants.dependencies import TenantContext, require_permission
from app.modules.tools.manifest import TOOLS, ToolSpec

router = APIRouter(prefix="/tools", tags=["tools"])


def tool_json(t: ToolSpec) -> dict[str, Any]:
    return {
        "name": t.name,
        "version": t.version,
        "description": t.description,
        "risk_class": t.risk_class,
        "side_effect": t.side_effect,
        "scopes": list(t.scopes),
        "provider_modes": list(t.provider_modes),
    }


@router.get("")
def list_tools(
    ctx: Annotated[TenantContext, Depends(require_permission("agent.read"))],
) -> dict[str, Any]:
    return ok([tool_json(t) for t in TOOLS.values()])
