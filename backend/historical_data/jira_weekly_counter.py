"""Weekly totals of finished Jira issues, kept in Postgres.

Recent finished issues stay in Redis with their details; older weeks are read
from these totals (see ``backend.common.activity_window``). After every Jira
sync the window's weeks are counted again from the Redis done indexes and
written over, so a late change to an issue still lands in its week. Weeks
before the window are written once, by the first count, and then left alone.

From the run after the first count on, once the totals are written, issues
finished before the window are deleted from Redis with their details. Nothing
counts them again. Jira keeps them, but a backfill alone does not bring them
back: its own count trims them again. To rebuild the older weeks, delete the
Jira rows and run a backfill before any other sync, so it is the first count.
The first count leaves Redis whole, so its totals can be checked against it.
"""

import asyncio
import re
from collections.abc import Callable
from datetime import date, datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.activity_window import week_monday, window_start, window_weeks
from backend.common.constants import (
    DATE_FORMAT_YMD_NOSEP,
    JIRA_ISSUE_DETAILS_KEY,
    JIRA_LDAP_PROJECT_STATUS_INDEX_KEY,
    TaskStatus,
)
from backend.repository.issue_weekly_stats_repository import (
    JIRA_SOURCE,
    IssueWeekCounts,
)

DONE_INDEX_PATTERN = JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
    ldap="*", project_id="*", status=TaskStatus.DONE.value
)
# Redis commands sent per round trip when trimming.
_TRIM_BATCH = 500
_DONE_INDEX = re.compile(
    r"^jira:ldap:(?P<ldap>.+):project:(?P<project>[^:]+):status:"
    + re.escape(TaskStatus.DONE.value)
    + "$"
)


def _points(value: str | None) -> float:
    try:
        return float(value) if value else 0.0
    except ValueError:
        return 0.0


