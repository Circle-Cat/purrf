import unittest
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from backend.code_activity.code_activity_service import CodeActivityService
from backend.code_activity.github_sync_service import OPEN_PULLS_KEY
from backend.repository.code_weekly_stats_repository import CodeTotals

UTC = timezone.utc
TODAY = date(2026, 11, 28)  # a Saturday


def _range(start: date, end: date):
    return (
        datetime(start.year, start.month, start.day, tzinfo=UTC),
        datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=UTC),
    )


class TestCodeActivityService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.database = MagicMock()
        self.database.session.return_value.__aenter__.return_value = self.session
        self.database.session.return_value.__aexit__.return_value = None
        self.repo = MagicMock()
        self.repo.totals_by_ldap = AsyncMock(return_value={})
        self.repo.github_ids_by_ldap = AsyncMock(return_value={})
        self.repo.list_repos = AsyncMock(return_value=["admin", "purrf"])
        self.redis = MagicMock()
        self.redis.hgetall.return_value = {}
        self.ldap_service = MagicMock()
        self.date_time_util = MagicMock()
        self.date_time_util.get_start_end_timestamps.return_value = _range(
            date(2026, 11, 4), TODAY
        )
        self.service = CodeActivityService(
            logger=MagicMock(),
            database=self.database,
            code_weekly_stats_repository=self.repo,
            redis_client=self.redis,
            ldap_service=self.ldap_service,
            date_time_util=self.date_time_util,
            today=lambda: TODAY,
        )

    async def test_totals_read_every_week_the_range_touches(self):
        self.repo.totals_by_ldap.return_value = {"alice": CodeTotals(merged=2)}

        totals = await self.service.totals_by_ldap(
            ["alice"], "2026-11-04", "2026-11-28"
        )

        self.assertEqual(totals, {"alice": CodeTotals(merged=2)})
        # Wednesday 4 Nov belongs to the week of Monday 2 Nov; Saturday 28 Nov
        # to the week of Monday 23 Nov.
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session, ["alice"], date(2026, 11, 2), date(2026, 11, 23)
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
            ["alice", "carol", "nobody"], "2026-11-04", None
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
                    "code_week_start": "2026-11-02",
                    "code_week_end": "2026-11-29",
                },
                "carol": {
                    "merged": 0,
                    "loc_merged": 0,
                    "reviewed": 0,
                    "closed": 0,
                    "under_review": 0,
                    "code_week_start": "2026-11-02",
                    "code_week_end": "2026-11-29",
                },
                "nobody": {
                    "merged": 0,
                    "loc_merged": 0,
                    "reviewed": 0,
                    "closed": 0,
                    "under_review": 0,
                    "code_week_start": "2026-11-02",
                    "code_week_end": "2026-11-29",
                },
            },
        )
        self.redis.hgetall.assert_called_once_with(OPEN_PULLS_KEY)

    async def test_open_counts_are_none_for_a_range_ending_before_today(self):
        self.date_time_util.get_start_end_timestamps.return_value = _range(
            date(2026, 10, 1), date(2026, 10, 31)
        )

        stats = await self.service.stats(["alice"], "2026-10-01", "2026-10-31")

        self.assertIsNone(stats["alice"]["under_review"])
        self.redis.hgetall.assert_not_called()
        self.repo.github_ids_by_ldap.assert_not_awaited()

    def test_week_range_runs_from_the_first_monday_to_the_last_sunday(self):
        # Wednesday 4 Nov to Saturday 28 Nov.
        self.assertEqual(
            self.service.week_range("2026-11-04", "2026-11-28"),
            (date(2026, 11, 2), date(2026, 11, 29)),
        )
        self.date_time_util.get_start_end_timestamps.assert_called_once_with(
            "2026-11-04", "2026-11-28"
        )

    def test_week_range_of_whole_weeks_is_the_range_itself(self):
        self.date_time_util.get_start_end_timestamps.return_value = _range(
            date(2026, 11, 9), date(2026, 11, 22)
        )

        self.assertEqual(
            self.service.week_range("2026-11-09", "2026-11-22"),
            (date(2026, 11, 9), date(2026, 11, 22)),
        )

    async def test_stats_default_to_every_active_intern_and_employee(self):
        self.ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "a",
            "b",
        ]

        stats = await self.service.stats(None, None, None)

        self.assertEqual(sorted(stats), ["a", "b"])

    async def test_stats_pass_repositories_and_drop_blank_ones(self):
        await self.service.stats(["alice"], None, None, repos=["purrf", ""])
        await self.service.stats(["alice"], None, None, repos=[""])

        first, second = self.repo.totals_by_ldap.await_args_list
        self.assertEqual(first.args[4], ["purrf"])
        self.assertIsNone(second.args[4])

    async def test_list_repos(self):
        self.assertEqual(await self.service.list_repos(), ["admin", "purrf"])


if __name__ == "__main__":
    unittest.main()
