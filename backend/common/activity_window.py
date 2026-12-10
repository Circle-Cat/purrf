"""Which days a work-activity count covers, by how far back it starts.

Activity is counted two ways. The last ``WINDOW_WEEKS`` weeks keep a record of
every event, so a range inside them is counted to the day. Older activity is
kept only as weekly totals, so a range that starts before the window is read
as every whole week it touches. Weeks run from Monday 00:00 UTC, and the
window starts on a Monday too: this week and the 11 before it.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

WINDOW_WEEKS = 12


def week_monday(day: date) -> date:
    """The Monday of the week a day falls in."""
    return day - timedelta(days=day.weekday())


def week_of(moment: datetime) -> date:
    """The Monday of the week a moment falls in, taken in UTC."""
    return week_monday(moment.astimezone(timezone.utc).date())


def window_start(today: date) -> date:
    """The first day counted to the day.

    The Monday ``WINDOW_WEEKS`` weeks back, counting this week as one.
    """
    return week_monday(today) - timedelta(weeks=WINDOW_WEEKS - 1)


def window_weeks(today: date) -> set[date]:
    """The Mondays of the window's weeks, this week's included."""
    first = window_start(today)
    return {first + timedelta(weeks=i) for i in range(WINDOW_WEEKS)}


def day_start(day: date) -> datetime:
    """00:00 UTC on a day."""
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def day_end(day: date) -> datetime:
    """The last moment of a day, UTC."""
    return datetime.combine(day, time.max, tzinfo=timezone.utc)


@dataclass(frozen=True)
class ActivityRange:
    """The days a count really covers.

    Attributes:
        first_day: First day counted.
        last_day: Last day counted.
        exact: True when counted to the day, from event records; False when
            read as whole weeks, ``first_day`` a Monday and ``last_day`` a
            Sunday.
    """

    first_day: date
    last_day: date
    exact: bool

    @property
    def start(self) -> datetime:
        """00:00 UTC on the first day."""
        return day_start(self.first_day)

    @property
    def end(self) -> datetime:
        """The last moment of the last day, UTC."""
        return day_end(self.last_day)

    @property
    def first_week(self) -> date:
        """Monday of the first week the range touches."""
        return week_monday(self.first_day)

    @property
    def last_week(self) -> date:
        """Monday of the last week the range touches."""
        return week_monday(self.last_day)


def resolve_range(first_day: date, last_day: date, today: date) -> ActivityRange:
    """The days a count for the days asked for will cover.

    Args:
        first_day: First day asked for.
        last_day: Last day asked for.
        today: Today's UTC date.

    Returns:
        ActivityRange: The days themselves, counted to the day, when the first
        is inside the window; otherwise every whole week they touch.
    """
    if first_day >= window_start(today):
        return ActivityRange(first_day, last_day, exact=True)
    return whole_weeks(first_day, last_day)


def whole_weeks(first_day: date, last_day: date) -> ActivityRange:
    """Every whole week the days touch, Monday to Sunday."""
    return ActivityRange(
        week_monday(first_day),
        week_monday(last_day) + timedelta(days=6),
        exact=False,
    )


@dataclass(frozen=True)
class SplitRange:
    """A range read partly from weekly totals and partly from event records.

    For sources whose records reach Redis as they happen, so that the window's
    days are always read from Redis and the totals only stand in for the
    weeks before the window.

    Attributes:
        covered: The days the count covers. It starts on a Monday when any of
            it is read from the totals, and ends on a Sunday when all of it is.
        weeks: Mondays of the first and last week read from the totals, or
            None when the range starts inside the window.
        recent: The days read from event records, or None when the range ends
            before the window.
    """

    covered: ActivityRange
    weeks: tuple[date, date] | None
    recent: ActivityRange | None


def split_at_window(first_day: date, last_day: date, today: date) -> SplitRange:
    """Split the days asked for into the weeks before the window and the days
    inside it.

    Args:
        first_day: First day asked for.
        last_day: Last day asked for.
        today: Today's UTC date.

    Returns:
        SplitRange: Inside the window, the days themselves from records.
        Ending before it, every whole week the days touch from the totals.
        Across its start, whole weeks from the totals up to the week before
        the window, then the window's days up to ``last_day`` from records.
    """
    cutoff = window_start(today)
    if first_day >= cutoff:
        days = ActivityRange(first_day, last_day, exact=True)
        return SplitRange(covered=days, weeks=None, recent=days)
    if last_day < cutoff:
        whole = whole_weeks(first_day, last_day)
        return SplitRange(
            covered=whole, weeks=(whole.first_week, whole.last_week), recent=None
        )
    return SplitRange(
        covered=ActivityRange(week_monday(first_day), last_day, exact=False),
        weeks=(week_monday(first_day), cutoff - timedelta(weeks=1)),
        recent=ActivityRange(cutoff, last_day, exact=True),
    )
