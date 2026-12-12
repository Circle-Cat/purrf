"""Weekly totals of Google Meet time, kept in Postgres.

Recent meetings stay in Redis with their attendance; older weeks are read from
these totals (see ``backend.common.activity_window``). After every calendar
pull, everything Redis holds is counted again. The window's weeks are written
over, so attendance that arrives late still lands in its week. Weeks before
the window only ever grow: each count is kept where it is larger than the one
stored. Redis stops holding those weeks whole once they are trimmed, and a
pull reaching back cannot bring all of them back (Google keeps attendance 180
days, skips cancelled events, and only members still in the directory have
their own calendars pulled), so writing them over would lose what was counted
before. A backfill still adds rows the totals lack, such as a calendar put
back on the list; in a week the totals already hold, it only replaces the row
when it brings back more time than was counted.

From the run after the first count on, once the totals are written, meetings
before the window are deleted from Redis, but only where the totals hold their
person, calendar and week; anything else stays to be counted. The first count
leaves Redis whole, so its totals can be checked against it before anything is
gone.

A meeting is counted the way meeting hours are read from Redis: it needs
attendance records and stored event details, its time is each record's leave
minus join added up, and it falls in the week it starts (UTC). Only calendars
in the calendar index count, so meetings still stored under a calendar taken
off the list are not counted twice once they are pulled again as personal.
"""

import asyncio
import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.activity_window import (
    day_start,
    week_monday,
    week_of,
    window_start,
)
from backend.common.constants import (
    GOOGLE_CALENDAR_EVENT_DETAIL_KEY,
    GOOGLE_CALENDAR_LIST_INDEX_KEY,
    GOOGLE_CALENDAR_USER_EVENTS_KEY,
    GOOGLE_EVENT_ATTENDANCE_KEY,
)
from backend.repository.meeting_weekly_stats_repository import MeetingWeekCounts

EVENTS_INDEX_PATTERN = GOOGLE_CALENDAR_USER_EVENTS_KEY.format(calendar_id="*", ldap="*")
# Redis commands sent per round trip when trimming.
_TRIM_BATCH = 500
_EVENTS_INDEX = re.compile(
    r"^calendar:(?P<calendar>[^:]+):user:(?P<ldap>[^:]+):events$"
)


def _decodes(value: str | None) -> bool:
    """Whether stored event details are there and read as non-empty JSON."""
    if not value:
        return False
    try:
        return bool(json.loads(value))
    except json.JSONDecodeError:
        return False


def _attended_seconds(members: set[str]) -> tuple[bool, float]:
    """Whether any attendance record decodes, and the time the records cover."""
    attended = False
    seconds = 0.0
    for member in members:
        try:
            record = json.loads(member)
        except json.JSONDecodeError:
            continue
        attended = True
        if "join_time" in record and "leave_time" in record:
            join = datetime.fromisoformat(record["join_time"])
            leave = datetime.fromisoformat(record["leave_time"])
            seconds += (leave - join).total_seconds()
    return attended, seconds


