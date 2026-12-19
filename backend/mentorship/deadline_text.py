"""A mentorship deadline as words, on the clock of the person reading it."""

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Where a reader with no usable timezone on file is assumed to be. Most
# mentors are in North America, and ``users.timezone`` is a free-form string
# column with no enum behind it, so "not a resolvable IANA zone" includes
# empty, misspelled and outright invented values.
#
# Getting this wrong costs the reader a conversion, not the deadline: the
# zone is always named, so a Shanghai mentor whose profile is blank reads
# "8:59 AM (America/Los_Angeles)" -- the same instant as their own 11:59 PM.
FALLBACK_TIMEZONE = "America/Los_Angeles"


def reader_zone(timezone_name: str | None) -> ZoneInfo:
    """The reader's timezone, or the fallback when it does not resolve.

    Args:
        timezone_name (str | None): ``users.timezone``, unvalidated.

    Returns:
        ZoneInfo: A usable zone. Never raises -- an unresolvable zone must
            not stop the message, only shift which clock it is stated on.
    """
    if timezone_name:
        try:
            return ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return ZoneInfo(FALLBACK_TIMEZONE)


def format_deadline(instant: datetime, zone: ZoneInfo) -> str:
    """ "September 30, 2026, at 11:59 PM (Asia/Shanghai)".

    Rendered to the minute with the zone named, because being off by a few
    hours here makes someone miss the registration window.
    """
    local = instant.astimezone(zone)
    hour = local.hour % 12 or 12
    meridiem = "AM" if local.hour < 12 else "PM"
    return (
        f"{local.strftime('%B')} {local.day}, {local.year}, "
        f"at {hour}:{local.strftime('%M')} {meridiem} ({zone.key})"
    )
