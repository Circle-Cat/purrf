import unittest
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

from backend.common.constants import (
    JIRA_ISSUE_DETAILS_KEY,
    JIRA_LDAP_PROJECT_STATUS_INDEX_KEY,
)
from backend.historical_data.jira_weekly_counter import JiraWeeklyCounter
from backend.utils.date_time_util import DateTimeUtil
from backend.repository.issue_weekly_stats_repository import (
    JIRA_SOURCE,
    IssueWeekCounts,
)
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

# A Friday; the window then starts on Monday 2026-09-14.
TODAY = date(2026, 12, 4)
WINDOW_START = date(2026, 9, 14)
WINDOW_WEEKS = {WINDOW_START + timedelta(weeks=i) for i in range(12)}


def done_key(ldap, project):
    return JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
        ldap=ldap, project_id=project, status="done"
    )


class JiraWeeklyCounterTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.redis = FakeRedis()
        self.repo = MagicMock()
        self.repo.has_rows = AsyncMock(return_value=True)
        self.repo.replace_weeks = AsyncMock()
        self.session = MagicMock()
        self.session.commit = AsyncMock()
        self.counter = JiraWeeklyCounter(
            logger=MagicMock(),
            redis_client=self.redis,
            issue_weekly_stats_repository=self.repo,
            date_time_util=DateTimeUtil(logger=MagicMock()),
            today=lambda: TODAY,
        )

    def finish(self, ldap, project, issue_id, day, points):
        self.redis.zadd(
            done_key(ldap, project), {issue_id: int(day.strftime("%Y%m%d"))}
        )
        self.redis.hset(
            JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id),
            mapping={"story_point": points, "ldap": ldap},
        )

    def written(self):
        _, source, weeks, rows = self.repo.replace_weeks.await_args.args
        self.assertEqual(source, JIRA_SOURCE)
        return weeks, sorted(rows, key=lambda r: (r.account, r.project, r.week_start))

    async def test_counts_each_assignee_project_and_week(self):
        # Wednesday and Sunday of one week, Monday of the next.
        self.finish("alice", "100", "1", date(2026, 11, 25), 3)
        self.finish("alice", "100", "2", date(2026, 11, 29), 5)
        self.finish("alice", "100", "3", date(2026, 11, 30), 8)
        self.finish("alice", "200", "4", date(2026, 11, 26), 2)
        self.finish("bob", "100", "5", date(2026, 11, 24), 13)
        self.redis.sadd(
            JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
                ldap="bob", project_id="100", status="in_progress"
            ),
            "6",
        )

        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(
            rows,
            [
                IssueWeekCounts("alice", "100", date(2026, 11, 23), 2, 8.0),
                IssueWeekCounts("alice", "100", date(2026, 11, 30), 1, 8.0),
                IssueWeekCounts("alice", "200", date(2026, 11, 23), 1, 2.0),
                IssueWeekCounts("bob", "100", date(2026, 11, 23), 1, 13.0),
            ],
        )
        self.session.commit.assert_awaited_once()

    async def test_later_runs_leave_weeks_before_the_window_alone(self):
        self.finish("alice", "100", "1", WINDOW_START - timedelta(days=1), 3)
        self.finish("alice", "100", "2", WINDOW_START, 5)

        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(rows, [IssueWeekCounts("alice", "100", WINDOW_START, 1, 5.0)])

    async def test_first_run_counts_every_week(self):
        self.repo.has_rows.return_value = False
        old_week = date(2024, 3, 4)
        self.finish("alice", "100", "1", old_week + timedelta(days=2), 3)
        self.finish("alice", "100", "2", WINDOW_START, 5)

        report = await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS | {old_week})
        self.assertEqual(
            rows,
            [
                IssueWeekCounts("alice", "100", old_week, 1, 3.0),
                IssueWeekCounts("alice", "100", WINDOW_START, 1, 5.0),
            ],
        )
        self.assertTrue(report["first_run"])

    async def test_missing_or_unreadable_points_count_as_none(self):
        self.finish("alice", "100", "1", date(2026, 11, 25), "")
        self.finish("alice", "100", "2", date(2026, 11, 25), "n/a")
        self.redis.zadd(done_key("alice", "100"), {"3": 20261125})

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [IssueWeekCounts("alice", "100", date(2026, 11, 23), 3, 0.0)]
        )

    async def test_nothing_finished_still_clears_the_window(self):
        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
