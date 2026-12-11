"""Pure date rules for price facts and claims (EP-03: expired facts are never current)."""

from collections.abc import Iterable
from datetime import date
from typing import Protocol


class Dated(Protocol):
    valid_from: date
    valid_to: date | None


def is_current(valid_from: date, valid_to: date | None, on: date) -> bool:
    """valid_from and valid_to are both inclusive."""
    return valid_from <= on and (valid_to is None or on <= valid_to)


def current_price[T: Dated](prices: Iterable[T], on: date) -> T | None:
    current = [p for p in prices if is_current(p.valid_from, p.valid_to, on)]
    return max(current, key=lambda p: p.valid_from, default=None)
