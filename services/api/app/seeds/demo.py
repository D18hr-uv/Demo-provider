"""P1-06/P2: idempotent synthetic demo data. Run: uv run python -m app.seeds.demo

LOCAL ONLY: the seed account password is public and documented.
"""

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, Integer, func, select, update
from sqlalchemy.orm import Session

from app.modules.agents.models import Agent
from app.modules.agents.schemas import AgentCreate, AgentUpdate, GrantIn, GrantsReplace
from app.modules.agents.service import create_agent, replace_grants, update_agent
from app.modules.businesses.models import BusinessProfile
from app.modules.businesses.schemas import BusinessCreate
from app.modules.businesses.service import create_business
from app.modules.catalog.models import Claim, ProductService
from app.modules.catalog.schemas import ClaimCreate, PriceCreate, ProductCreate
from app.modules.catalog.service import add_price, create_claim, create_product
from app.modules.identity import repository as identity_repository
from app.modules.identity.models import User
from app.modules.identity.passwords import hash_password
from app.modules.knowledge.storage import ObjectStore
from app.modules.tenants.models import Membership, Tenant
from app.modules.tenants.schemas import TenantCreate
from app.modules.tenants.service import create_tenant

SEED_EMAIL = "founder@example.test"
SEED_PASSWORD = "local-demo-password"
SEED_DIR = Path(__file__).resolve().parents[2] / "seed_data" / "businesses"
KNOWLEDGE_DIR = SEED_DIR.parent / "knowledge"
LEADS_DIR = SEED_DIR.parent / "leads"
# P5: how many of each tenant's seed leads (in import order) are researched and scored.
SEED_QUALIFY = 12


@dataclass(frozen=True)
class SeedResult:
    created: int
    existing: int


def _seed_user(db: Session) -> User:
    user = identity_repository.get_user_by_email(db, SEED_EMAIL)
    if user is None:
        user = identity_repository.add_user(
            db,
            User(
                email_norm=SEED_EMAIL,
                display_name="Demo Founder",
                password_hash=hash_password(SEED_PASSWORD),
            ),
        )
    return user


def seed_demo(db: Session) -> SeedResult:
    user = _seed_user(db)
    created = existing = 0
    for path in sorted(SEED_DIR.glob("*.json")):
        spec = json.loads(path.read_text())
        name = spec["tenant"]["name"]
        found = db.scalar(
            select(Tenant.id)
            .join(Membership, Membership.tenant_id == Tenant.id)
            .where(Tenant.name == name, Membership.user_id == user.id)
        )
        if found is not None:
            existing += 1
            tenant_id = found
        else:
            tenant = create_tenant(db, user.id, TenantCreate(**spec["tenant"]))
            create_business(db, tenant.id, BusinessCreate(**spec["business"]))
            tenant_id = tenant.id
            created += 1
        db.execute(
            update(Tenant).where(Tenant.id == tenant_id).values(data_origin="synthetic_seed")
        )
        _seed_catalog_and_agents(db, tenant_id, user.id, spec)
    return SeedResult(created=created, existing=existing)


