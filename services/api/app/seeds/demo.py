"""P1-06/P2: idempotent synthetic demo data. Run: uv run python -m app.seeds.demo

LOCAL ONLY: the seed account password is public and documented.
"""

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, select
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
    engine.dispose()
    print(
        f"seed: created={result.created} existing={result.existing} documents={docs} "
        f"(login {SEED_EMAIL})"
    )


if __name__ == "__main__":
    main()
