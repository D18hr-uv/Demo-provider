"""P8-01/02 Demo Studio configuration: drafts with optimistic revisions, typed steps, assets."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.agents.models import Agent
from app.modules.businesses.models import BusinessProfile
from app.modules.demos import validation
from app.modules.demos.models import DemoAsset, DemoConfig, DemoStep, DemoVersion
from app.modules.demos.schemas import Access, DemoIn, DemoPatch, Fallback, Policies, StepIn, Tools
from app.modules.knowledge.storage import ObjectStore

DEFAULT_FLOW: list[tuple[str, str, dict[str, Any]]] = [
    (
        "welcome",
        "Welcome",
        {"text": "Introduce yourself as an AI host and the plan for the session."},
    ),
    ("discovery", "Discovery", {"prompt": "What would you like to get out of this demo?"}),
    ("section", "Main walkthrough", {"text": "Show the core workflow."}),
    ("qa", "Questions", {"text": "Answer questions from approved knowledge only."}),
    ("closing", "Closing", {"text": "Summarise and suggest a next step."}),
]
MEDIA_TYPES = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/webp": "webp",
    "video/mp4": "mp4",
}
MAX_ASSET_BYTES = 25 * 1024 * 1024


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp":
        return "video/mp4"
    return None


def get_demo(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, lock: bool = False
) -> DemoConfig:
    q = select(DemoConfig).where(
        DemoConfig.id == demo_id, DemoConfig.tenant_id == tenant_id, DemoConfig.status != "archived"
    )
    demo = db.scalar(q.with_for_update() if lock else q)
    if demo is None:
        raise not_found()
    return demo


def steps_of(db: Session, demo: DemoConfig) -> list[DemoStep]:
    return list(
        db.scalars(
            select(DemoStep).where(DemoStep.demo_config_id == demo.id).order_by(DemoStep.sequence)
        )
    )


def business_name(db: Session, demo: DemoConfig) -> str:
    return (
        db.scalar(
            select(BusinessProfile.display_name).where(BusinessProfile.id == demo.business_id)
        )
        or "this business"
    )


def host_agent(db: Session, demo: DemoConfig) -> Agent | None:
    if demo.host_agent_id is None:
        return None
    return db.scalar(
        select(Agent).where(Agent.id == demo.host_agent_id, Agent.tenant_id == demo.tenant_id)
    )


def disclosure(db: Session, demo: DemoConfig) -> str:
    """The AI-identity notice. A custom text may add to it, never replace it."""
    agent = host_agent(db, demo)
    name = agent.name if agent else "The host"
    base = (
        f"{name} is an AI assistant for {business_name(db, demo)}, not a person. "
        "It answers from approved information and a person can join if you ask."
    )
    return f"{base} {demo.disclosure_text}".strip() if demo.disclosure_text else base


def _check_refs(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID | None, agent_id: uuid.UUID | None
) -> None:
    if business_id is not None and not db.scalar(
        select(BusinessProfile.id).where(
            BusinessProfile.id == business_id, BusinessProfile.tenant_id == tenant_id
        )
    ):
        raise AppError("BUSINESS_NOT_FOUND", "That business does not exist.", 422)
    if agent_id is not None and not db.scalar(
        select(Agent.id).where(Agent.id == agent_id, Agent.tenant_id == tenant_id)
    ):
        raise AppError("AGENT_NOT_FOUND", "That agent does not exist.", 422)


def _step_rows(demo: DemoConfig, steps: list[StepIn]) -> list[DemoStep]:
    return [
        DemoStep(
            tenant_id=demo.tenant_id,
            demo_config_id=demo.id,
            sequence=i,
            kind=s.kind,
            title=s.title,
            config_json=s.config.model_dump(mode="json", exclude_none=True),
        )
        for i, s in enumerate(steps, start=1)
    ]


def create_demo(db: Session, tenant_id: uuid.UUID, body: DemoIn) -> DemoConfig:
    _check_refs(db, tenant_id, body.business_id, body.host_agent_id)
    demo = DemoConfig(
        tenant_id=tenant_id,
        business_id=body.business_id,
        name=body.name,
        demo_type=body.demo_type,
        duration_minutes=body.duration_minutes,
        description=body.description,
        objective=body.objective,
        audience=body.audience,
        locale=body.locale,
        host_agent_id=body.host_agent_id,
        disclosure_text=body.disclosure_text,
        knowledge_source_ids=body.knowledge_source_ids,
        tools_json=body.tools.model_dump(),
        access_json=body.access.model_dump(),
        policies_json=body.policies.model_dump(),
        fallback_json=body.fallback.model_dump(),
    )
    db.add(demo)
    db.flush()
    db.add_all(_step_rows(demo, [StepIn(kind=k, title=t, config=c) for k, t, c in DEFAULT_FLOW]))
    db.flush()
    return demo


def _touch(demo: DemoConfig, revision: int | None) -> None:
    if revision is not None and revision != demo.revision:
        raise AppError(
            "STALE_REVISION",
            "Someone saved a newer version of this demo. Reload to see it.",
            409,
            details=[{"current_revision": demo.revision}],
        )
    demo.revision += 1
    if demo.current_version is not None:
        demo.has_changes = True


def update_demo(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, body: DemoPatch
) -> DemoConfig:
    demo = get_demo(db, tenant_id, demo_id, lock=True)
    _touch(demo, body.revision)
    fields = body.model_dump(exclude_unset=True, exclude={"revision"})
    if "host_agent_id" in fields:
        _check_refs(db, tenant_id, None, fields["host_agent_id"])
    nested = {
        "tools": "tools_json",
        "access": "access_json",
        "policies": "policies_json",
        "fallback": "fallback_json",
    }
    for key, value in fields.items():
        if key in nested:
            setattr(demo, nested[key], getattr(body, key).model_dump())
        elif value is not None or key == "host_agent_id":
            setattr(demo, key, value)
    db.flush()
    return demo


def replace_steps(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, steps: list[StepIn], revision: int | None
) -> DemoConfig:
    demo = get_demo(db, tenant_id, demo_id, lock=True)
    _touch(demo, revision)
    for old in steps_of(db, demo):
        db.delete(old)
    db.flush()
    db.add_all(_step_rows(demo, steps))
    db.flush()
    return demo


def clone_demo(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> DemoConfig:
    src = get_demo(db, tenant_id, demo_id)
    copy = DemoConfig(
        tenant_id=tenant_id,
        business_id=src.business_id,
        name=f"{src.name} (copy)"[:120],
        demo_type=src.demo_type,
        duration_minutes=src.duration_minutes,
        description=src.description,
        objective=src.objective,
        audience=src.audience,
        locale=src.locale,
        host_agent_id=src.host_agent_id,
        disclosure_text=src.disclosure_text,
        knowledge_source_ids=list(src.knowledge_source_ids or []),
        tools_json=dict(src.tools_json),
        access_json=dict(src.access_json),
        policies_json=dict(src.policies_json),
        fallback_json=dict(src.fallback_json),
    )
    db.add(copy)
    db.flush()
    for step in steps_of(db, src):
        cfg = {k: v for k, v in (step.config_json or {}).items() if k != "asset_id"}
        db.add(
            DemoStep(
                tenant_id=tenant_id,
                demo_config_id=copy.id,
                sequence=step.sequence,
                kind=step.kind,
                title=step.title,
                config_json=cfg,
            )
        )
    db.flush()
    return copy


def list_demos(db: Session, tenant_id: uuid.UUID) -> list[DemoConfig]:
    return list(
        db.scalars(
            select(DemoConfig)
            .where(DemoConfig.tenant_id == tenant_id, DemoConfig.status != "archived")
            .order_by(DemoConfig.created_at.desc())
        )
    )


def asset_out(a: DemoAsset) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "filename": a.filename,
        "media_type": a.media_type,
        "size_bytes": a.size_bytes,
        "checksum": a.checksum,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def assets_of(db: Session, demo: DemoConfig) -> list[DemoAsset]:
    return list(
        db.scalars(
            select(DemoAsset)
            .where(DemoAsset.demo_config_id == demo.id)
            .order_by(DemoAsset.created_at)
        )
    )


def add_asset(
    db: Session,
    store: ObjectStore,
    tenant_id: uuid.UUID,
    demo_id: uuid.UUID,
    filename: str,
    data: bytes,
) -> DemoAsset:
    demo = get_demo(db, tenant_id, demo_id)
    if len(data) > MAX_ASSET_BYTES:
        raise AppError("ASSET_TOO_LARGE", "Files can be at most 25 MB.", 413)
    media_type = sniff(data)
    if media_type is None:
        raise AppError(
            "UNSUPPORTED_MEDIA",
            "Upload a PDF, PNG, JPEG, WebP image or MP4 video.",
            415,
        )
    key, sha = store.put(tenant_id, data)
    asset = DemoAsset(
        tenant_id=tenant_id,
        demo_config_id=demo.id,
        filename=(filename or "file")[-200:],
        object_key=key,
        media_type=media_type,
        size_bytes=len(data),
        checksum=sha,
    )
    db.add(asset)
    db.flush()
    return asset


def get_asset(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, asset_id: uuid.UUID
) -> DemoAsset:
    asset = db.scalar(
        select(DemoAsset).where(
            DemoAsset.id == asset_id,
            DemoAsset.demo_config_id == demo_id,
            DemoAsset.tenant_id == tenant_id,
        )
    )
    if asset is None:
        raise not_found()
    return asset


def delete_asset(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID, asset_id: uuid.UUID
) -> None:
    demo = get_demo(db, tenant_id, demo_id, lock=True)
    asset = get_asset(db, tenant_id, demo_id, asset_id)
    if any((s.config_json or {}).get("asset_id") == str(asset.id) for s in steps_of(db, demo)):
        raise AppError("ASSET_IN_USE", "A step still shows this file. Change that step first.", 409)
    db.delete(asset)
    db.flush()


def step_out(s: DemoStep) -> dict[str, Any]:
    return {"sequence": s.sequence, "kind": s.kind, "title": s.title, "config": s.config_json}


def demo_out(db: Session, demo: DemoConfig) -> dict[str, Any]:
    steps = steps_of(db, demo)
    agent = host_agent(db, demo)
    versions = db.scalars(
        select(DemoVersion.version)
        .where(DemoVersion.demo_config_id == demo.id)
        .order_by(DemoVersion.version)
    ).all()
    return {
        "id": str(demo.id),
        "business_id": str(demo.business_id),
        "business_name": business_name(db, demo),
        "name": demo.name,
        "demo_type": demo.demo_type,
        "duration_minutes": demo.duration_minutes,
        "description": demo.description,
        "objective": demo.objective,
        "audience": demo.audience,
        "locale": demo.locale,
        "host_agent_id": str(demo.host_agent_id) if demo.host_agent_id else None,
        "host_agent_name": agent.name if agent else None,
        "disclosure_text": demo.disclosure_text,
        "disclosure": disclosure(db, demo),
        "knowledge_source_ids": [str(i) for i in demo.knowledge_source_ids or []],
        "tools": Tools(**demo.tools_json).model_dump(),
        "access": Access(**demo.access_json).model_dump(),
        "policies": Policies(**demo.policies_json).model_dump(),
        "fallback": Fallback(**demo.fallback_json).model_dump(),
        "revision": demo.revision,
        "status": demo.status,
        "current_version": demo.current_version,
        "has_changes": demo.has_changes,
        "versions": list(versions),
        "steps": [step_out(s) for s in steps],
        "assets": [asset_out(a) for a in assets_of(db, demo)],
        "problems": validation.as_dicts(validation.problems(db, demo, steps)),
        "updated_at": demo.updated_at.isoformat() if demo.updated_at else None,
    }


def summary_out(db: Session, demo: DemoConfig) -> dict[str, Any]:
    return {
        "id": str(demo.id),
        "name": demo.name,
        "demo_type": demo.demo_type,
        "duration_minutes": demo.duration_minutes,
        "status": demo.status,
        "current_version": demo.current_version,
        "has_changes": demo.has_changes,
        "business_name": business_name(db, demo),
        "updated_at": demo.updated_at.isoformat() if demo.updated_at else None,
    }