def _seed_catalog_and_agents(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, spec: dict[str, Any]
) -> None:
    """Items are matched by name: re-running (or upgrading a P1 seed) adds only what is missing."""
    business_id = db.scalar(
        select(BusinessProfile.id).where(
            BusinessProfile.tenant_id == tenant_id,
            BusinessProfile.display_name == spec["business"]["display_name"],
        )
    )
    if business_id is None:
        return
    for item in spec.get("products", []):
        exists = db.scalar(
            select(ProductService.id).where(
                ProductService.tenant_id == tenant_id, ProductService.name == item["name"]
            )
        )
        if exists is None:
            prices = item.pop("prices", [])
            product = create_product(db, tenant_id, business_id, ProductCreate(**item))
            for price in prices:
                add_price(db, tenant_id, product.id, PriceCreate(**price))
    for item in spec.get("claims", []):
        exists = db.scalar(
            select(Claim.id).where(Claim.tenant_id == tenant_id, Claim.text == item["text"])
        )
        if exists is None:
            create_claim(db, tenant_id, business_id, ClaimCreate(**item))
    for item in spec.get("agents", []):
        exists = db.scalar(
            select(Agent.id).where(Agent.tenant_id == tenant_id, Agent.name == item["name"])
        )
        if exists is not None:
            _add_missing_grants(db, tenant_id, exists, user_id, item.get("grants", []))
            continue
        grants = item.pop("grants", [])
        status = item.pop("status", "draft")
        agent = create_agent(db, tenant_id, user_id, AgentCreate(business_id=business_id, **item))
        replace_grants(
            db,
            tenant_id,
            agent.id,
            user_id,
            GrantsReplace(grants=[GrantIn(tool_name=g) for g in grants]),
        )
        update_agent(db, tenant_id, agent.id, user_id, AgentUpdate(status=status))


def _add_missing_grants(
    db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID, user_id: uuid.UUID, wanted: list[str]
) -> None:
    """Upgrade an older seed: grant any seed tool the agent lacks (keeps existing grants)."""
    from app.modules.agents.models import AgentToolGrant

    have = {
        g.tool_name: g
        for g in db.scalars(
            select(AgentToolGrant).where(
                AgentToolGrant.tenant_id == tenant_id, AgentToolGrant.agent_id == agent_id
            )
        )
    }
    if set(wanted) <= set(have):
        return
    keep = [GrantIn(tool_name=n, scopes=list(g.scopes)) for n, g in have.items()]
    add = [GrantIn(tool_name=n) for n in wanted if n not in have]
    replace_grants(db, tenant_id, agent_id, user_id, GrantsReplace(grants=keep + add))


def _seed_tenant_id(db: Session, user_id: uuid.UUID, name: str) -> uuid.UUID | None:
    return db.scalar(
        select(Tenant.id)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Tenant.name == name, Membership.user_id == user_id)
    )


def seed_knowledge(engine: Engine, store: ObjectStore) -> int:
    """Upload, process and approve each business's demo document. Idempotent by title.

    Runs in three committed steps because processing uses its own sessions (as in the API).
    Returns the number of sources created.
    """
    from app.modules.knowledge.models import KnowledgeSource
    from app.modules.knowledge.schemas import SourceForm
    from app.modules.knowledge.service import approve_source, create_source
    from app.modules.knowledge.worker import run_pending

    created = 0
    wanted: list[tuple[uuid.UUID, str]] = []
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for path in sorted(SEED_DIR.glob("*.json")):
            spec = json.loads(path.read_text())
            tenant_id = _seed_tenant_id(db, user.id, spec["tenant"]["name"])
            if tenant_id is None:
                continue
            business_id = db.scalar(
                select(BusinessProfile.id).where(
                    BusinessProfile.tenant_id == tenant_id,
                    BusinessProfile.display_name == spec["business"]["display_name"],
                )
            )
            for doc in spec.get("knowledge", []):
                wanted.append((tenant_id, doc["title"]))
                exists = db.scalar(
                    select(KnowledgeSource.id).where(
                        KnowledgeSource.tenant_id == tenant_id,
                        KnowledgeSource.title == doc["title"],
                        KnowledgeSource.status != "deleted",
                    )
                )
                if exists is not None:
                    continue
                data = (KNOWLEDGE_DIR / doc["file"]).read_bytes()
                form = SourceForm(
                    title=doc["title"], rights_basis=doc["rights_basis"], business_id=business_id
                )
                create_source(db, store, tenant_id, user.id, form, doc["file"], data, len(data) + 1)
                created += 1
    run_pending(engine, store)
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for tenant_id, title in wanted:
            source = db.scalar(
                select(KnowledgeSource).where(
                    KnowledgeSource.tenant_id == tenant_id,
                    KnowledgeSource.title == title,
                    KnowledgeSource.status == "ready",
                )
            )
            if source is not None:
                approve_source(db, tenant_id, source.id, user.id)
    return created


