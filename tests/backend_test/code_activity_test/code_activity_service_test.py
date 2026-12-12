import unittest
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

from backend.code_activity.code_activity_service import CodeActivityService
from backend.code_activity.github_counting import PullRecord
from backend.code_activity.github_events import GitHubEvents
from backend.code_activity.github_sync_service import OPEN_PULLS_KEY
from backend.repository.code_weekly_stats_repository import CodeTotals
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

UTC = timezone.utc
TODAY = date(2026, 11, 28)  # a Saturday
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _range(start: date, end: date):
    return (
        datetime(start.year, start.month, start.day, tzinfo=UTC),
        datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=UTC),
    )


class TestCodeActivityService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.repo = MagicMock()
        self.repo.totals_by_ldap = AsyncMock(return_value={})
        self.repo.github_ids_by_ldap = AsyncMock(return_value={})
        self.repo.list_repos = AsyncMock(return_value=["admin", "purrf"])
        self.redis = MagicMock()
        self.redis.hgetall.return_value = {}
        # The sync has not built the event sets, so every range reads weeks.
        self.redis.get.return_value = None
        self.ldap_service = MagicMock()
        self.date_time_util = MagicMock()
        self.date_time_util.get_start_end_timestamps.return_value = _range(
            date(2026, 11, 4), TODAY
        )
        self.service = CodeActivityService(
            logger=MagicMock(),
            code_weekly_stats_repository=self.repo,
            redis_client=self.redis,
            ldap_service=self.ldap_service,
            date_time_util=self.date_time_util,
            today=lambda: TODAY,
            now=lambda: NOW,
        )

    async def test_totals_read_every_week_until_the_event_sets_are_built(self):
        self.repo.totals_by_ldap.return_value = {"alice": CodeTotals(merged=2)}

        totals = await self.service.totals_by_ldap(
            self.session, ["alice"], "2026-11-04", "2026-11-28"
        )

        self.assertEqual(totals, {"alice": CodeTotals(merged=2)})
        # Wednesday 4 Nov belongs to the week of Monday 2 Nov; Saturday 28 Nov
        # to the week of Monday 23 Nov.
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session, ["alice"], date(2026, 11, 2), date(2026, 11, 23), None
        )

    async def test_stats_fill_every_ldap_and_add_open_counts_for_a_range_ending_today(
        self,
    ):
        self.repo.totals_by_ldap.return_value = {
            "alice": CodeTotals(merged=3, loc_merged=40, reviewed=5, closed=1)
        }
        self.repo.github_ids_by_ldap.return_value = {
            "alice": 4242,
            "carol": 1001,
        }
        self.redis.hgetall.return_value = {"4242": "2"}

        stats = await self.service.stats(
            self.session, ["alice", "carol", "nobody"], "2026-11-04", None
        )

        self.assertEqual(
            stats,
            {
                "alice": {
                    "merged": 3,
                    "loc_merged": 40,
                    "reviewed": 5,
                    "closed": 1,
                    "under_review": 2,
                    "code_covered_start": "2026-11-02T00:00:00+00:00",
                    "code_covered_end": "2026-11-29T23:59:59.999999+00:00",
                    "code_week_start": "2026-11-02",
                    "code_week_end": "2026-11-29",
                },
                "carol": {
                    "merged": 0,
                    "loc_merged": 0,
                    "reviewed": 0,
                    "closed": 0,
                    "under_review": 0,
                    "code_covered_start": "2026-11-02T00:00:00+00:00",
                    "code_covered_end": "2026-11-29T23:59:59.999999+00:00",
                    "code_week_start": "2026-11-02",
                    "code_week_end": "2026-11-29",
                },
                "nobody": {
                    "merged": 0,
                    "loc_merged": 0,
                    "reviewed": 0,
                    "closed": 0,
                    "under_review": 0,
                    "code_covered_start": "2026-11-02T00:00:00+00:00",
                    "code_covered_end": "2026-11-29T23:59:59.999999+00:00",
                    "code_week_start": "2026-11-02",
                    "code_week_end": "2026-11-29",
                },
            },
        )
        self.redis.hgetall.assert_called_once_with(OPEN_PULLS_KEY)
        self.repo.totals_by_ldap.assert_awaited_once()
        self.assertIs(self.repo.totals_by_ldap.await_args.args[0], self.session)
        self.repo.github_ids_by_ldap.assert_awaited_once()
        self.assertIs(self.repo.github_ids_by_ldap.await_args.args[0], self.session)

    async def test_open_counts_are_none_for_a_range_ending_before_today(self):
        self.date_time_util.get_start_end_timestamps.return_value = _range(
            date(2026, 10, 1), date(2026, 10, 31)
        )

        stats = await self.service.stats(
            self.session, ["alice"], "2026-10-01", "2026-10-31"
        )

        self.assertIsNone(stats["alice"]["under_review"])
        self.redis.hgetall.assert_not_called()
        self.repo.github_ids_by_ldap.assert_not_awaited()

    async def test_open_counts_follow_the_askers_today_not_utcs(self):
        # 07:00 on Sunday 29 Nov in Shanghai, still Saturday 28 Nov in UTC.
        self.service.now = lambda: datetime(2026, 11, 28, 23, tzinfo=UTC)
        self.repo.github_ids_by_ldap.return_value = {"alice": 7}
        self.redis.hgetall.return_value = {"7": "2"}

        # Ending yesterday there: its last moment is still today in UTC.
        self.date_time_util.get_start_end_timestamps.return_value = (
            datetime(2026, 11, 1, tzinfo=SHANGHAI),
            datetime(2026, 11, 28, 23, 59, 59, tzinfo=SHANGHAI),
        )
        stats = await self.service.stats(
            self.session, ["alice"], "2026-11-01", "2026-11-28", zone="Asia/Shanghai"
        )
        self.assertIsNone(stats["alice"]["under_review"])

        # Ending today there: the end is cut at the end of today in UTC.
        self.date_time_util.get_start_end_timestamps.return_value = (
            datetime(2026, 11, 1, tzinfo=SHANGHAI),
            datetime(2026, 11, 28, 23, 59, 59, tzinfo=UTC).astimezone(SHANGHAI),
        )
        stats = await self.service.stats(
            self.session, ["alice"], "2026-11-01", "2026-11-29", zone="Asia/Shanghai"
        )
        self.assertEqual(stats["alice"]["under_review"], 2)

    def test_covered_runs_from_the_first_monday_to_the_last_sunday(self):
        # Wednesday 4 Nov to Saturday 28 Nov.
        self.assertEqual(
            self.service.covered("2026-11-04", "2026-11-28"),
            (
                datetime(2026, 11, 2, tzinfo=UTC),
                datetime(2026, 11, 29, 23, 59, 59, 999999, tzinfo=UTC),
            ),
        )
        self.date_time_util.get_start_end_timestamps.assert_called_once_with(
            "2026-11-04", "2026-11-28", None
        )

    def test_covered_whole_weeks_are_the_range_itself(self):
        self.date_time_util.get_start_end_timestamps.return_value = _range(
            date(2026, 11, 9), date(2026, 11, 22)
        )

        self.assertEqual(
            self.service.covered("2026-11-09", "2026-11-22"),
            (
                datetime(2026, 11, 9, tzinfo=UTC),
                datetime(2026, 11, 22, 23, 59, 59, 999999, tzinfo=UTC),
            ),
        )

    async def test_stats_default_to_every_active_intern_and_employee(self):
        self.ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "a",
            "b",
        ]

        stats = await self.service.stats(self.session, None, None, None)

        self.assertEqual(sorted(stats), ["a", "b"])

    async def test_stats_pass_repositories_and_drop_blank_ones(self):
        await self.service.stats(
            self.session, ["alice"], None, None, repos=["purrf", ""]
        )
        await self.service.stats(self.session, ["alice"], None, None, repos=[""])

        first, second = self.repo.totals_by_ldap.await_args_list
        self.assertEqual(first.args[4], ["purrf"])
        self.assertIsNone(second.args[4])
        self.assertIs(first.args[0], self.session)
        self.assertIs(second.args[0], self.session)

    async def test_list_repos(self):
        self.assertEqual(
            await self.service.list_repos(self.session), ["admin", "purrf"]
        )
        self.repo.list_repos.assert_awaited_once_with(self.session)


