"""P7-02: real email reaches the local Mailpit inbox (Mailpit must be running: make services)."""

import uuid

from app.adapters.channels import OutboundMessage, SmtpEmailAdapter
from app.core.config import get_settings


def test_email_reaches_mailpit_and_is_findable() -> None:
    s = get_settings()
    adapter = SmtpEmailAdapter(s.smtp_host, s.smtp_port, s.mailpit_api_url)
    mid = f"<{uuid.uuid4()}@aisw.local>"
    result = adapter.send(
        OutboundMessage(
            channel="email",
            to="aarav@kestrel-logistics.example",
            subject="Adapter probe",
            body="Hello from the adapter test.",
            message_id=mid,
            from_name="Northstar Flow",
            reply_to="reply+tok@replies.aisw.local",
        )
    )
    assert result.status == "submitted" and result.provider_ref == mid
    assert adapter.find(mid) is True
    assert adapter.find(f"<{uuid.uuid4()}@aisw.local>") is False