def seed_leads(engine: Engine) -> int:
    """Import each business's synthetic lead CSV through the real import pipeline (FR-LEAD-001).

    Idempotent by file checksum: a file already committed in the tenant is not imported again.
    Possible duplicates are skipped (never merged). Returns the number of leads created.
    """
    import hashlib

    from app.modules.lead_imports import service as imports
    from app.modules.lead_imports.models import LeadImport
    from app.modules.tenants.dependencies import TenantContext

    created = 0
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for path in sorted(SEED_DIR.glob("*.json")):
            spec = json.loads(path.read_text())
            tenant_id = _seed_tenant_id(db, user.id, spec["tenant"]["name"])
            if tenant_id is None or not spec.get("leads"):
                continue
            data = (LEADS_DIR / spec["leads"]).read_bytes()
            done = db.scalar(
                select(LeadImport.id).where(
                    LeadImport.tenant_id == tenant_id,
                    LeadImport.sha256 == hashlib.sha256(data).hexdigest(),
                    LeadImport.status == "committed",
                )
            )
            if done is not None:
                continue
            business_id = db.scalar(
                select(BusinessProfile.id).where(
                    BusinessProfile.tenant_id == tenant_id,
                    BusinessProfile.display_name == spec["business"]["display_name"],
                )
            )
            ctx = TenantContext(tenant_id=tenant_id, user_id=user.id, role="owner")
            imp = imports.create_import(db, ctx, data, spec["leads"], business_id)
            preview = imports.set_mapping(db, ctx, imp.id, imp.suggested_mapping)
            for row in imports.list_rows(db, tenant_id, imp.id, "review", 500, 0):
                imports.decide_row(db, ctx, imp.id, row.row_no, "skip")
            result = imports.commit(db, ctx, preview.id)
            created += result.summary.get("created", 0)
    return created


def seed_qualification(engine: Engine) -> int:
    """P5: save each business's ICP, then research and score its first seed leads.

    Idempotent: an existing active ICP is kept and already-scored leads are skipped. The first
    qualified lead per tenant is moved on to Contacted so the pipeline shows later stages.
    Returns the number of scores created.
    """
    from app.modules.crm import service as crm
    from app.modules.crm.models import Lead, PipelineStage
    from app.modules.qualification import service as qualification
    from app.modules.qualification.rules import IcpSave
    from app.modules.research import service as research
    from app.modules.tenants.dependencies import TenantContext

    created = 0
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for path in sorted(SEED_DIR.glob("*.json")):
            spec = json.loads(path.read_text())
            tenant_id = _seed_tenant_id(db, user.id, spec["tenant"]["name"])
            if tenant_id is None or not spec.get("icp"):
                continue
            business_id = db.scalar(
                select(BusinessProfile.id).where(
                    BusinessProfile.tenant_id == tenant_id,
                    BusinessProfile.display_name == spec["business"]["display_name"],
                )
            )
            if business_id is None:
                continue
            ctx = TenantContext(tenant_id=tenant_id, user_id=user.id, role="owner")
            if qualification.active_icp(db, tenant_id, business_id) is None:
                qualification.save_icp(db, ctx, business_id, IcpSave(**spec["icp"]))
            leads = db.scalars(
                select(Lead)
                .where(Lead.tenant_id == tenant_id, Lead.business_id == business_id)
                .order_by(
                    Lead.created_at,
                    # 'row 10' must sort after 'row 2': order by the row number, not the text
                    func.substring(Lead.source_ref, "[0-9]+").cast(Integer),
                    Lead.id,
                )
                .limit(SEED_QUALIFY)
            ).all()
            for lead in leads:
                if lead.latest_score_id is not None:
                    continue
                research.run_research(db, ctx, lead.id)
                _, made = qualification.qualify(db, ctx, lead.id)
                created += int(made)
            contacted = db.scalar(
                select(Lead.id)
                .join(PipelineStage, PipelineStage.id == Lead.stage_id)
                .where(Lead.tenant_id == tenant_id, PipelineStage.code == "contacted")
                .limit(1)
            )
            first = next((lead for lead in leads if lead.qualification == "qualified"), None)
            if contacted is None and first is not None:
                crm.move_stage(db, tenant_id, first, "contacted", user.id)
    return created