class MeetingWeeklyCounter:
    """Counts Meet time per person, calendar and week."""

    def __init__(
        self,
        logger,
        redis_client,
        meeting_weekly_stats_repository,
        today: Callable[[], date] | None = None,
    ):
        """
        Args:
            logger: The logger instance for logging messages.
            redis_client: Redis client with decoded responses.
            meeting_weekly_stats_repository: MeetingWeeklyStatsRepository.
            today: Returns today's UTC date; for tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.meeting_weekly_stats_repository = meeting_weekly_stats_repository
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    async def recount(self, session: AsyncSession) -> dict:
        """Write the window's weeks again and add to the weeks before it.

        Args:
            session (AsyncSession): A session this call commits.

        Returns:
            dict: How many weeks and rows were written and how many stored
            meetings were trimmed, for the job's log.
        """
        today = self.today()
        cutoff = window_start(today)
        first_run = not await self.meeting_weekly_stats_repository.has_rows(session)
        # End the read before the Redis count, which can take a while while
        # Redis still holds every week, so the connection does not sit idle
        # in a transaction.
        await session.commit()
        rows = await asyncio.to_thread(self.count_meetings)
        weeks = {
            cutoff + timedelta(weeks=i)
            for i in range((week_monday(today) - cutoff).days // 7 + 1)
        }
        recent = [row for row in rows if row.week_start >= cutoff]
        older = [row for row in rows if row.week_start < cutoff]
        # A meeting can start after this week, from a pull ending in the future.
        weeks |= {row.week_start for row in recent}
        await self.meeting_weekly_stats_repository.replace_weeks(session, weeks, recent)
        await self.meeting_weekly_stats_repository.keep_larger(session, older)
        await session.commit()
        self.logger.info(
            "Meeting weekly counts: wrote %d rows over the window's %d weeks and "
            "kept the larger of %d rows before it%s",
            len(recent),
            len(weeks),
            len(older),
            " (first run)" if first_run else "",
        )
        report = {
            "weeks": len(weeks),
            "rows": len(recent),
            "older_rows": len(older),
            "first_run": first_run,
        }
        if first_run:
            return {**report, "trimmed": 0, "not_in_totals": 0}
        held = await self.meeting_weekly_stats_repository.held_weeks(session, cutoff)
        await session.commit()
        trimmed, left = await asyncio.to_thread(self.trim_before, cutoff, held)
        return {**report, "trimmed": trimmed, "not_in_totals": left}

    def trim_before(
        self, cutoff: date, held: set[tuple[str, str, date]]
    ) -> tuple[int, int]:
        """Delete from Redis the stored meetings that start before ``cutoff``
        and that the weekly totals hold.

        A stored meeting is one person's entry in one calendar's events index.
        It goes when the totals have a row for its person, calendar and week;
        any other stays, to be counted. With it go the person's attendance
        for that instance, once no other events index of theirs holds it
        (attendance is kept per person, not per calendar), and the event's
        details, once no events index of any calendar holds an instance of it. Attendance and details are deleted
        before the index entries, so a trim cut short leaves entries a later
        run finds again rather than keys nothing points to.

        Args:
            cutoff: The first day kept; the window's first Monday.
            held: ``(ldap, calendar_id, week_start)`` of the totals' rows.

        Returns:
            tuple[int, int]: Entries deleted, and entries before ``cutoff``
            left because the totals have no row for them.
        """
        cutoff_ts = int(day_start(cutoff).timestamp())
        calendars = set(self.redis_client.hgetall(GOOGLE_CALENDAR_LIST_INDEX_KEY) or {})
        indexes = self._indexes()
        if not indexes:
            return 0, 0

        pipe = self.redis_client.pipeline(transaction=False)
        for key, _, _ in indexes:
            pipe.zrange(key, 0, -1, withscores=True)
        trim: dict[tuple[str, str], list[str]] = {}
        stay: set[tuple[str, str]] = set()
        left = 0
        for (key, calendar, ldap), members in zip(indexes, pipe.execute()):
            for event_id, score in members:
                if calendar not in calendars or score >= cutoff_ts:
                    stay.add((event_id, ldap))
                    continue
                week = week_of(datetime.fromtimestamp(score, timezone.utc))
                if (ldap, calendar, week) in held:
                    trim.setdefault((key, ldap), []).append(event_id)
                else:
                    stay.add((event_id, ldap))
                    left += 1
        if not trim:
            return 0, left

        staying_series = {event_id.split("_")[0] for event_id, _ in stay}
        gone_series = {
            event_id.split("_")[0] for members in trim.values() for event_id in members
        } - staying_series
        commands = [
            ("delete", GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id=e, ldap=ldap))
            for (_, ldap), members in trim.items()
            for e in members
            if (e, ldap) not in stay
        ]
        commands += [
            ("delete", GOOGLE_CALENDAR_EVENT_DETAIL_KEY.format(event_id=series))
            for series in gone_series
        ]
        commands += [("zrem", key, *members) for (key, _), members in trim.items()]
        for start in range(0, len(commands), _TRIM_BATCH):
            pipe = self.redis_client.pipeline(transaction=False)
            for name, *args in commands[start : start + _TRIM_BATCH]:
                getattr(pipe, name)(*args)
            pipe.execute()

        count = sum(len(members) for members in trim.values())
        self.logger.info(
            "Meeting weekly counts: trimmed %d stored meetings before %s from "
            "Redis; left %d the totals do not hold",
            count,
            cutoff,
            left,
        )
        return count, left

    def _indexes(self) -> list[tuple[str, str, str]]:
        """(key, calendar, ldap) of every events index."""
        indexes = []
        for key in self.redis_client.scan_iter(match=EVENTS_INDEX_PATTERN, count=1000):
            match = _EVENTS_INDEX.match(key)
            if match:
                indexes.append((key, match["calendar"], match["ldap"]))
        return indexes

    def count_meetings(self) -> list[MeetingWeekCounts]:
        """Meet time per person, calendar and week, from everything in Redis.

        Returns:
            list[MeetingWeekCounts]: One row per person, calendar and week
            with any meeting attended.
        """
        calendars = set(self.redis_client.hgetall(GOOGLE_CALENDAR_LIST_INDEX_KEY) or {})
        indexes = [index for index in self._indexes() if index[1] in calendars]
        if not indexes:
            return []

        pipe = self.redis_client.pipeline(transaction=False)
        for key, _, _ in indexes:
            pipe.zrange(key, 0, -1, withscores=True)
        held = [
            (calendar, ldap, event_id, score)
            for (_, calendar, ldap), members in zip(indexes, pipe.execute())
            for event_id, score in members
        ]
        if not held:
            return []

        base_ids = list({event_id.split("_")[0] for _, _, event_id, _ in held})
        pipe = self.redis_client.pipeline(transaction=False)
        for base_id in base_ids:
            pipe.get(GOOGLE_CALENDAR_EVENT_DETAIL_KEY.format(event_id=base_id))
        described = {
            base_id
            for base_id, detail in zip(base_ids, pipe.execute())
            if _decodes(detail)
        }

        pipe = self.redis_client.pipeline(transaction=False)
        for _, ldap, event_id, _ in held:
            pipe.smembers(
                GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id=event_id, ldap=ldap)
            )
        totals: dict[tuple[str, str, date], list] = {}
        for (calendar, ldap, event_id, score), members in zip(held, pipe.execute()):
            if event_id.split("_")[0] not in described:
                continue
            attended, seconds = _attended_seconds(members or set())
            if not attended:
                continue
            week = week_of(datetime.fromtimestamp(score, timezone.utc))
            total = totals.setdefault((ldap, calendar, week), [0.0, 0])
            total[0] += seconds
            total[1] += 1
        return [
            MeetingWeekCounts(
                ldap=ldap,
                calendar_id=calendar,
                week_start=week,
                seconds=round(seconds),
                meetings=meetings,
            )
            for (ldap, calendar, week), (seconds, meetings) in totals.items()
        ]
