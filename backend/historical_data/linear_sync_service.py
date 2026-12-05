import asyncio
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.activity_window import (
    WINDOW_WEEKS,
    day_start,
    week_monday,
    window_start,
)
from backend.common.linear_client import LinearIssue
from backend.historical_data.linear_issues import LinearIssues
from backend.repository.issue_weekly_stats_repository import (
    LINEAR_SOURCE,
    IssueWeekCounts,
)


def count_weeks(issues: Iterable[LinearIssue]) -> list[IssueWeekCounts]:
    """Finished issues per assignee, project and week (UTC).

    Issues nobody is assigned to count for no one and are left out.

    Returns:
        list[IssueWeekCounts]: One row per assignee, project and week with
        anything finished; an issue in no project counts under NO_PROJECT.
        ``done_points`` stays 0, as Linear's teams do not estimate.
    """
    totals: dict[tuple[str, str, date], int] = {}
    for issue in issues:
        if not issue.assignee_email or issue.completed_at is None:
            continue
        week = week_monday(issue.completed_at.astimezone(timezone.utc).date())
        key = (issue.assignee_email, issue.project_id, week)
        totals[key] = totals.get(key, 0) + 1
    return [
        IssueWeekCounts(account=email, project=project, week_start=week, done=done)
        for (email, project, week), done in totals.items()
    ]


class LinearSyncService:
    """Pulls finished Linear issues into issue_weekly_stats once a day.

    Each run reads every issue finished in the activity window straight from
    Linear and overwrites those 12 weeks in Postgres; older weeks are left as
    they are. The first run, with no Linear rows yet, reads every issue ever
    finished and writes every week. Each run then rebuilds the Redis sets of
    the window's finished issues, the counts of open ones and the project
    names (see LinearIssues).

    Called from a controller with the session it opened; this service commits.
    """

    def __init__(
        self,
        logger,
        linear_client,
        redis_client,
        issue_weekly_stats_repository,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        """
        Args:
            logger: Logger instance.
            linear_client: LinearClient, or None where no Linear app is
                configured.
            redis_client: Redis client with decoded responses.
            issue_weekly_stats_repository: IssueWeeklyStatsRepository.
            now: Current time, timezone-aware; replaceable in tests.
        """
        self.logger = logger
        self.linear_client = linear_client
        self.issue_weekly_stats_repository = issue_weekly_stats_repository
        self.issues = LinearIssues(redis_client)
        self.now = now

    @property
    def is_configured(self) -> bool:
        """Whether a Linear app is configured in this environment."""
        return self.linear_client is not None

    async def sync(self, session: AsyncSession) -> dict:
        """Run one sync and commit it.

        Everything is read from Linear first, then Postgres is written and
        committed, and only then Redis; a run that fails part way leaves the
        counts as they were.

        Args:
            session (AsyncSession): A session this call commits.

        Returns:
            dict: What the run did, for the job's log.

        Raises:
            RuntimeError: If no Linear app is configured.
        """
        if not self.is_configured:
            raise RuntimeError("No Linear app is configured in this environment.")

        first_week = window_start(self.now().astimezone(timezone.utc).date())
        window_begins = day_start(first_week)
        first_run = not await self.issue_weekly_stats_repository.has_rows(
            session, LINEAR_SOURCE
        )
        self.logger.info(
            "Linear sync started: %s",
            "first run, reading every finished issue"
            if first_run
            else f"reading issues finished since {window_begins.isoformat()}",
        )

        finished = await asyncio.to_thread(
            lambda: list(
                self.linear_client.list_completed(None if first_run else window_begins)
            )
        )
        # Read before anything is written, so a failed read leaves it all as
        # it was.
        open_issues = await asyncio.to_thread(
            lambda: list(self.linear_client.list_open())
        )
        projects = await asyncio.to_thread(self.linear_client.list_projects)
        rows = count_weeks(finished)
        weeks = {first_week + timedelta(weeks=i) for i in range(WINDOW_WEEKS)}
        weeks |= {row.week_start for row in rows}
        await self.issue_weekly_stats_repository.replace_weeks(
            session, LINEAR_SOURCE, weeks, rows
        )
        await session.commit()

        # Names first, so no issue counted below names an unknown project.
        self.issues.update_projects(projects)
        accounts = self.issues.rebuild_done(finished, window_begins)
        self.issues.replace_open_counts(open_issues)

        report = {
            "first_run": first_run,
            "issues_finished": len(finished),
            "unassigned": sum(1 for issue in finished if not issue.assignee_email),
            "weeks": len(weeks),
            "rows": len(rows),
            "accounts_in_window": accounts,
            "open_issues": len(open_issues),
            "projects": len(projects),
        }
        self.logger.info("Linear sync finished: %s", report)
        return report
