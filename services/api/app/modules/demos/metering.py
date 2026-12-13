"""P10-06 usage for one demo session, recorded once when it ends (keys are per session)."""

import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent, DemoParticipant, DemoSession
from app.modules.usage import service as usage


def _minutes(session: DemoSession, p: DemoParticipant) -> int:
    end = p.left_at or session.ended_at
    start = max(p.joined_at, session.started_at) if session.started_at else p.joined_at
    if end is None or end <= start:
        return 0
    return math.ceil((end - start).total_seconds() / 60)


def meter_session(db: Session, session: DemoSession) -> None:
    """Only a session that went live costs anything. Safe to call again: nothing doubles."""
    if session.started_at is None or session.ended_at is None:
        return
    sid = str(session.id)
    mode = session.provider_mode if session.provider_mode != "PLANNED" else "LOCAL"
    db.flush()
    people = db.scalars(select(DemoParticipant).where(DemoParticipant.session_id == session.id))
    minutes = sum(_minutes(session, p) for p in people)
    answers = [
        e.data_redacted
        for e in db.scalars(
            select(DemoEvent).where(
                DemoEvent.session_id == session.id, DemoEvent.event_type == "answer.given"
            )
        )
    ]
    answered = sum(1 for a in answers if not a.get("abstained"))
    abstained = len(answers) - answered
    rows: list[tuple[str, str, str, int, dict[str, Any]]] = [
        ("demo.session", "demo-host", "session", 1, {"status": session.status}),
        ("meeting.participant_minutes", "livekit", "minute", minutes, {}),
        (
            "ai.answer",
            "local-retrieval",
            "answer",
            answered,
            {"abstained": abstained},
        ),
    ]
    for feature, provider, unit, qty, meta in rows:
        if qty <= 0:
            continue
        usage.record(
            db,
            session.tenant_id,
            feature,
            provider,
            mode,
            unit,
            qty,
            f"{feature}:{sid}",
            source_ref=sid,
            metadata=meta,
            now=session.ended_at,
        )