class JiraWeeklyCounter:
    """Counts finished Jira issues per assignee, project and week."""

    def __init__(
        self,
        logger,
        redis_client,
        issue_weekly_stats_repository,
        date_time_util,
        today: Callable[[], date] | None = None,
    ):
        """
        Args:
            logger: The logger instance for logging messages.
            redis_client: Redis client with decoded responses.
            issue_weekly_stats_repository: IssueWeeklyStatsRepository.
            date_time_util: DateTimeUtil, which also turns finish dates into
                the done indexes' YYYYMMDD scores when Jira is synced.
            today: Returns today's UTC date; for tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.issue_weekly_stats_repository = issue_weekly_stats_repository
        self.date_time_util = date_time_util
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    async def recount(self, session: AsyncSession) -> dict:
        """Write the window's weeks again, or every week on the first run.

        Args:
            session (AsyncSession): A session this call commits.

        Returns:
            dict: How many weeks and rows were written, for the job's log.
        """
        today = self.today()
        first_week = window_start(today)
        first_run = not await self.issue_weekly_stats_repository.has_rows(
            session, JIRA_SOURCE
        )
        rows = await asyncio.to_thread(
            self.count_done, None if first_run else first_week
        )
        weeks = window_weeks(today)
        weeks |= {row.week_start for row in rows}
        await self.issue_weekly_stats_repository.replace_weeks(
            session, JIRA_SOURCE, weeks, rows
        )
        await session.commit()
        self.logger.info(
            "Jira weekly counts: wrote %d rows over %d weeks%s",
            len(rows),
            len(weeks),
            " (first run, every week)" if first_run else "",
        )
        report = {"weeks": len(weeks), "rows": len(rows), "first_run": first_run}
        if first_run:
            return {**report, "trimmed": 0}
        trimmed = await asyncio.to_thread(self.trim_before, first_week)
        return {**report, "trimmed": trimmed}

    def trim_before(self, cutoff: date) -> int:
        """Delete from Redis the issues finished before ``cutoff``.

        Each goes from its done index, and its details go with it while they
        still describe that entry: finished, with the same assignee and
        project. Details that have moved on, say to an issue reopened or
        reassigned since, stay with the index they now belong to. Details are
        deleted before the index entries, so a trim cut short leaves entries a
        later run finds again rather than details nothing points to.

        Args:
            cutoff: The first day kept; the window's first Monday.

        Returns:
            int: Index entries deleted.
        """
        indexes = self._done_indexes()
        if not indexes:
            return 0
        # Scores are YYYYMMDD, so every day before the cutoff scores lower.
        high = self.date_time_util.format_datetime_to_int(cutoff) - 1
        pipe = self.redis_client.pipeline(transaction=False)
        for key, _, _ in indexes:
            pipe.zrangebyscore(key, "-inf", high)
        old = [
            (key, ldap, project, issue_id)
            for (key, ldap, project), members in zip(indexes, pipe.execute())
            for issue_id in members
        ]
        if not old:
            return 0

        pipe = self.redis_client.pipeline(transaction=False)
        for _, _, _, issue_id in old:
            pipe.hmget(
                JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id),
                ["ldap", "project_id", "issue_status"],
            )
        done = TaskStatus.DONE.value
        commands = [
            ("delete", JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id))
            for (_, ldap, project, issue_id), detail in zip(old, pipe.execute())
            if list(detail or ()) == [ldap, project, done]
        ]
        by_key: dict[str, list[str]] = {}
        for key, _, _, issue_id in old:
            by_key.setdefault(key, []).append(issue_id)
        commands += [("zrem", key, *members) for key, members in by_key.items()]
        for start in range(0, len(commands), _TRIM_BATCH):
            pipe = self.redis_client.pipeline(transaction=False)
            for name, *args in commands[start : start + _TRIM_BATCH]:
                getattr(pipe, name)(*args)
            pipe.execute()

        self.logger.info(
            "Jira weekly counts: trimmed %d finished issues before %s from Redis",
            len(old),
            cutoff,
        )
        return len(old)

    def _done_indexes(self) -> list[tuple[str, str, str]]:
        """(key, ldap, project) of every done index."""
        indexes = []
        for key in self.redis_client.scan_iter(match=DONE_INDEX_PATTERN, count=1000):
            match = _DONE_INDEX.match(key)
            if match:
                indexes.append((key, match["ldap"], match["project"]))
        return indexes

    def count_done(self, since: date | None) -> list[IssueWeekCounts]:
        """Finished issues per assignee, project and week, from Redis.

        Args:
            since: Count issues finished on or after this day; None for all.

        Returns:
            list[IssueWeekCounts]: One row per assignee, project and week with
            anything finished.
        """
        indexes = self._done_indexes()
        if not indexes:
            return []

        low = self.date_time_util.format_datetime_to_int(since) if since else "-inf"
        pipe = self.redis_client.pipeline(transaction=False)
        for key, _, _ in indexes:
            pipe.zrangebyscore(key, low, "+inf", withscores=True)
        finished = [
            (
                ldap,
                project,
                issue_id,
                datetime.strptime(str(int(score)), DATE_FORMAT_YMD_NOSEP).date(),
            )
            for (_, ldap, project), members in zip(indexes, pipe.execute())
            for issue_id, score in members
        ]
        if not finished:
            return []

        pipe = self.redis_client.pipeline(transaction=False)
        for _, _, issue_id, _ in finished:
            pipe.hget(JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id), "story_point")
        totals: dict[tuple[str, str, date], list] = {}
        for (ldap, project, _, day), points in zip(finished, pipe.execute()):
            total = totals.setdefault((ldap, project, week_monday(day)), [0, 0.0])
            total[0] += 1
            total[1] += _points(points)
        return [
            IssueWeekCounts(
                account=ldap,
                project=project,
                week_start=week,
                done=done,
                done_points=points,
            )
            for (ldap, project, week), (done, points) in totals.items()
        ]
