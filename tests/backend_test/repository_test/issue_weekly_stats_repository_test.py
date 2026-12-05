import unittest
from datetime import date, datetime, timezone

from sqlalchemy import select

from backend.common.mentorship_enums import CommunicationMethod
from backend.entity.issue_weekly_stats_entity import IssueWeeklyStatsEntity
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.users_entity import UsersEntity
from backend.repository.issue_weekly_stats_repository import (
    JIRA_SOURCE,
    LINEAR_SOURCE,
    IssueTotals,
    IssueWeekCounts,
    IssueWeeklyStatsRepository,
)
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)

WEEK_1 = date(2026, 6, 8)
WEEK_2 = date(2026, 6, 15)
WEEK_3 = date(2026, 6, 22)
# Distinct project ids, so a column read in the wrong place shows up.
PURRF = "10100"
MATCHER = "10213"
LINEAR_PROJECT = "4f2c9a1e-7b3d-4c8e-9a21-5d6f0b8c3e17"


def _make_user(first_name: str) -> UsersEntity:
    return UsersEntity(
        first_name=first_name,
        last_name="Test",
        timezone="UTC",
        timezone_updated_at=datetime.now(timezone.utc),
        communication_channel=CommunicationMethod.EMAIL,
        is_active=True,
        updated_timestamp=datetime.now(timezone.utc),
    )


def _row(source, account, project, week, done, points=0.0):
    return IssueWeeklyStatsEntity(
        source=source,
        account=account,
        project=project,
        week_start=week,
        done=done,
        done_points=points,
    )


