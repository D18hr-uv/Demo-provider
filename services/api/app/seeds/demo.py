"""P1-06: idempotent synthetic demo data. Run: uv run python -m app.seeds.demo

LOCAL ONLY: the seed account password is public and documented.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.businesses.schemas import BusinessCreate
from app.modules.businesses.service import create_business
from app.modules.identity import repository as identity_repository
from app.modules.identity.models import User
from app.modules.identity.passwords import hash_password
from app.modules.tenants.models import Membership, Tenant
from app.modules.tenants.schemas import TenantCreate
from app.modules.tenants.service import create_tenant

SEED_EMAIL = "founder@example.test"
SEED_PASSWORD = "local-demo-password"
SEED_DIR = Path(__file__).resolve().parents[2] / "seed_data" / "businesses"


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
            continue
        tenant = create_tenant(db, user.id, TenantCreate(**spec["tenant"]))
        create_business(db, tenant.id, BusinessCreate(**spec["business"]))
        created += 1
    return SeedResult(created=created, existing=existing)


def main() -> None:
    from app.core.config import get_settings
    from app.db.session import get_engine

    settings = get_settings()
    if settings.app_env != "local":
        raise SystemExit("Refusing to seed: APP_ENV must be 'local'.")
    engine = get_engine(settings)
    with Session(engine) as db, db.begin():
        result = seed_demo(db)
    engine.dispose()
    print(f"seed: created={result.created} existing={result.existing} (login {SEED_EMAIL})")


if __name__ == "__main__":
    main()
