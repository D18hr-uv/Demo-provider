"""P7 acceptance: a real email appears in Mailpit (make services must be running)."""

import json
import urllib.parse
import urllib.request
import uuid

import pytest
from sqlalchemy import Engine

from app.core.config import get_settings
from app.modules.orchestration import worker
from tests.orchestration_helpers import setup


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def test_human_email_appears_in_mailpit(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    c, h = s["c"], s["h"]
    conv = c.post(
        "/api/v1/conversations", headers=h, json={"lead_id": s["lead"]["id"], "channel": "email"}
    ).json()["data"]
    subject = f"Mailpit acceptance {uuid.uuid4().hex[:8]}"
    r = c.post(
        f"/api/v1/conversations/{conv['id']}/messages",
        headers=h,
        json={"subject": subject, "body": "Hi Aarav,\n\nA real local email."},
    )
    assert r.status_code == 201, r.text
    worker.run_pending(clean_db)
    msg = c.get(f"/api/v1/conversations/{conv['id']}/messages", headers=h).json()["data"][0]
    assert msg["status"] == "delivered"
    q = urllib.parse.quote(f'subject:"{subject}"')
    url = f"{get_settings().mailpit_api_url}/api/v1/search?query={q}"
    with urllib.request.urlopen(url, timeout=5) as resp:  # noqa: S310 (local Mailpit)
        found = json.load(resp)["messages"]
    assert len(found) == 1
    assert found[0]["To"][0]["Address"] == s["lead"]["contact"]["email"]
    assert found[0]["MessageID"] == msg["provider_ref"].strip("<>")
