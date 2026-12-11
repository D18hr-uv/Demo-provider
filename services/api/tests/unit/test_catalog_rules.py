"""FR-BIZ-002 / EP-03: expired prices and claims are never current facts."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.modules.catalog.rules import current_price, is_current

D = date(2026, 6, 15)


def test_is_current_boundaries() -> None:
    assert is_current(date(2026, 6, 15), None, D)
    assert is_current(date(2026, 1, 1), date(2026, 6, 15), D)  # valid_to is inclusive
    assert not is_current(date(2026, 1, 1), date(2026, 6, 14), D)
    assert not is_current(date(2026, 6, 16), None, D)


@dataclass
class P:
    valid_from: date
    valid_to: date | None
    amount: Decimal


def test_current_price_none_when_only_expired() -> None:
    assert current_price([P(date(2025, 1, 1), date(2025, 12, 31), Decimal("1"))], D) is None


def test_current_price_prefers_latest_start() -> None:
    old = P(date(2026, 1, 1), None, Decimal("1"))
    new = P(date(2026, 6, 1), None, Decimal("2"))
    future = P(date(2026, 7, 1), None, Decimal("3"))
    assert current_price([old, future, new], D) is new
