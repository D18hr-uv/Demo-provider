"""P8-03 slot engine: local working hours → UTC slots, DST-correct, holidays, buffers, notice."""

from datetime import UTC, date, datetime, timedelta

from app.modules.scheduling.slots import ScheduleSpec, free_slots

WEEKDAYS = {d: [["09:00", "10:00"]] for d in ("mon", "tue", "wed", "thu", "fri")}


def spec(**kw: object) -> ScheduleSpec:
    base: dict[str, object] = {
        "timezone": "Europe/London",
        "weekly": WEEKDAYS,
        "holidays": [],
        "buffer_minutes": 0,
        "min_notice_minutes": 0,
        "booking_window_days": 30,
        "max_concurrent": 1,
    }
    return ScheduleSpec(**{**base, **kw})  # type: ignore[arg-type]


def test_dst_change_moves_utc_time() -> None:
    now = datetime(2027, 3, 21, 12, tzinfo=UTC)
    slots = free_slots(spec(), 30, [], now, days=9)
    before = [s for s in slots if s.date() == date(2027, 3, 22)]
    after = [s for s in slots if s.date() == date(2027, 3, 29)]
    assert before[0] == datetime(2027, 3, 22, 9, tzinfo=UTC)  # GMT
    assert after[0] == datetime(2027, 3, 29, 8, tzinfo=UTC)  # BST
    assert all(s.tzinfo is UTC for s in slots)


def test_nonexistent_local_time_is_never_offered() -> None:
    sunday = {"sun": [["01:00", "04:00"]]}
    now = datetime(2027, 3, 13, 12, tzinfo=UTC)
    slots = free_slots(spec(timezone="America/New_York", weekly=sunday), 30, [], now, days=2)
    local = [s.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York")) for s in slots]
    assert all(not (x.hour == 2) for x in local)
    assert len(slots) == len(set(slots))


def test_holiday_is_skipped() -> None:
    now = datetime(2027, 1, 10, 12, tzinfo=UTC)
    slots = free_slots(spec(holidays=[date(2027, 1, 11)]), 30, [], now, days=3)
    assert {s.date() for s in slots} == {date(2027, 1, 12)}


def test_busy_and_buffer_block_neighbours() -> None:
    now = datetime(2027, 1, 10, 12, tzinfo=UTC)
    busy = [(datetime(2027, 1, 11, 9, tzinfo=UTC), datetime(2027, 1, 11, 9, 30, tzinfo=UTC))]
    plain = free_slots(spec(), 30, busy, now, days=2)
    assert datetime(2027, 1, 11, 9, 30, tzinfo=UTC) in plain
    padded = free_slots(spec(buffer_minutes=10), 30, busy, now, days=2)
    assert datetime(2027, 1, 11, 9, 30, tzinfo=UTC) not in padded
    assert datetime(2027, 1, 11, 9, tzinfo=UTC) not in plain


def test_capacity_allows_parallel_sessions() -> None:
    now = datetime(2027, 1, 10, 12, tzinfo=UTC)
    busy = [(datetime(2027, 1, 11, 9, tzinfo=UTC), datetime(2027, 1, 11, 9, 30, tzinfo=UTC))]
    slots = free_slots(spec(max_concurrent=2), 30, busy, now, days=2)
    assert datetime(2027, 1, 11, 9, tzinfo=UTC) in slots


def test_notice_and_window_edges() -> None:
    now = datetime(2027, 1, 11, 8, 45, tzinfo=UTC)
    slots = free_slots(spec(min_notice_minutes=30), 30, [], now, days=2)
    assert slots[0] == datetime(2027, 1, 11, 9, 30, tzinfo=UTC)
    short = free_slots(spec(booking_window_days=1), 30, [], now, days=10)
    assert max(short) < now + timedelta(days=1)


def test_duration_must_fit_inside_hours() -> None:
    now = datetime(2027, 1, 10, 12, tzinfo=UTC)
    slots = free_slots(spec(), 60, [], now, days=2)
    assert slots == [datetime(2027, 1, 11, 9, tzinfo=UTC)]
