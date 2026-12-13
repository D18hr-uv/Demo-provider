"""P8-02 preview and publish. Preview reads only; it never creates a session or event and is
always labelled PREVIEW. Publishing freezes an immutable snapshot (DemoVersion)."""

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos import service, validation
from app.modules.demos.invites import iso
from app.modules.demos.models import DemoConfig, DemoVersion
from app.modules.knowledge import retrieval

ABSTAIN = (
    "I don't have approved information about that, so I won't guess. "
    "A person from the team can follow up."
)


def _sentence(text: str, question: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s", " ".join(text.split()))
    words = set(re.findall(r"\w+", question.lower()))
    best = max(sentences, key=lambda s: len(set(re.findall(r"\w+", s.lower())) & words))
    return best.strip()[:400]


def answer(db: Session, demo: DemoConfig, question: str) -> dict[str, Any]:
    """Answer from the demo's approved sources only, or abstain."""
    return answer_from_sources(db, demo.tenant_id, list(demo.knowledge_source_ids or []), question)


def answer_from_sources(
    db: Session, tenant_id: uuid.UUID, source_ids: list[Any], question: str
) -> dict[str, Any]:
    """Answer only from these sources, and only those still approved; otherwise abstain."""
    ids = [s.id for s in validation.approved_sources(db, tenant_id, list(source_ids))]
    if not ids:
        return {"text": ABSTAIN, "sources": [], "abstained": True}
    result = retrieval.search(
        db, tenant_id, question, business_ids=None, source_ids=ids, fact_business_ids=[]
    )
    if result.status != "ANSWERED" or not result.evidence:
        return {"text": ABSTAIN, "sources": [], "abstained": True}
    top = result.evidence[0]
    return {"text": _sentence(top.text, question), "sources": [top.title], "abstained": False}


def _host(db: Session, demo: DemoConfig) -> dict[str, Any] | None:
    agent = service.host_agent(db, demo)
    if agent is None:
        return None
    return {"id": str(agent.id), "name": agent.name, "version": agent.current_version}


def _knowledge(db: Session, demo: DemoConfig) -> list[dict[str, Any]]:
    sources = validation.approved_sources(db, demo.tenant_id, list(demo.knowledge_source_ids or []))
    return [{"id": str(s.id), "title": s.title, "version": s.approved_version} for s in sources]


def preview(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, question: str | None
) -> dict[str, Any]:
    demo = service.get_demo(db, tenant_id, demo_id)
    steps = service.steps_of(db, demo)
    return {
        "mode": "PREVIEW",
        "notice": "Preview only: nothing is sent, booked or recorded.",
        "disclosure": service.disclosure(db, demo),
        "host": _host(db, demo),
        "steps": [service.step_out(s) for s in steps],
        "knowledge": _knowledge(db, demo),
        "answer": answer(db, demo, question) if question else None,
        "problems": validation.as_dicts(validation.problems(db, demo, steps)),
    }


def snapshot(db: Session, demo: DemoConfig) -> dict[str, Any]:
    out = service.demo_out(db, demo)
    keep = (
        "name",
        "demo_type",
        "duration_minutes",
        "description",
        "objective",
        "audience",
        "locale",
        "disclosure",
        "tools",
        "access",
        "policies",
        "fallback",
        "steps",
        "business_name",
    )
    snap = {k: out[k] for k in keep}
    snap["host"] = _host(db, demo)
    snap["knowledge"] = _knowledge(db, demo)
    snap["assets"] = out["assets"]
    return snap


def publish(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, user_id: uuid.UUID
) -> DemoConfig:
    demo = service.get_demo(db, tenant_id, demo_id, lock=True)
    found = validation.problems(db, demo, service.steps_of(db, demo))
    if found:
        raise AppError(
            "DEMO_INVALID",
            "Fix these before publishing.",
            422,
            details=validation.as_dicts(found),
        )
    version = (demo.current_version or 0) + 1
    db.add(
        DemoVersion(
            tenant_id=tenant_id,
            demo_config_id=demo.id,
            version=version,
            snapshot_json=snapshot(db, demo),
            published_by=user_id,
            published_at=datetime.now(UTC),
        )
    )
    demo.status, demo.current_version, demo.has_changes = "published", version, False
    db.flush()
    return demo


def versions(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> list[dict[str, Any]]:
    demo = service.get_demo(db, tenant_id, demo_id)
    rows = db.scalars(
        select(DemoVersion)
        .where(DemoVersion.demo_config_id == demo.id)
        .order_by(DemoVersion.version)
    )
    return [
        {
            "version": v.version,
            "published_at": iso(v.published_at),
            "objective": v.snapshot_json.get("objective"),
            "name": v.snapshot_json.get("name"),
        }
        for v in rows
    ]


def version_snapshot(db: Session, demo: DemoConfig, version: int) -> dict[str, Any]:
    snap = db.scalar(
        select(DemoVersion.snapshot_json).where(
            DemoVersion.demo_config_id == demo.id, DemoVersion.version == version
        )
    )
    if snap is None:
        raise AppError("VERSION_NOT_FOUND", "That version does not exist.", 404)
    return dict(snap)


__all__ = ["answer", "preview", "publish", "snapshot", "versions", "version_snapshot"]
