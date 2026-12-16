"""Time handling: everything is UTC, and the API always says so.

SQLite (via SQLAlchemy) stores datetimes without a zone: an aware value is
written as its wall-clock fields and read back *naive*. Watify only ever
writes UTC, so a naive value read from the database is UTC. Without a marker
the API then returned strings like `2026-12-12T04:30:00`, which a browser
reads as local time (5.5 hours off in India).

`UtcDatetime` fixes that at the API boundary: use it for every datetime in
a response model and the JSON always carries an explicit `Z`.

`parse_schedule()` is the one place a client-supplied time is interpreted.
A time without a zone is refused rather than guessed, because a guess
(UTC? server local? IST?) silently moves a promotion by hours.
"""

from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def as_utc(value: datetime) -> datetime:
    """Return `value` as an aware UTC datetime (naive input is taken as UTC)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


# Response-model field type: serializes as e.g. "2026-12-12T04:30:00Z".
UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]


class ScheduleError(ValueError):
    """A client-supplied schedule could not be accepted. `code` is machine-readable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def parse_schedule(text: str) -> datetime:
    """Parse an ISO 8601 instant that carries a zone; return it as aware UTC.

    Accepts `2026-12-20T19:00:00+05:30`, `2026-12-20T13:30:00Z`, etc.
    Raises ScheduleError for anything else, including a time with no zone.
    """
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ScheduleError(
            "schedule_invalid",
            "schedule must be 'now' or an ISO 8601 date and time with a zone, "
            "for example 2026-12-20T19:00:00+05:30 or 2026-12-20T13:30:00Z",
        ) from None
    if parsed.tzinfo is None:
        raise ScheduleError(
            "schedule_needs_timezone",
            "schedule has no time zone offset; add one so the time is unambiguous "
            "(for IST write +05:30, for UTC write Z), for example 2026-12-20T19:00:00+05:30",
        )
    return parsed.astimezone(timezone.utc)
