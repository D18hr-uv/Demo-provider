"""Channel adapter contract (P7-02, P7-08).

Email goes to the local Mailpit inbox over SMTP (mode LOCAL). WhatsApp, SMS, LinkedIn and voice
are SIMULATED: they never touch the network and say so. Web chat is delivered in the database
(LOCAL). Every mode is explicit (FR-COM-002) and shown to people as-is.
"""

import json
import smtplib
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Literal, Protocol

from app.core.config import Settings

CHANNEL_MODES: dict[str, str] = {
    "email": "LOCAL",
    "webchat": "LOCAL",
    "whatsapp": "SIMULATED",
    "sms": "SIMULATED",
    "linkedin": "SIMULATED",
    "voice": "SIMULATED",
}
TIMEOUT_S = 5


class AdapterError(Exception):
    """The provider could not be reached or refused the request; the send may be retried."""


@dataclass(frozen=True)
class OutboundMessage:
    channel: str
    to: str
    subject: str | None
    body: str
    message_id: str
    from_name: str
    reply_to: str


@dataclass(frozen=True)
class ProviderResult:
    status: Literal["submitted", "delivered", "simulated"]
    provider_ref: str


class ChannelAdapter(Protocol):
    mode: str

    def send(self, msg: OutboundMessage) -> ProviderResult: ...

    def find(self, message_id: str) -> bool: ...


def message_id_for(attempt_id: object, domain: str) -> str:
    """Deterministic Message-ID: the provider idempotency key for one send attempt."""
    return f"<{attempt_id}@{domain}>"


class SmtpEmailAdapter:
    mode = "LOCAL"

    def __init__(
        self, host: str, port: int, api_url: str, from_address: str = "outreach@aisw.local"
    ):
        self.host, self.port, self.api_url, self.from_address = host, port, api_url, from_address

    def send(self, msg: OutboundMessage) -> ProviderResult:
        email = EmailMessage()
        email["From"] = formataddr((msg.from_name, self.from_address))
        email["To"] = msg.to
        email["Subject"] = msg.subject or ""
        email["Message-ID"] = msg.message_id
        email["Reply-To"] = msg.reply_to
        email["List-Unsubscribe"] = f"<mailto:{msg.reply_to}?subject=unsubscribe>"
        email["X-AISW-Provider-Mode"] = self.mode
        email.set_content(msg.body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=TIMEOUT_S) as smtp:
                smtp.send_message(email)
        except (OSError, smtplib.SMTPException) as exc:
            raise AdapterError(f"SMTP send failed: {type(exc).__name__}") from exc
        return ProviderResult("submitted", msg.message_id)

    def find(self, message_id: str) -> bool:
        """True if the local inbox holds this Message-ID (delivery check and reconciliation)."""
        bare = message_id.strip("<>")
        query = urllib.parse.quote(f'message-id:"{bare}"')
        url = f"{self.api_url}/api/v1/search?query={query}"
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT_S) as resp:  # noqa: S310 (configured local URL)
                data = json.load(resp)
        except (OSError, urllib.error.URLError, ValueError) as exc:
            raise AdapterError(f"Mailpit lookup failed: {type(exc).__name__}") from exc
        return any(m.get("MessageID") == bare for m in data.get("messages", []))


class SimulatedAdapter:
    mode = "SIMULATED"

    def __init__(self, channel: str):
        self.channel = channel

    def send(self, msg: OutboundMessage) -> ProviderResult:
        return ProviderResult("simulated", f"sim-{self.channel}-{msg.message_id.strip('<>')}")

    def find(self, message_id: str) -> bool:
        return False


def adapter_for(channel: str, settings: Settings) -> ChannelAdapter:
    if channel == "email":
        return SmtpEmailAdapter(
            settings.smtp_host,
            settings.smtp_port,
            settings.mailpit_api_url,
            settings.mail_from_address,
        )
    if CHANNEL_MODES.get(channel) == "SIMULATED":
        return SimulatedAdapter(channel)
    raise ValueError(f"No outbound adapter for channel {channel}")
