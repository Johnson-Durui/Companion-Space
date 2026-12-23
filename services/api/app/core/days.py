"""The student's day.

Times are stored in UTC. A day of study is a day on the student's clock: it begins and ends at
midnight where they are. For the app on their own computer that is the computer's time zone; in a
container it is the zone named in the `TZ` environment variable.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo

ZONE: tzinfo | None = None  # None: the time zone of this computer


def _moment(value: datetime | str) -> datetime:
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def local_day(value: datetime | str) -> date:
    """The student's calendar day at a stored moment; a time without a zone is UTC."""
    return _moment(value).astimezone(ZONE).date()


def today() -> date:
    return local_day(datetime.now(timezone.utc))


def day_start(day: date) -> str:
    """The first moment of a local day in the form in which times are stored, for comparisons in SQL."""
    midnight = datetime.combine(day, time.min)
    return (midnight.replace(tzinfo=ZONE) if ZONE else midnight).astimezone(timezone.utc).isoformat()


def day_span(first: date, last: date | None = None) -> tuple[str, str]:
    """Start and end of one or more local days: `start <= stored time < end`."""
    return day_start(first), day_start((last or first) + timedelta(days=1))