class TestCodeActivityServiceInsideTheWindow(unittest.IsolatedAsyncioTestCase):
    """With the event sets built: this week and the 11 before it, from Sep 7."""

    def setUp(self):
        self.session = MagicMock()
        self.repo = MagicMock()
        self.repo.totals_by_ldap = AsyncMock(return_value={"alice": CodeTotals(9)})
        self.repo.github_ids_by_ldap = AsyncMock(return_value={"alice": 1001})
        self.redis = FakeRedis()
        records = [
            _merged(1, 7, datetime(2026, 11, 4, 0, tzinfo=UTC)),
            _merged(2, 5, datetime(2026, 11, 10, 23, tzinfo=UTC)),
            # The day after the range.
            _merged(3, 100, datetime(2026, 11, 11, 0, tzinfo=UTC)),
        ]
        for r in records:
            self.redis.set(f"github:pr:purrf#{r.number}", r.model_dump_json())
        GitHubEvents(self.redis).rebuild(records, datetime(2026, 9, 7, tzinfo=UTC))
        self.date_time_util = MagicMock()
        self.service = CodeActivityService(
            logger=MagicMock(),
            code_weekly_stats_repository=self.repo,
            redis_client=self.redis,
            ldap_service=MagicMock(),
            date_time_util=self.date_time_util,
            today=lambda: TODAY,
            now=lambda: NOW,
        )

    def _ask(self, start: date, end: date):
        self.date_time_util.get_start_end_timestamps.return_value = _range(start, end)

    async def test_a_range_inside_the_window_is_counted_to_the_day(self):
        # Wednesday 4 Nov to Tuesday 10 Nov.
        self._ask(date(2026, 11, 4), date(2026, 11, 10))

        stats = await self.service.stats(
            self.session, ["alice"], "2026-11-04", "2026-11-10"
        )

        self.assertEqual(stats["alice"]["merged"], 2)
        self.assertEqual(stats["alice"]["loc_merged"], 12)
        self.assertEqual(
            stats["alice"]["code_covered_start"], "2026-11-04T00:00:00+00:00"
        )
        self.assertEqual(
            stats["alice"]["code_covered_end"], "2026-11-10T23:59:59+00:00"
        )
        self.assertEqual(stats["alice"]["code_week_start"], "2026-11-04")
        self.assertEqual(stats["alice"]["code_week_end"], "2026-11-10")
        self.repo.totals_by_ldap.assert_not_awaited()
        self.repo.github_ids_by_ldap.assert_awaited_once_with(self.session, ["alice"])

    async def test_totals_inside_the_window_skip_people_without_events(self):
        self._ask(date(2026, 11, 4), date(2026, 11, 10))
        self.repo.github_ids_by_ldap.return_value = {"alice": 1001, "bob": 1002}

        totals = await self.service.totals_by_ldap(
            self.session, ["alice", "bob", "carol"], "2026-11-04", "2026-11-10"
        )

        self.assertEqual(totals, {"alice": CodeTotals(merged=2, loc_merged=12)})

    async def test_sets_left_stale_by_a_sync_outage_read_whole_weeks(self):
        # Built from Sep 7; on Dec 6 the records behind those first events
        # may have expired.
        self.service.today = lambda: date(2026, 12, 6)
        self._ask(date(2026, 11, 4), date(2026, 11, 10))

        totals = await self.service.totals_by_ldap(
            self.session, ["alice"], "2026-11-04", "2026-11-10"
        )

        self.assertEqual(totals, {"alice": CodeTotals(9)})
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session, ["alice"], date(2026, 11, 2), date(2026, 11, 9), None
        )

    async def test_a_range_across_the_window_start_adds_weeks_and_days(self):
        # Sunday 6 Sep is the day before the window.
        self._ask(date(2026, 9, 6), date(2026, 11, 10))

        totals = await self.service.totals_by_ldap(
            self.session, ["alice"], "2026-09-06", "2026-11-10"
        )

        # The week of Aug 31 from the rows, Sep 7 to Nov 10 from the sets.
        self.assertEqual(totals, {"alice": CodeTotals(merged=11, loc_merged=12)})
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session, ["alice"], date(2026, 8, 31), date(2026, 8, 31), None
        )
        self.assertEqual(
            self.service.covered("2026-09-06", "2026-11-10"),
            (
                datetime(2026, 8, 31, tzinfo=UTC),
                datetime(2026, 11, 10, 23, 59, 59, tzinfo=UTC),
            ),
        )

    async def test_a_zoned_range_across_the_window_start_ends_at_the_zones_midnight(
        self,
    ):
        shanghai = ZoneInfo("Asia/Shanghai")
        self.date_time_util.get_start_end_timestamps.return_value = (
            datetime(2026, 9, 6, tzinfo=shanghai),
            datetime(2026, 11, 10, 23, 59, 59, 999999, tzinfo=shanghai),
        )

        stats = await self.service.stats(
            self.session, ["alice"], "2026-09-06", "2026-11-10", zone="Asia/Shanghai"
        )

        # Whole weeks start at 00:00 UTC on Monday 31 Aug; the window's days
        # end where Nov 10 ends in Shanghai, 16:00 UTC, not at 00:00 UTC.
        self.assertEqual(
            stats["alice"]["code_covered_start"], "2026-08-31T00:00:00+00:00"
        )
        self.assertEqual(
            stats["alice"]["code_covered_end"], "2026-11-10T23:59:59.999999+08:00"
        )

    async def test_a_range_before_the_window_reads_only_whole_weeks(self):
        self._ask(date(2026, 8, 5), date(2026, 9, 2))

        totals = await self.service.totals_by_ldap(
            self.session, ["alice"], "2026-08-05", "2026-09-02"
        )

        self.assertEqual(totals, {"alice": CodeTotals(9)})
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session, ["alice"], date(2026, 8, 3), date(2026, 8, 31), None
        )
        self.repo.github_ids_by_ldap.assert_not_awaited()
        self.assertEqual(
            self.service.covered("2026-08-05", "2026-09-02"),
            (
                datetime(2026, 8, 3, tzinfo=UTC),
                datetime(2026, 9, 6, 23, 59, 59, 999999, tzinfo=UTC),
            ),
        )

    async def test_stale_sets_read_a_range_across_the_window_as_whole_weeks(self):
        self.service.today = lambda: date(2026, 12, 6)
        # The window then starts on Sep 14.
        self._ask(date(2026, 9, 6), date(2026, 11, 10))

        totals = await self.service.totals_by_ldap(
            self.session, ["alice"], "2026-09-06", "2026-11-10"
        )

        self.assertEqual(totals, {"alice": CodeTotals(9)})
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session, ["alice"], date(2026, 8, 31), date(2026, 11, 9), None
        )
        self.repo.github_ids_by_ldap.assert_not_awaited()
        self.assertEqual(
            self.service.covered("2026-09-06", "2026-11-10"),
            (
                datetime(2026, 8, 31, tzinfo=UTC),
                datetime(2026, 11, 15, 23, 59, 59, 999999, tzinfo=UTC),
            ),
        )


def _merged(number: int, additions: int, at: datetime) -> PullRecord:
    return PullRecord(
        repo="purrf",
        number=number,
        author_id=1001,
        additions=additions,
        merged_at=at,
        closed_at=at,
        reviewers={},
    )


if __name__ == "__main__":
    unittest.main()
