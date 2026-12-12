import unittest
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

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


def detail_key(issue_id):
    return JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id)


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
            detail_key(issue_id),
            mapping={
                "story_point": points,
                "ldap": ldap,
                "project_id": project,
                "issue_status": "done",
            },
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

    async def test_later_runs_trim_issues_finished_before_the_window(self):
        self.finish("alice", "100", "old", WINDOW_START - timedelta(days=1), 3)
        self.finish("alice", "100", "new", WINDOW_START, 5)
        self.finish("bob", "200", "older", date(2024, 3, 6), 2)
        in_progress = JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
            ldap="bob", project_id="200", status="in_progress"
        )
        self.redis.sadd(in_progress, "open")
        self.redis.hset(
            detail_key("open"),
            mapping={"ldap": "bob", "project_id": "200", "issue_status": "in_progress"},
        )

        report = await self.counter.recount(self.session)

        self.assertEqual(report["trimmed"], 2)
        self.assertEqual(self.redis.zrange(done_key("alice", "100"), 0, -1), ["new"])
        self.assertNotIn(done_key("bob", "200"), self.redis.zsets)
        self.assertEqual(self.redis.hgetall(detail_key("old")), {})
        self.assertEqual(self.redis.hgetall(detail_key("older")), {})
        self.assertNotEqual(self.redis.hgetall(detail_key("new")), {})
        self.assertEqual(self.redis.smembers(in_progress), {"open"})
        self.assertNotEqual(self.redis.hgetall(detail_key("open")), {})

    async def test_an_entry_without_details_still_goes(self):
        self.redis.zadd(done_key("alice", "100"), {"bare": 20260901})

        report = await self.counter.recount(self.session)

        self.assertEqual(report["trimmed"], 1)
        self.assertNotIn(done_key("alice", "100"), self.redis.zsets)

    async def test_the_trim_leaves_the_next_count_unchanged(self):
        self.finish("alice", "100", "old", WINDOW_START - timedelta(days=1), 3)
        self.finish("alice", "100", "new", WINDOW_START + timedelta(days=2), 5)
        await self.counter.recount(self.session)
        first = self.written()

        await self.counter.recount(self.session)

        self.assertEqual(self.written(), first)

    async def test_the_first_run_trims_nothing(self):
        self.repo.has_rows.return_value = False
        self.finish("alice", "100", "old", WINDOW_START - timedelta(days=1), 3)

        report = await self.counter.recount(self.session)

        self.assertEqual(report["trimmed"], 0)
        self.assertEqual(self.redis.zrange(done_key("alice", "100"), 0, -1), ["old"])
        self.assertNotEqual(self.redis.hgetall(detail_key("old")), {})

    async def test_details_that_moved_on_stay(self):
        """A stale entry whose issue was since reopened, reassigned or moved:
        the entry goes, the details stay with the index that holds them now."""
        before = WINDOW_START - timedelta(days=1)
        for issue_id, change in (
            ("reopened", {"issue_status": "in_progress"}),
            ("reassigned", {"ldap": "bob"}),
            ("moved", {"project_id": "200"}),
        ):
            self.finish("alice", "100", issue_id, before, 1)
            self.redis.hset(detail_key(issue_id), mapping=change)

        report = await self.counter.recount(self.session)

        self.assertEqual(report["trimmed"], 3)
        self.assertNotIn(done_key("alice", "100"), self.redis.zsets)
        for issue_id in ("reopened", "reassigned", "moved"):
            self.assertNotEqual(self.redis.hgetall(detail_key(issue_id)), {})

    async def test_trimming_waits_for_the_totals_to_be_written(self):
        self.finish("alice", "100", "old", WINDOW_START - timedelta(days=1), 3)
        self.repo.replace_weeks.side_effect = RuntimeError("database down")

        with self.assertRaises(RuntimeError):
            await self.counter.recount(self.session)

        self.assertEqual(self.redis.zrange(done_key("alice", "100"), 0, -1), ["old"])
        self.assertNotEqual(self.redis.hgetall(detail_key("old")), {})

    async def test_the_totals_are_committed_before_the_trim(self):
        self.finish("alice", "100", "old", WINDOW_START - timedelta(days=1), 3)
        order = []
        self.session.commit.side_effect = lambda: order.append("commit")
        trim = self.counter.trim_before
        self.counter.trim_before = lambda cutoff: order.append(cutoff) or trim(cutoff)

        await self.counter.recount(self.session)

        self.assertEqual(order, ["commit", WINDOW_START])

    async def test_a_trim_cut_short_leaves_the_index_entries_to_find_again(self):
        self.finish("alice", "100", "old", WINDOW_START - timedelta(days=1), 3)

        with patch.object(self.redis, "delete", side_effect=RuntimeError("cut")):
            with self.assertRaises(RuntimeError):
                await self.counter.recount(self.session)

        self.assertEqual(self.redis.zrange(done_key("alice", "100"), 0, -1), ["old"])

    async def test_a_trim_spread_over_many_round_trips_deletes_it_all(self):
        before = WINDOW_START - timedelta(days=1)
        for i in range(5):
            self.finish(f"user{i}", "100", f"old{i}", before, 1)

        with patch("backend.historical_data.jira_weekly_counter._TRIM_BATCH", 2):
            report = await self.counter.recount(self.session)

        self.assertEqual(report["trimmed"], 5)
        for i in range(5):
            self.assertNotIn(done_key(f"user{i}", "100"), self.redis.zsets)
            self.assertEqual(self.redis.hgetall(detail_key(f"old{i}")), {})


if __name__ == "__main__":
    unittest.main()
