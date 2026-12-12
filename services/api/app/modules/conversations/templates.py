"""P7-03 email draft template and the fixed opt-out footer added to every email sent."""

from dataclasses import dataclass

FOOTER_MARK = "\n\n--\n"


@dataclass(frozen=True)
class EmailDraft:
    subject: str
    body: str


def _first(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else name


def draft_email(
    contact_name: str, sender_name: str, business_name: str, company_name: str | None
) -> EmailDraft:
    return EmailDraft(
        subject=f"{business_name} for {company_name or 'your team'}",
        body=f"Hi {_first(contact_name)},\n\n\n\n— {sender_name}, {business_name}",
    )


def footer(business_name: str) -> str:
    return (
        f"You are receiving this email from {business_name}. "
        "Reply STOP to opt out of further messages."
    )


def finalize(body: str, business_name: str) -> str:
    """The exact text that is sent: the body plus the opt-out footer (added once)."""
    if body.endswith(footer(business_name)):
        return body
    return f"{body.rstrip()}{FOOTER_MARK}{footer(business_name)}"
