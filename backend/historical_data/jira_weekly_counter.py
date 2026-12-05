"""Weekly totals of finished Jira issues, kept in Postgres.

Recent finished issues stay in Redis with their details; older weeks are read
from these totals (see ``backend.common.activity_window``). After every Jira
sync the window's weeks are counted again from the Redis done indexes and
written over, so a late change to an issue still lands in its week. Weeks
before the window are written once, by the first count, and then left alone.
"""

import asyncio
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.activity_window import WINDOW_WEEKS, week_monday, window_start
from backend.common.constants import (
    DATE_FORMAT_YMD_NOSEP,
    JIRA_ISSUE_DETAILS_KEY,
    JIRA_LDAP_PROJECT_STATUS_INDEX_KEY,
    JiraIssueStatus,
)
from backend.repository.issue_weekly_stats_repository import (
    JIRA_SOURCE,
    IssueWeekCounts,
)

DONE_INDEX_PATTERN = JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
    ldap="*", project_id="*", status=JiraIssueStatus.DONE.value
)
_DONE_INDEX = re.compile(
    r"^jira:ldap:(?P<ldap>.+):project:(?P<project>[^:]+):status:"
    + re.escape(JiraIssueStatus.DONE.value)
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
        first_week = window_start(self.today())
        first_run = not await self.issue_weekly_stats_repository.has_rows(
            session, JIRA_SOURCE
        )
        rows = await asyncio.to_thread(
            self.count_done, None if first_run else first_week
        )
        weeks = {first_week + timedelta(weeks=i) for i in range(WINDOW_WEEKS)}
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
        return {"weeks": len(weeks), "rows": len(rows), "first_run": first_run}

    def count_done(self, since: date | None) -> list[IssueWeekCounts]:
        """Finished issues per assignee, project and week, from Redis.

        Args:
            since: Count issues finished on or after this day; None for all.

        Returns:
            list[IssueWeekCounts]: One row per assignee, project and week with
            anything finished.
        """
        indexes = []
        for key in self.redis_client.scan_iter(match=DONE_INDEX_PATTERN, count=1000):
            match = _DONE_INDEX.match(key)
            if match:
                indexes.append((key, match["ldap"], match["project"]))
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
