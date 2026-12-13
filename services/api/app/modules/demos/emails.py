"""Booking emails (confirmation, reminder, rescheduled, cancelled) through the P7 email adapter.

Queued as a ``demo.email`` task in the caller's transaction; the worker sends it outside any DB
transaction. The Message-ID is derived from the notification id, so a retry after an unknown
outcome looks the message up in Mailpit instead of sending again. Each email carries a freshly
minted personal invite, so no raw join token is ever stored."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.adapters.channels import AdapterError, OutboundMessage
from app.core.config import get_settings
from app.modules.conversations import suppression
from app.modules.conversations.dispatcher import AdapterFactory, default_adapter
from app.modules.demos import invites, lifecycle, service
from app.modules.demos.models import TERMINAL_SESSION, DemoConfig, DemoNotification, DemoSession
from app.modules.orchestration import tasks
from app.modules.scheduling.models import Booking

EMAIL_TASK = "demo.email"
DONE = ("sent", "skipped", "failed")
SUBJECTS = {
    "confirm": "Your demo is booked: {demo}",
    "reminder": "Reminder: your demo starts in 24 hours — {demo}",
    "rescheduled": "Your demo has a new time: {demo}",
    "cancelled": "Your demo was cancelled: {demo}",
}


def suppressed(db: Session, tenant_id: uuid.UUID, address: str) -> bool:
    return suppression.is_suppressed(db, tenant_id, "email", [suppression.match_key(address)])


def queue(db: Session, session: DemoSession, kind: str) -> DemoNotification | None:
    """Queue an email to the booked attendee. Nothing is queued if they opted out."""
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    if booking is None or suppressed(db, session.tenant_id, booking.attendee_email):
        return None
    n = DemoNotification(
        tenant_id=session.tenant_id,
        session_id=session.id,
        kind=kind,
        to_address=booking.attendee_email,
        to_timezone=booking.attendee_timezone,
    )
    db.add(n)
    db.flush()
    tasks.enqueue(db, session.tenant_id, EMAIL_TASK, n.id)
    return n


def message_id(notification_id: uuid.UUID) -> str:
    return f"<{notification_id}@{get_settings().mail_domain}>"


def _published_name(db: Session, session: DemoSession, demo: DemoConfig) -> str:
    from app.modules.demos.sessions import published

    return str(published(db, demo, session.demo_version)["name"])


def _body(
    db: Session, n: DemoNotification, session: DemoSession, demo: DemoConfig, link: str | None
) -> str:
    from app.modules.demos.sessions import local_label, published

    snap = published(db, demo, session.demo_version)
    name = snap["name"]
    when = local_label(session.start_at, n.to_timezone)
    utc = session.start_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    business = str(snap.get("business_name") or service.business_name(db, demo))
    lines = {
        "confirm": f'Your demo "{name}" with {business} is booked for {when} ({utc}).',
        "reminder": f'Your demo "{name}" with {business} starts at {when} ({utc}).',
        "rescheduled": f'Your demo "{name}" with {business} now starts at {when} ({utc}).',
        "cancelled": f'Your demo "{name}" with {business} on {when} was cancelled.',
    }
    parts = [lines[n.kind]]
    if link:
        parts.append(f"Join here: {link}")
        parts.append("Use the same link to change the time or cancel.")
        recording = (snap.get("policies") or {}).get("recording", False)
        parts.append(
            f"About your host: {snap['disclosure']} "
            + ("This session is recorded." if recording else "Recording is off.")
        )
    return "\n\n".join(parts)


def _record(engine: Engine, notification_id: uuid.UUID, status: str, reason: str | None) -> None:
    with Session(engine) as db, db.begin():
        n = db.scalar(
            select(DemoNotification).where(DemoNotification.id == notification_id).with_for_update()
        )
        if n is None or n.status in DONE:
            return
        n.status, n.skip_reason = status, reason
        if status == "sent":
            n.sent_at, n.provider_ref = datetime.now(UTC), message_id(n.id)
            session = db.get(DemoSession, n.session_id)
            if session is not None:
                lifecycle.event(db, session, f"email.{n.kind}", "system", {"mode": "LOCAL"})


def dispatch(
    engine: Engine, notification_id: uuid.UUID, adapter_factory: AdapterFactory | None = None
) -> str:
    adapter = (adapter_factory or default_adapter)("email")
    mid = message_id(notification_id)
    with Session(engine) as db:
        n = db.get(DemoNotification, notification_id)
        if n is None:
            return "missing"
        if n.status in DONE:
            return n.status
        unknown = n.status == "submitting"
    if unknown and adapter.find(mid):  # AdapterError: stays submitting and is retried
        _record(engine, notification_id, "sent", None)
        return "sent"
    with Session(engine) as db, db.begin():
        n = db.scalar(
            select(DemoNotification).where(DemoNotification.id == notification_id).with_for_update()
        )
        assert n is not None
        if n.status in DONE:
            return n.status
        session = db.get(DemoSession, n.session_id)
        demo = db.get(DemoConfig, session.demo_config_id) if session else None
        if session is None or demo is None:
            n.status, n.skip_reason = "skipped", "SESSION_GONE"
            return "skipped"
        if suppressed(db, n.tenant_id, n.to_address):
            n.status, n.skip_reason = "skipped", "SUPPRESSED"
            return "skipped"
        if n.kind != "cancelled" and session.status in TERMINAL_SESSION:
            n.status, n.skip_reason = "skipped", "SESSION_ENDED"
            return "skipped"
        link = None
        if n.kind != "cancelled":
            _, raw = invites.create_invite(
                db, session, "attendee", "Email link", 5, session.end_at + timedelta(minutes=60)
            )
            link = f"{get_settings().public_web_url.rstrip('/')}{invites.join_path(raw)}"
        outbound = OutboundMessage(
            channel="email",
            to=n.to_address,
            subject=SUBJECTS[n.kind].format(demo=_published_name(db, session, demo)),
            body=_body(db, n, session, demo, link),
            message_id=mid,
            from_name=service.business_name(db, demo),
            reply_to=get_settings().mail_from_address,
        )
        n.status = "submitting"
    try:
        adapter.send(outbound)
    except AdapterError:
        raise  # stays submitting: the retry reconciles before sending again
    _record(engine, notification_id, "sent", None)
    return "sent"


def fail(engine: Engine, notification_id: uuid.UUID) -> None:
    _record(engine, notification_id, "failed", "SEND_FAILED")