def seed_runs(engine: Engine) -> int:
    """P6: per demo tenant, run its first agent to completion and leave its second agent's run
    waiting for approval (seed agents use the default 'assistant' preset, so side effects wait).

    Runs target qualified leads. Idempotent: a tenant that already has runs is skipped.
    Returns the number of runs created.
    """
    from app.modules.crm.models import Lead
    from app.modules.orchestration import runner
    from app.modules.orchestration import service as orchestration
    from app.modules.orchestration.models import AgentRun
    from app.modules.tenants.dependencies import TenantContext

    started: list[uuid.UUID] = []
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for path in sorted(SEED_DIR.glob("*.json")):
            spec = json.loads(path.read_text())
            tenant_id = _seed_tenant_id(db, user.id, spec["tenant"]["name"])
            if tenant_id is None:
                continue
            if db.scalar(select(AgentRun.id).where(AgentRun.tenant_id == tenant_id).limit(1)):
                continue
            agents = [
                db.scalar(
                    select(Agent).where(Agent.tenant_id == tenant_id, Agent.name == a["name"])
                )
                for a in spec.get("agents", [])[:2]
            ]
            leads = db.scalars(
                select(Lead)
                .where(Lead.tenant_id == tenant_id, Lead.qualification == "qualified")
                .order_by(
                    Lead.created_at,
                    func.substring(Lead.source_ref, "[0-9]+").cast(Integer),
                    Lead.id,
                )
                .limit(2)
            ).all()
            ctx = TenantContext(tenant_id=tenant_id, user_id=user.id, role="owner")
            for agent, lead in zip(agents, leads, strict=False):
                if agent is None or agent.status != "active":
                    continue
                started.append(orchestration.start_run(db, ctx, agent.id, lead.id).id)
    for run_id in started:  # after commit: the runner uses its own transactions
        runner.advance(engine, run_id)
    return len(started)


def seed_chat_widgets(engine: Engine) -> int:
    """P7: turn on the website chat for every demo business. Idempotent; returns widgets created."""
    from app.modules.conversations import chat

    created = 0
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for path in sorted(SEED_DIR.glob("*.json")):
            spec = json.loads(path.read_text())
            tenant_id = _seed_tenant_id(db, user.id, spec["tenant"]["name"])
            if tenant_id is None:
                continue
            for business_id in db.scalars(
                select(BusinessProfile.id).where(BusinessProfile.tenant_id == tenant_id)
            ):
                if chat.get_widget(db, tenant_id, business_id) is None:
                    chat.set_widget(db, tenant_id, business_id, True)
                    created += 1
    return created