class TestIssueWeeklyStatsRepository(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repo = IssueWeeklyStatsRepository()
        self.alice = _make_user("Alice")
        # Two company addresses on one account: bob@ and robert@.
        self.bob = _make_user("Bob")
        self.unconfirmed = _make_user("Unconfirmed")
        await self.insert_entities([self.alice, self.bob, self.unconfirmed])
        await self.insert_entities([
            UserEmailsEntity(
                user_id=self.alice.user_id,
                email="alice@circlecat.org",
                otp_confirmed=True,
                is_primary=True,
            ),
            UserEmailsEntity(
                user_id=self.alice.user_id,
                email="Alice.Home@example.com",
                otp_confirmed=True,
                is_primary=False,
            ),
            # Alice's, but never confirmed: counts for no one.
            UserEmailsEntity(
                user_id=self.alice.user_id,
                email="alice.old@example.com",
                otp_confirmed=False,
                is_primary=False,
            ),
            UserEmailsEntity(
                user_id=self.bob.user_id,
                email="bob@circlecat.org",
                otp_confirmed=True,
                is_primary=True,
            ),
            UserEmailsEntity(
                user_id=self.bob.user_id,
                email="robert@circlecat.org",
                otp_confirmed=True,
                is_primary=False,
            ),
            # Unconfirmed: must not tie anything to this user.
            UserEmailsEntity(
                user_id=self.unconfirmed.user_id,
                email="unconfirmed@circlecat.org",
                otp_confirmed=False,
                is_primary=False,
            ),
            # Confirmed, but not a company address, so the ldap still names
            # no one.
            UserEmailsEntity(
                user_id=self.unconfirmed.user_id,
                email="unconfirmed.home@example.com",
                otp_confirmed=True,
                is_primary=True,
            ),
        ])

    async def _rows(self):
        async with self.session_maker() as session:
            result = await session.execute(
                select(
                    IssueWeeklyStatsEntity.source,
                    IssueWeeklyStatsEntity.account,
                    IssueWeeklyStatsEntity.project,
                    IssueWeeklyStatsEntity.week_start,
                    IssueWeeklyStatsEntity.done,
                    IssueWeeklyStatsEntity.done_points,
                ).order_by(
                    IssueWeeklyStatsEntity.source,
                    IssueWeeklyStatsEntity.week_start,
                    IssueWeeklyStatsEntity.account,
                )
            )
            return [tuple(r) for r in result.all()]

    async def test_replace_weeks_touches_only_its_source_and_weeks(self):
        await self.insert_entities([
            _row(JIRA_SOURCE, "alice", PURRF, WEEK_1, 4, 5.0),
            _row(JIRA_SOURCE, "alice", PURRF, WEEK_2, 3, 2.0),
            _row(JIRA_SOURCE, "bob", PURRF, WEEK_2, 1, 1.0),
            _row(LINEAR_SOURCE, "alice@circlecat.org", LINEAR_PROJECT, WEEK_2, 6),
        ])

        async with self.session_maker() as session:
            await self.repo.replace_weeks(
                session,
                JIRA_SOURCE,
                {WEEK_2, WEEK_3},
                [
                    IssueWeekCounts("alice", MATCHER, WEEK_2, 2, 1.5),
                    # Nothing done: not stored.
                    IssueWeekCounts("bob", PURRF, WEEK_3, 0),
                ],
            )
            await session.commit()

        self.assertEqual(
            await self._rows(),
            [
                (JIRA_SOURCE, "alice", PURRF, WEEK_1, 4, 5.0),
                (JIRA_SOURCE, "alice", MATCHER, WEEK_2, 2, 1.5),
                (LINEAR_SOURCE, "alice@circlecat.org", LINEAR_PROJECT, WEEK_2, 6, 0.0),
            ],
        )

    async def test_replace_weeks_refuses_rows_outside_the_weeks(self):
        async with self.session_maker() as session:
            with self.assertRaises(ValueError):
                await self.repo.replace_weeks(
                    session,
                    JIRA_SOURCE,
                    {WEEK_1},
                    [IssueWeekCounts("alice", PURRF, WEEK_2, 1)],
                )

    async def test_has_rows_per_source(self):
        async with self.session_maker() as session:
            self.assertFalse(await self.repo.has_rows(session, JIRA_SOURCE))
        await self.insert_entities([
            _row(LINEAR_SOURCE, "alice@circlecat.org", LINEAR_PROJECT, WEEK_1, 1)
        ])

        async with self.session_maker() as session:
            self.assertFalse(await self.repo.has_rows(session, JIRA_SOURCE))
            self.assertTrue(await self.repo.has_rows(session, LINEAR_SOURCE))

    async def test_totals_add_every_row_the_user_holds(self):
        await self.insert_entities([
            _row(JIRA_SOURCE, "alice", PURRF, WEEK_1, 4, 5.0),
            # Linear by a confirmed personal address, in another case.
            _row(LINEAR_SOURCE, "alice.home@example.com", LINEAR_PROJECT, WEEK_2, 6),
            # Bob's second company address, in another case.
            _row(JIRA_SOURCE, "Robert", MATCHER, WEEK_1, 2, 3.0),
            _row(JIRA_SOURCE, "bob", PURRF, WEEK_2, 1, 0.5),
            # A leaver with no Purrf account keeps their history, under any
            # case.
            _row(JIRA_SOURCE, "Carol", PURRF, WEEK_1, 7, 8.0),
            _row(LINEAR_SOURCE, "Carol@circlecat.org", LINEAR_PROJECT, WEEK_2, 12),
            # An unconfirmed company address names nobody, so the user's rows
            # under other addresses are not this ldap's.
            _row(JIRA_SOURCE, "unconfirmed", PURRF, WEEK_1, 9, 9.0),
            _row(
                LINEAR_SOURCE,
                "unconfirmed.home@example.com",
                LINEAR_PROJECT,
                WEEK_1,
                11,
            ),
            # Outside the range.
            _row(JIRA_SOURCE, "alice", PURRF, WEEK_3, 100, 100.0),
        ])

        async with self.session_maker() as session:
            totals = await self.repo.totals_by_ldap(
                session,
                # A repeated ldap counts once.
                ["alice", "bob", "carol", "unconfirmed", "nobody", "alice"],
                WEEK_1,
                WEEK_2,
            )

        self.assertEqual(
            totals,
            {
                "alice": IssueTotals(10, 5.0),
                "bob": IssueTotals(3, 3.5),
                "carol": IssueTotals(19, 8.0),
                # Only the Jira row under this very ldap, as for a leaver.
                "unconfirmed": IssueTotals(9, 9.0),
            },
        )

    async def test_totals_keep_only_the_projects_asked_for(self):
        await self.insert_entities([
            _row(JIRA_SOURCE, "alice", PURRF, WEEK_1, 4, 5.0),
            _row(JIRA_SOURCE, "alice", MATCHER, WEEK_1, 2, 1.0),
            _row(LINEAR_SOURCE, "alice@circlecat.org", LINEAR_PROJECT, WEEK_1, 6),
        ])

        async with self.session_maker() as session:
            totals = await self.repo.totals_by_ldap(
                session, ["alice"], WEEK_1, WEEK_1, projects=[MATCHER, LINEAR_PROJECT]
            )

        self.assertEqual(totals, {"alice": IssueTotals(8, 1.0)})

    async def test_totals_of_no_one_read_nothing(self):
        async with self.session_maker() as session:
            self.assertEqual(
                await self.repo.totals_by_ldap(session, [], WEEK_1, WEEK_2), {}
            )

    async def test_linear_accounts_are_the_users_confirmed_addresses(self):
        async with self.session_maker() as session:
            accounts = await self.repo.linear_accounts_by_ldap(
                session, ["alice", "Bob", "robert", "unconfirmed", "left"]
            )

        self.assertEqual(
            accounts,
            {
                "alice": {"alice@circlecat.org", "alice.home@example.com"},
                "Bob": {"bob@circlecat.org", "robert@circlecat.org"},
                # Bob's other company address names the same user.
                "robert": {"bob@circlecat.org", "robert@circlecat.org"},
                # Not confirmed, or no account at all: the company address
                # alone, as for a leaver.
                "unconfirmed": {"unconfirmed@circlecat.org"},
                "left": {"left@circlecat.org"},
            },
        )

    async def test_linear_accounts_of_ldaps_differing_in_case_are_both_kept(self):
        async with self.session_maker() as session:
            accounts = await self.repo.linear_accounts_by_ldap(
                session, ["alice", "ALICE"]
            )

        self.assertEqual(accounts["alice"], accounts["ALICE"])
        self.assertIn("alice.home@example.com", accounts["ALICE"])

    async def test_linear_accounts_of_no_one_read_nothing(self):
        async with self.session_maker() as session:
            self.assertEqual(await self.repo.linear_accounts_by_ldap(session, []), {})

    async def test_linear_accounts_count_the_rows_totals_add_up(self):
        """The two reads must agree on whose Linear rows are whose."""
        await self.insert_entities([
            _row(LINEAR_SOURCE, "alice.home@example.com", LINEAR_PROJECT, WEEK_1, 2),
            _row(LINEAR_SOURCE, "alice.old@example.com", LINEAR_PROJECT, WEEK_1, 11),
            _row(LINEAR_SOURCE, "robert@circlecat.org", LINEAR_PROJECT, WEEK_1, 3),
            _row(LINEAR_SOURCE, "left@circlecat.org", LINEAR_PROJECT, WEEK_1, 5),
            _row(
                LINEAR_SOURCE, "unconfirmed.home@example.com", LINEAR_PROJECT, WEEK_1, 7
            ),
        ])
        ldaps = ["alice", "bob", "left", "unconfirmed"]

        async with self.session_maker() as session:
            totals = await self.repo.totals_by_ldap(session, ldaps, WEEK_1, WEEK_1)
            accounts = await self.repo.linear_accounts_by_ldap(session, ldaps)
            rows = dict(
                (
                    await session.execute(
                        select(
                            IssueWeeklyStatsEntity.account, IssueWeeklyStatsEntity.done
                        ).where(IssueWeeklyStatsEntity.source == LINEAR_SOURCE)
                    )
                ).all()
            )

        for ldap in ldaps:
            from_accounts = sum(rows.get(a, 0) for a in accounts[ldap])
            self.assertEqual(from_accounts, totals.get(ldap, IssueTotals()).done, ldap)


if __name__ == "__main__":
    unittest.main()
