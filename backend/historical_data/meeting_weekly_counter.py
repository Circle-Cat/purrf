"""Weekly totals of Google Meet time, kept in Postgres.

Recent meetings stay in Redis with their attendance; older weeks are read from
these totals (see ``backend.common.activity_window``). After every calendar
pull the window's weeks are counted again from Redis and written over, so
attendance that arrives late still lands in its week, and so are the weeks a
pull reached back to. Other weeks before the window are written once, by the
first count, and then left alone.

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

    async def recount(
        self, session: AsyncSession, pulled_from: date | None = None
    ) -> dict:
        """Write the window's weeks again, or every week on the first run.

        Args:
            session (AsyncSession): A session this call commits.
            pulled_from: The first day the pull covered. A pull reaching back
                before the window, such as a 180-day backfill, also has its
                earlier weeks written again.

        Returns:
            dict: How many weeks and rows were written, for the job's log.
        """
        today = self.today()
        first_week = window_start(today)
        if pulled_from:
            first_week = min(first_week, week_monday(pulled_from))
        first_run = not await self.meeting_weekly_stats_repository.has_rows(session)
        # End the read before the Redis count, which can take a while on the
        # first run, so the connection does not sit idle in a transaction.
        await session.commit()
        rows = await asyncio.to_thread(
            self.count_meetings, None if first_run else first_week
        )
        weeks = {
            first_week + timedelta(weeks=i)
            for i in range((week_monday(today) - first_week).days // 7 + 1)
        }
        weeks |= {row.week_start for row in rows}
        await self.meeting_weekly_stats_repository.replace_weeks(session, weeks, rows)
        await session.commit()
        self.logger.info(
            "Meeting weekly counts: wrote %d rows over %d weeks%s",
            len(rows),
            len(weeks),
            " (first run, every week)" if first_run else "",
        )
        return {"weeks": len(weeks), "rows": len(rows), "first_run": first_run}

    def count_meetings(self, since: date | None) -> list[MeetingWeekCounts]:
        """Meet time per person, calendar and week, from Redis.

        Args:
            since: Count meetings starting on or after this day; None for all.

        Returns:
            list[MeetingWeekCounts]: One row per person, calendar and week
            with any meeting attended.
        """
        calendars = set(self.redis_client.hgetall(GOOGLE_CALENDAR_LIST_INDEX_KEY) or {})
        indexes = []
        for key in self.redis_client.scan_iter(match=EVENTS_INDEX_PATTERN, count=1000):
            match = _EVENTS_INDEX.match(key)
            if match and match["calendar"] in calendars:
                indexes.append((key, match["calendar"], match["ldap"]))
        if not indexes:
            return []

        low = int(day_start(since).timestamp()) if since else "-inf"
        pipe = self.redis_client.pipeline(transaction=False)
        for key, _, _ in indexes:
            pipe.zrangebyscore(key, low, "+inf", withscores=True)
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
