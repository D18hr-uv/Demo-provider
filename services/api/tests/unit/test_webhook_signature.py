"""P7-05 inbound webhook authentication: HMAC signature + replay window."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import AppError
from app.modules.conversations.inbound import sign, verify

NOW = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
TS = str(int(NOW.timestamp()))
BODY = b'{"event_id":"e1"}'


def test_valid_signature_passes() -> None:
    verify("k", TS, sign("k", TS, BODY), BODY, NOW)


@pytest.mark.parametrize(
    ("ts", "sig", "body"),
    [
        (TS, "deadbeef", BODY),
        (TS, None, BODY),
        (None, "x", BODY),
        (TS, sign("other-key", TS, BODY), BODY),
        (TS, sign("k", TS, BODY), b'{"event_id":"e2"}'),
        ("not-a-number", "x", BODY),
    ],
)
def test_bad_signature_rejected(ts: str | None, sig: str | None, body: bytes) -> None:
    with pytest.raises(AppError) as exc:
        verify("k", ts, sig, body, NOW)
    assert exc.value.status_code == 401 and exc.value.code == "WEBHOOK_UNAUTHENTICATED"


def test_stale_timestamp_rejected() -> None:
    old = str(int((NOW - timedelta(minutes=6)).timestamp()))
    with pytest.raises(AppError):
        verify("k", old, sign("k", old, BODY), BODY, NOW)
