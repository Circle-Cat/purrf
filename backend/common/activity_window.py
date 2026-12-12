"""Which days a work-activity count covers, by where the range falls.

Activity is counted two ways. The last ``WINDOW_WEEKS`` weeks keep a record of
every event, so their days are counted to the day. Older activity is kept
only as weekly totals, so weeks before the window are read whole. A range
across the window start adds the two (see ``split_at_window``). A source
whose records cannot count the window's days may read them as whole weeks
too (code does, when its GitHub event sets are stale). Weeks run
from Monday 00:00 UTC, and the window starts on a Monday too: this week and
the 11 before it.

A range is asked for as two moments, the first and last of its days in the
asker's time zone (see ``split_moments``). Records kept with the moment they
happened are counted between those moments; records kept by UTC day, and the
weekly totals, count as happening at 00:00 UTC on their day.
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
            any of it is read as whole weeks, ``first_day`` then a Monday.
        opens: The first moment counted, when not 00:00 UTC on the first day.
        closes: The last moment counted, when not the last of the last day.

    ``first_day`` and ``last_day`` are the UTC days whose 00:00 falls between
    ``start`` and ``end``, the days read from records kept by day. Days read
    as whole weeks have no moments of their own.
    """

    first_day: date
    last_day: date
    exact: bool
    opens: datetime | None = None
    closes: datetime | None = None

    @property
    def start(self) -> datetime:
        """The first moment counted: 00:00 UTC on the first day unless opened
        earlier."""
        return self.opens or day_start(self.first_day)

    @property
    def end(self) -> datetime:
        """The last moment counted: the end of the last day, UTC, unless
        closed earlier."""
        return self.closes or day_end(self.last_day)

    @property
    def first_week(self) -> date:
        """Monday of the first week the range touches."""
        return week_monday(self.first_day)

    @property
    def last_week(self) -> date:
        """Monday of the last week the range touches."""
        return week_monday(self.last_day)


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


def split_moments(start: datetime, end: datetime, today: date) -> SplitRange:
    """Split the moments asked for into the weeks before the window and the
    time inside it.

    A day or week kept as a total counts when 00:00 UTC on it falls between
    the moments, so the days are those from the first such midnight to the
    UTC day ``end`` falls on, split as ``split_at_window`` splits them. Time
    inside the window keeps the moments asked for, with ``start`` brought up
    to the window's first moment, before which records are trimmed.

    Args:
        start: First moment asked for, in any zone.
        end: Last moment asked for, in any zone.
        today: Today's UTC date.

    Returns:
        SplitRange: As ``split_at_window`` gives it for those days, its
        ranges inside the window opening and closing at the moments. The
        days are empty, the first after the last, when no midnight falls
        between the moments.
    """
    first_day = start.astimezone(timezone.utc).date()
    if day_start(first_day) < start:
        first_day += timedelta(days=1)
    last_day = end.astimezone(timezone.utc).date()
    split = split_at_window(first_day, last_day, today)
    opens = max(start, day_start(window_start(today)))
    if split.weeks is None:
        days = ActivityRange(first_day, last_day, exact=True, opens=opens, closes=end)
        return SplitRange(covered=days, weeks=None, recent=days)
    if split.recent is None:
        return split
    return SplitRange(
        covered=ActivityRange(
            split.covered.first_day, last_day, exact=False, closes=end
        ),
        weeks=split.weeks,
        recent=ActivityRange(split.recent.first_day, last_day, exact=True, closes=end),
    )
