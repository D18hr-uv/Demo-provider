"""What stops a demo from being published. Shown in the editor before publishing (DEMO-003)."""

import uuid
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.agents.models import Agent
from app.modules.demos.models import DemoAsset, DemoConfig, DemoStep
from app.modules.knowledge.models import KnowledgeSource


@dataclass(frozen=True)
class Problem:
    code: str
    field: str
    message: str


def approved_sources(
    db: Session, tenant_id: uuid.UUID, ids: list[uuid.UUID]
) -> list[KnowledgeSource]:
    if not ids:
        return []
    return list(
        db.scalars(
            select(KnowledgeSource).where(
                KnowledgeSource.tenant_id == tenant_id,
                KnowledgeSource.id.in_(ids),
                KnowledgeSource.status == "active",
                KnowledgeSource.approved_version.is_not(None),
            )
        )
    )


def _host_allowed(url: str, domains: list[str]) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"https", "http"} or not host:
        return False
    return any(host == d or host.endswith("." + d) for d in domains)


def problems(db: Session, config: DemoConfig, steps: list[DemoStep]) -> list[Problem]:
    out: list[Problem] = []
    agent = (
        db.scalar(
            select(Agent).where(
                Agent.id == config.host_agent_id, Agent.tenant_id == config.tenant_id
            )
        )
        if config.host_agent_id
        else None
    )
    if agent is None:
        out.append(Problem("HOST_MISSING", "host_agent_id", "Choose the AI agent that hosts it."))
    elif agent.status != "active":
        out.append(Problem("HOST_NOT_ACTIVE", "host_agent_id", "The host agent is not active."))
    ids = list(config.knowledge_source_ids or [])
    ok_ids = {s.id for s in approved_sources(db, config.tenant_id, ids)}
    if any(i not in ok_ids for i in ids):
        out.append(
            Problem(
                "KNOWLEDGE_NOT_APPROVED",
                "knowledge_source_ids",
                "Only approved knowledge can be used. Remove or approve the other sources.",
            )
        )
    kinds = [s.kind for s in steps]
    if "welcome" not in kinds:
        out.append(Problem("NO_WELCOME", "steps", "The flow needs a Welcome step."))
    if "closing" not in kinds:
        out.append(Problem("NO_CLOSING", "steps", "The flow needs a Closing step."))
    assets = set(db.scalars(select(DemoAsset.id).where(DemoAsset.demo_config_id == config.id)))
    domains = list((config.tools_json or {}).get("allowed_domains", []))
    for step in steps:
        cfg = step.config_json or {}
        asset_id = cfg.get("asset_id")
        if asset_id and uuid.UUID(str(asset_id)) not in assets:
            out.append(
                Problem(
                    "ASSET_NOT_IN_DEMO",
                    f"steps.{step.sequence}",
                    f"Step {step.sequence} uses a file that is not part of this demo.",
                )
            )
        url = cfg.get("url")
        if url and not _host_allowed(str(url), domains):
            out.append(
                Problem(
                    "URL_NOT_ALLOWED",
                    f"steps.{step.sequence}",
                    f"Step {step.sequence} opens a site that is not on the allowed list.",
                )
            )
    return out


def as_dicts(items: list[Problem]) -> list[dict[str, str]]:
    return [asdict(p) for p in items]