def _add_product_tour(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> None:
    """P10: a step where the AI host walks through the local sample product (synthetic data)."""
    from app.core.config import get_settings
    from app.modules.demos import service as demo_service
    from app.modules.demos.schemas import StepIn

    base = get_settings().demo_sandbox_origins[0].rstrip("/")
    demo = demo_service.get_demo(db, tenant_id, demo_id)
    steps = [
        StepIn(kind=s.kind, title=s.title, config=s.config_json)
        for s in demo_service.steps_of(db, demo)
    ]
    tour = StepIn.model_validate(
        {
            "kind": "section",
            "title": "Approve a request",
            "config": {
                "text": "Requests wait in one queue; a manager approves them in one click.",
                "actions": [
                    {"type": "open", "url": f"{base}/", "label": "the dashboard"},
                    {"type": "open", "url": f"{base}/approvals", "label": "Approvals"},
                    {"type": "click", "target": "[data-demo=open-AP-1001]", "label": "AP-1001"},
                    {"type": "click", "target": "[data-demo=approve]", "label": "Approve"},
                    {"type": "inspect", "target": "[data-demo=status]", "label": "the status"},
                ],
            },
        }
    )
    at = next((i for i, s in enumerate(steps) if s.kind in ("qa", "closing")), len(steps))
    demo_service.replace_steps(db, tenant_id, demo_id, [*steps[:at], tour, *steps[at:]], None)


def seed_demos(engine: Engine) -> int:
    """P8: per demo tenant, save weekday demo hours in the business timezone and publish one demo
    (hosted by the tenant's first active agent, using its approved knowledge) with a booking
    link. Idempotent: a tenant that already has a demo is skipped. Returns demos created."""
    from app.modules.demos import preview as demo_preview
    from app.modules.demos import service as demo_service
    from app.modules.demos import sessions as demo_sessions
    from app.modules.demos.models import DemoConfig
    from app.modules.demos.schemas import DemoIn
    from app.modules.knowledge.models import KnowledgeSource
    from app.modules.scheduling import availability
    from app.modules.scheduling.models import DEFAULT_WEEK

    created = 0
    with Session(engine) as db, db.begin():
        user = _seed_user(db)
        for path in sorted(SEED_DIR.glob("*.json")):
            spec = json.loads(path.read_text())
            tenant_id = _seed_tenant_id(db, user.id, spec["tenant"]["name"])
            if tenant_id is None or "demo" not in spec:
                continue
            if db.scalar(select(DemoConfig.id).where(DemoConfig.tenant_id == tenant_id).limit(1)):
                continue
            business = db.scalar(
                select(BusinessProfile).where(BusinessProfile.tenant_id == tenant_id).limit(1)
            )
            host = db.scalar(
                select(Agent)
                .where(Agent.tenant_id == tenant_id, Agent.status == "active")
                .order_by(Agent.created_at)
                .limit(1)
            )
            if business is None or host is None:
                continue
            if availability.get_schedule(db, tenant_id) is None:
                availability.save_schedule(
                    db, tenant_id, business.timezone, DEFAULT_WEEK, [], 10, 240, 30, 1
                )
            sources = db.scalars(
                select(KnowledgeSource.id).where(
                    KnowledgeSource.tenant_id == tenant_id,
                    KnowledgeSource.status == "active",
                    KnowledgeSource.approved_version.is_not(None),
                )
            ).all()
            d = spec["demo"]
            demo = demo_service.create_demo(
                db,
                tenant_id,
                DemoIn(
                    business_id=business.id,
                    name=d["name"],
                    demo_type=d["demo_type"],
                    duration_minutes=30,
                    objective=d["objective"],
                    audience=d["audience"],
                    description=d["description"],
                    host_agent_id=host.id,
                    knowledge_source_ids=list(sources),
                ),
            )
            if d["demo_type"] == "software":
                _add_product_tour(db, tenant_id, demo.id)
            demo_preview.publish(db, tenant_id, demo.id, user.id)
            demo_sessions.create_booking_link(db, tenant_id, demo.id)
            created += 1
    return created


def main() -> None:
    from app.core.config import get_settings
    from app.db.session import get_engine

    settings = get_settings()
    if settings.app_env != "local":
        raise SystemExit("Refusing to seed: APP_ENV must be 'local'.")
    engine = get_engine(settings)
    with Session(engine) as db, db.begin():
        result = seed_demo(db)
    docs = seed_knowledge(engine, ObjectStore(settings.storage_dir))
    leads = seed_leads(engine)
    scores = seed_qualification(engine)
    runs = seed_runs(engine)
    widgets = seed_chat_widgets(engine)
    demos = seed_demos(engine)
    engine.dispose()
    print(
        f"seed: created={result.created} existing={result.existing} documents={docs} "
        f"leads={leads} scores={scores} runs={runs} widgets={widgets} demos={demos} "
        f"(login {SEED_EMAIL})"
    )


if __name__ == "__main__":
    main()
