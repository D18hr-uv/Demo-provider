import re
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.scheduling.slots import DAYS

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")


def valid_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError("Unknown timezone. Use an IANA name such as Europe/London.") from e
    return value


class AvailabilityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str
    weekly: dict[str, list[list[str]]] = Field(default_factory=dict)
    holidays: list[date] = Field(default_factory=list, max_length=100)
    buffer_minutes: int = Field(default=10, ge=0, le=120)
    min_notice_minutes: int = Field(default=240, ge=0, le=10080)
    booking_window_days: int = Field(default=30, ge=1, le=90)
    max_concurrent: int = Field(default=1, ge=1, le=20)

    _tz = field_validator("timezone")(valid_timezone)

    @field_validator("weekly")
    @classmethod
    def _weekly(cls, value: dict[str, list[list[str]]]) -> dict[str, list[list[str]]]:
        for day, ranges in value.items():
            if day not in DAYS:
                raise ValueError(f"Unknown day '{day}'. Use mon … sun.")
            if len(ranges) > 4:
                raise ValueError("At most four time ranges per day.")
            for r in ranges:
                if len(r) != 2 or not all(_HHMM.match(x) for x in r):
                    raise ValueError("Times must look like 09:00.")
                if r[0] >= r[1]:
                    raise ValueError("Each range must end after it starts.")
        return value
