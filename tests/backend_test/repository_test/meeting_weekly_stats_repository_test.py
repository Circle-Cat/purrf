import unittest
from datetime import date

from sqlalchemy import select

from backend.entity.meeting_weekly_stats_entity import MeetingWeeklyStatsEntity
from backend.repository.meeting_weekly_stats_repository import (
    MeetingTotals,
    MeetingWeekCounts,
    MeetingWeeklyStatsRepository,
)
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)

WEEK_1 = date(2026, 6, 8)
WEEK_2 = date(2026, 6, 15)
WEEK_3 = date(2026, 6, 22)
PERSONAL = "personal"
TEAM = "c_0123abcd@group.calendar.google.com"


def _row(ldap, calendar_id, week, seconds, meetings):
    return MeetingWeeklyStatsEntity(
        ldap=ldap,
        calendar_id=calendar_id,
        week_start=week,
        seconds=seconds,
        meetings=meetings,
    )


class TestMeetingWeeklyStatsRepository(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repo = MeetingWeeklyStatsRepository()

    async def _rows(self):
        async with self.session_maker() as session:
            result = await session.execute(
                select(
                    MeetingWeeklyStatsEntity.ldap,
                    MeetingWeeklyStatsEntity.calendar_id,
                    MeetingWeeklyStatsEntity.week_start,
                    MeetingWeeklyStatsEntity.seconds,
                    MeetingWeeklyStatsEntity.meetings,
                ).order_by(
                    MeetingWeeklyStatsEntity.week_start,
                    MeetingWeeklyStatsEntity.ldap,
                    MeetingWeeklyStatsEntity.calendar_id,
                )
            )
            return [tuple(r) for r in result.all()]

    async def test_replace_weeks_touches_only_its_weeks(self):
        await self.insert_entities([
            _row("alice", PERSONAL, WEEK_1, 3600, 2),
            _row("alice", PERSONAL, WEEK_2, 1800, 1),
            _row("bob", TEAM, WEEK_2, 900, 1),
        ])

        async with self.session_maker() as session:
            await self.repo.replace_weeks(
                session,
                {WEEK_2, WEEK_3},
                [
                    MeetingWeekCounts("alice", TEAM, WEEK_2, 2700, 3),
                    # No meeting: not stored.
                    MeetingWeekCounts("bob", PERSONAL, WEEK_3, 0, 0),
                ],
            )
            await session.commit()

        self.assertEqual(
            await self._rows(),
            [
                ("alice", PERSONAL, WEEK_1, 3600, 2),
                ("alice", TEAM, WEEK_2, 2700, 3),
            ],
        )

    async def test_replace_weeks_refuses_rows_outside_the_weeks(self):
        async with self.session_maker() as session:
            with self.assertRaises(ValueError):
                await self.repo.replace_weeks(
                    session,
                    {WEEK_1},
                    [MeetingWeekCounts("alice", PERSONAL, WEEK_2, 60, 1)],
                )

    async def test_has_rows(self):
        async with self.session_maker() as session:
            self.assertFalse(await self.repo.has_rows(session))
        await self.insert_entities([_row("alice", PERSONAL, WEEK_1, 60, 1)])

        async with self.session_maker() as session:
            self.assertTrue(await self.repo.has_rows(session))

    async def test_totals_add_up_each_ldap_over_the_weeks(self):
        await self.insert_entities([
            _row("alice", PERSONAL, WEEK_1, 3600, 2),
            _row("alice", TEAM, WEEK_2, 1200, 1),
            # Stored in another case.
            _row("Bob", PERSONAL, WEEK_1, 600, 3),
            # Outside the range.
            _row("alice", PERSONAL, WEEK_3, 99999, 50),
            _row("carol", PERSONAL, WEEK_1, 7200, 4),
        ])

        async with self.session_maker() as session:
            totals = await self.repo.totals_by_ldap(
                session,
                # A repeated ldap counts once; one with no meetings is absent.
                ["alice", "bob", "nobody", "alice"],
                WEEK_1,
                WEEK_2,
            )

        self.assertEqual(
            totals,
            {
                "alice": MeetingTotals(4800, 3),
                "bob": MeetingTotals(600, 3),
            },
        )

    async def test_totals_keep_only_the_calendars_asked_for(self):
        await self.insert_entities([
            _row("alice", PERSONAL, WEEK_1, 3600, 2),
            _row("alice", TEAM, WEEK_1, 1200, 1),
        ])

        async with self.session_maker() as session:
            totals = await self.repo.totals_by_ldap(
                session, ["alice"], WEEK_1, WEEK_1, calendar_ids=[TEAM]
            )

        self.assertEqual(totals, {"alice": MeetingTotals(1200, 1)})

    async def test_totals_of_no_ldaps_is_empty(self):
        async with self.session_maker() as session:
            self.assertEqual(
                await self.repo.totals_by_ldap(session, [], WEEK_1, WEEK_3), {}
            )


if __name__ == "__main__":
    unittest.main()
