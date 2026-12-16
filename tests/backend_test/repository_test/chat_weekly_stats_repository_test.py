import unittest
from datetime import date

from sqlalchemy import select

from backend.entity.chat_weekly_stats_entity import ChatWeeklyStatsEntity
from backend.repository.chat_weekly_stats_repository import (
    GOOGLE_CHAT_SOURCE as GOOGLE,
    MICROSOFT_CHAT_SOURCE as TEAMS,
    NO_SPACE,
    ChatWeekCounts,
    ChatWeeklyStatsRepository,
)
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)

WEEK_0 = date(2026, 6, 1)
WEEK_1 = date(2026, 6, 8)
WEEK_2 = date(2026, 6, 15)
WEEK_3 = date(2026, 6, 22)
SPACE_A = "AAAAspaceA"
SPACE_B = "AAAAspaceB"


def _row(source, ldap, space, week, messages):
    return ChatWeeklyStatsEntity(
        source=source, ldap=ldap, space=space, week_start=week, messages=messages
    )


class TestChatWeeklyStatsRepository(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repo = ChatWeeklyStatsRepository()

    async def _rows(self):
        stats = ChatWeeklyStatsEntity
        result = await self.session.execute(
            select(
                stats.source, stats.ldap, stats.space, stats.week_start, stats.messages
            ).order_by(stats.week_start, stats.source, stats.ldap, stats.space)
        )
        return [tuple(r) for r in result.all()]

    async def test_replace_weeks_touches_only_its_weeks_and_source(self):
        await self.insert_entities([
            _row(GOOGLE, "alice", SPACE_A, WEEK_1, 4),
            _row(GOOGLE, "alice", SPACE_A, WEEK_2, 7),
            _row(GOOGLE, "bob", SPACE_B, WEEK_2, 2),
            _row(TEAMS, "alice", NO_SPACE, WEEK_2, 9),
        ])

        await self.repo.replace_weeks(
            self.session,
            GOOGLE,
            {WEEK_2, WEEK_3},
            [
                ChatWeekCounts("alice", SPACE_A, WEEK_2, 5),
                ChatWeekCounts("carol", SPACE_B, WEEK_3, 1),
            ],
        )

        self.assertEqual(
            await self._rows(),
            [
                (GOOGLE, "alice", SPACE_A, WEEK_1, 4),
                (GOOGLE, "alice", SPACE_A, WEEK_2, 5),
                (TEAMS, "alice", NO_SPACE, WEEK_2, 9),
                (GOOGLE, "carol", SPACE_B, WEEK_3, 1),
            ],
        )

    async def test_replace_weeks_skips_rows_without_messages(self):
        await self.repo.replace_weeks(
            self.session,
            TEAMS,
            {WEEK_1},
            [
                ChatWeekCounts("alice", NO_SPACE, WEEK_1, 0),
                ChatWeekCounts("bob", NO_SPACE, WEEK_1, 3),
            ],
        )

        self.assertEqual(await self._rows(), [(TEAMS, "bob", NO_SPACE, WEEK_1, 3)])

    async def test_replace_weeks_refuses_rows_outside_its_weeks(self):
        with self.assertRaises(ValueError):
            await self.repo.replace_weeks(
                self.session,
                GOOGLE,
                {WEEK_1},
                [ChatWeekCounts("alice", SPACE_A, WEEK_2, 1)],
            )

    async def test_latest_week_is_per_source(self):
        await self.insert_entities([
            _row(TEAMS, "alice", NO_SPACE, WEEK_2, 1),
            _row(TEAMS, "bob", NO_SPACE, WEEK_1, 1),
        ])

        self.assertIsNone(await self.repo.latest_week(self.session, GOOGLE))
        self.assertEqual(await self.repo.latest_week(self.session, TEAMS), WEEK_2)

    async def test_counts_by_ldap_adds_up_weeks_per_space(self):
        await self.insert_entities([
            _row(GOOGLE, "alice", SPACE_A, WEEK_0, 1000),
            _row(GOOGLE, "alice", SPACE_A, WEEK_1, 4),
            _row(GOOGLE, "alice", SPACE_A, WEEK_2, 7),
            _row(GOOGLE, "alice", SPACE_B, WEEK_2, 2),
            _row(GOOGLE, "alice", SPACE_A, WEEK_3, 100),
            _row(GOOGLE, "bob", SPACE_A, WEEK_1, 3),
            _row(TEAMS, "alice", NO_SPACE, WEEK_1, 50),
        ])

        counts = await self.repo.counts_by_ldap(
            self.session, GOOGLE, ["alice", "bob", "dave"], WEEK_1, WEEK_2
        )

        self.assertEqual(
            counts, {"alice": {SPACE_A: 11, SPACE_B: 2}, "bob": {SPACE_A: 3}}
        )

    async def test_counts_by_ldap_only_the_spaces_asked_for(self):
        await self.insert_entities([
            _row(GOOGLE, "alice", SPACE_A, WEEK_1, 4),
            _row(GOOGLE, "alice", SPACE_B, WEEK_1, 2),
        ])

        counts = await self.repo.counts_by_ldap(
            self.session, GOOGLE, ["alice"], WEEK_1, WEEK_1, [SPACE_B]
        )

        self.assertEqual(counts, {"alice": {SPACE_B: 2}})

    async def test_counts_by_ldap_ignores_case_and_answers_as_asked(self):
        await self.insert_entities([
            _row(TEAMS, "Alice", NO_SPACE, WEEK_1, 6),
            _row(TEAMS, "alice", NO_SPACE, WEEK_1, 1),
        ])

        counts = await self.repo.counts_by_ldap(
            self.session, TEAMS, ["alice", "ALICE"], WEEK_1, WEEK_1
        )

        self.assertEqual(counts, {"alice": {NO_SPACE: 7}, "ALICE": {NO_SPACE: 7}})

    async def test_counts_by_ldap_with_no_spaces_counts_none(self):
        await self.insert_entities([_row(GOOGLE, "alice", SPACE_A, WEEK_1, 4)])

        counts = await self.repo.counts_by_ldap(
            self.session, GOOGLE, ["alice"], WEEK_1, WEEK_1, []
        )

        self.assertEqual(counts, {})

    async def test_counts_by_ldap_with_nobody(self):
        self.assertEqual(
            await self.repo.counts_by_ldap(self.session, GOOGLE, [], WEEK_1, WEEK_2),
            {},
        )


if __name__ == "__main__":
    unittest.main()
