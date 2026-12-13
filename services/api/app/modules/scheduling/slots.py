"""P8-03 slot engine. Working hours are local wall-clock times in the schedule's timezone; every
slot is returned in UTC. Local times that do not exist (spring-forward gap) are never offered;
ambiguous ones (fall-back) use their first occurrence."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
GRID_MINUTES = 30


@dataclass(frozen=True)
class ScheduleSpec:
    timezone: str
    weekly: dict[str, list[list[str]]]
    holidays: Sequence[date]
    buffer_minutes: int
    min_notice_minutes: int
    booking_window_days: int
    max_concurrent: int


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _local_to_utc(day: date, minute: int, tz: ZoneInfo) -> datetime | None:
    naive = datetime.combine(day, time(minute // 60, minute % 60))
    aware = naive.replace(tzinfo=tz, fold=0)
    utc = aware.astimezone(UTC)
    if utc.astimezone(tz).replace(tzinfo=None) != naive:
        return None  # inside a DST gap: this wall-clock time does not happen
    return utc


def overlapping(
    start: datetime, end: datetime, busy: Sequence[tuple[datetime, datetime]], buffer: timedelta
) -> int:
    return sum(1 for b_start, b_end in busy if b_start < end + buffer and b_end > start - buffer)


def free_slots(
    spec: ScheduleSpec,
    duration_minutes: int,
    busy: Sequence[tuple[datetime, datetime]],
    now: datetime,
    days: int | None = None,
) -> list[datetime]:
    tz = ZoneInfo(spec.timezone)
    duration = timedelta(minutes=duration_minutes)
    buffer = timedelta(minutes=spec.buffer_minutes)
    earliest = now + timedelta(minutes=spec.min_notice_minutes)
    latest = now + timedelta(days=spec.booking_window_days)
    holidays = set(spec.holidays)
    first = now.astimezone(tz).date()
    span = min(days if days is not None else spec.booking_window_days, spec.booking_window_days)
    out: list[datetime] = []
    for offset in range(span + 1 if days is None else span):
        day = first + timedelta(days=offset)
        if day in holidays:
            continue
        for start_s, end_s in spec.weekly.get(DAYS[day.weekday()], []):
            minute, close = _minutes(start_s), _minutes(end_s)
            while minute + duration_minutes <= close:
                start = _local_to_utc(day, minute, tz)
                minute += GRID_MINUTES
                if start is None or start < earliest or start + duration > latest:
                    continue
                if overlapping(start, start + duration, busy, buffer) >= spec.max_concurrent:
                    continue
                out.append(start)
    return sorted(set(out))
