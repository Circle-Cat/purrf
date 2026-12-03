import unittest
from datetime import date, datetime, timezone

from sqlalchemy import text

from backend.common.mentorship_enums import CommunicationMethod
from backend.entity.code_weekly_stats_entity import CodeWeeklyStatsEntity
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.users_entity import UsersEntity
from backend.repository.code_weekly_stats_repository import (
    CodeTotals,
    CodeWeekCounts,
    CodeWeeklyStatsRepository,
)
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)

WEEK_1 = date(2026, 6, 8)
WEEK_2 = date(2026, 6, 15)
WEEK_3 = date(2026, 6, 22)
# Distinct values so a column read in the wrong place shows up.
ALICE_GITHUB_ID = 4242
NOBODY_GITHUB_ID = 555
BOB_GITHUB_ID = 7731


def _make_user(first_name: str, github_user_id: int | None = None) -> UsersEntity:
    return UsersEntity(
        first_name=first_name,
        last_name="Test",
        timezone="UTC",
        timezone_updated_at=datetime.now(timezone.utc),
        communication_channel=CommunicationMethod.EMAIL,
        is_active=True,
        updated_timestamp=datetime.now(timezone.utc),
        github_user_id=github_user_id,
    )


def _gerrit(account, repo, week, merged=0, loc=0, reviewed=0, closed=0):
    return CodeWeeklyStatsEntity(
        source="gerrit",
        account=account,
        repo=repo,
        week_start=week,
        merged=merged,
        loc_merged=loc,
        reviewed=reviewed,
        closed=closed,
    )


class TestCodeWeeklyStatsRepository(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repo = CodeWeeklyStatsRepository()
        self.alice = _make_user("Alice", github_user_id=ALICE_GITHUB_ID)
        self.personal_only = _make_user("Personal", github_user_id=NOBODY_GITHUB_ID)
        # Two company addresses on one account: bob@, primary and first
        # alphabetically, and robert@.
        self.bob = _make_user("Bob", github_user_id=BOB_GITHUB_ID)
        await self.insert_entities([self.alice, self.personal_only, self.bob])
        await self.insert_entities([
            UserEmailsEntity(
                user_id=self.alice.user_id,
                email="alice@circlecat.org",
                otp_confirmed=True,
                is_primary=True,
            ),
            # Unconfirmed company address: must not give an ldap.
            UserEmailsEntity(
                user_id=self.personal_only.user_id,
                email="personal@circlecat.org",
                otp_confirmed=False,
                is_primary=False,
            ),
            UserEmailsEntity(
                user_id=self.personal_only.user_id,
                email="personal@gmail.com",
                otp_confirmed=True,
                is_primary=True,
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
        ])

    async def _github_rows(self):
        """Read GitHub rows back with plain SQL, past the identity map."""
        result = await self.session.execute(
            text(
                "SELECT account, repo, week_start, merged, loc_merged, reviewed, closed "
                "FROM code_weekly_stats WHERE source = 'github' "
                "ORDER BY week_start, account, repo"
            )
        )
        return [tuple(row) for row in result.all()]

    async def test_replace_writes_rows_and_skips_all_zero_rows(self):
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_1},
            [
                CodeWeekCounts(str(ALICE_GITHUB_ID), "purrf", WEEK_1, 2, 50, 3, 1),
                CodeWeekCounts("42", "purrf", WEEK_1),
            ],
        )

        self.assertEqual(
            await self._github_rows(),
            [(str(ALICE_GITHUB_ID), "purrf", WEEK_1, 2, 50, 3, 1)],
        )

    async def test_replace_clears_only_the_given_github_weeks(self):
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_1, WEEK_2},
            [
                CodeWeekCounts("1", "purrf", WEEK_1, merged=1),
                CodeWeekCounts("1", "purrf", WEEK_2, merged=1),
            ],
        )
        await self.insert_entities([_gerrit("alice", "purrf", WEEK_2, merged=9)])

        # A recount of week 2 in which account 1 no longer has anything.
        await self.repo.replace_github_weeks(
            self.session, {WEEK_2}, [CodeWeekCounts("2", "admin", WEEK_2, merged=4)]
        )

        self.assertEqual(
            await self._github_rows(),
            [
                ("1", "purrf", WEEK_1, 1, 0, 0, 0),
                ("2", "admin", WEEK_2, 4, 0, 0, 0),
            ],
        )
        gerrit = await self.session.execute(
            text("SELECT merged FROM code_weekly_stats WHERE source = 'gerrit'")
        )
        self.assertEqual(gerrit.scalars().all(), [9])

    async def test_replace_refuses_rows_outside_the_weeks_cleared(self):
        with self.assertRaises(ValueError):
            await self.repo.replace_github_weeks(
                self.session, {WEEK_1}, [CodeWeekCounts("1", "purrf", WEEK_2, merged=1)]
            )

    async def test_totals_add_gerrit_and_github_for_the_same_person(self):
        await self.insert_entities([
            _gerrit("alice", "purrf", WEEK_1, merged=3, loc=120, reviewed=1),
            _gerrit("someone", "purrf", WEEK_1, merged=7),
        ])
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_2},
            [
                CodeWeekCounts(str(ALICE_GITHUB_ID), "purrf", WEEK_2, 2, 50, 4, 1),
                CodeWeekCounts(str(ALICE_GITHUB_ID), "admin", WEEK_2, 1, 5, 0, 0),
            ],
        )

        totals = await self.repo.totals_by_ldap(
            self.session, ["alice", "absent"], WEEK_1, WEEK_2
        )

        self.assertEqual(totals, {"alice": CodeTotals(6, 175, 5, 1)})

    async def test_totals_respect_the_week_range_and_repos(self):
        await self.insert_entities([
            _gerrit("alice", "purrf", WEEK_1, merged=1),
            _gerrit("alice", "purrf", WEEK_2, merged=10),
            _gerrit("alice", "admin", WEEK_2, merged=100),
            _gerrit("alice", "purrf", WEEK_3, merged=1000),
        ])

        totals = await self.repo.totals_by_ldap(
            self.session, ["alice"], WEEK_2, WEEK_2, repos=["purrf"]
        )

        self.assertEqual(totals["alice"].merged, 10)

    async def test_unmatched_lists_github_accounts_no_user_has_claimed(self):
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_1},
            [
                CodeWeekCounts(str(NOBODY_GITHUB_ID), "purrf", WEEK_1, merged=5),
                CodeWeekCounts("999", "purrf", WEEK_1, merged=2),
                CodeWeekCounts("998", "purrf", WEEK_1, merged=9),
                CodeWeekCounts(str(ALICE_GITHUB_ID), "purrf", WEEK_1, merged=1),
            ],
        )

        totals = await self.repo.totals_by_ldap(
            self.session, ["personal", "alice"], WEEK_1, WEEK_1
        )
        unmatched = await self.repo.list_unmatched_github_accounts(self.session)

        # personal claimed their account but has no confirmed company
        # address, so no ldap stands for them; the account is still claimed.
        self.assertEqual(totals, {"alice": CodeTotals(merged=1)})
        self.assertEqual(list(unmatched.items()), [("998", 9), ("999", 2)])

    async def test_totals_count_every_row_of_a_person_with_two_company_addresses(self):
        await self.insert_entities([
            _gerrit("robert", "purrf", WEEK_1, merged=3),
            _gerrit("bob", "purrf", WEEK_1, merged=20),
        ])
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_2},
            [CodeWeekCounts(str(BOB_GITHUB_ID), "purrf", WEEK_2, merged=400)],
        )

        totals = await self.repo.totals_by_ldap(
            self.session, ["robert", "bob"], WEEK_1, WEEK_2
        )

        # Either ldap stands for the same person, who holds all three rows.
        self.assertEqual(
            totals,
            {"robert": CodeTotals(merged=423), "bob": CodeTotals(merged=423)},
        )

    async def test_totals_keep_a_leavers_gerrit_rows_without_a_purrf_account(self):
        await self.insert_entities([
            _gerrit("leaver", "purrf", WEEK_1, merged=2, loc=30),
            _gerrit("LEAVER", "admin", WEEK_1, merged=1),
        ])

        totals = await self.repo.totals_by_ldap(
            self.session, ["leaver"], WEEK_1, WEEK_1
        )

        self.assertEqual(totals, {"leaver": CodeTotals(merged=3, loc_merged=30)})

    async def test_totals_skip_gerrit_rows_under_an_unconfirmed_address(self):
        # personal@circlecat.org is unconfirmed, so the row names no user and
        # still counts under its own ldap, not under the account's GitHub id.
        await self.insert_entities([_gerrit("personal", "purrf", WEEK_1, merged=6)])
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_1},
            [CodeWeekCounts(str(NOBODY_GITHUB_ID), "purrf", WEEK_1, merged=50)],
        )

        totals = await self.repo.totals_by_ldap(
            self.session, ["personal"], WEEK_1, WEEK_1
        )

        self.assertEqual(totals, {"personal": CodeTotals(merged=6)})

    async def test_list_repos_merges_names_across_sources(self):
        await self.insert_entities([_gerrit("alice", "purrf", WEEK_1, merged=1)])
        await self.repo.replace_github_weeks(
            self.session,
            {WEEK_2},
            [
                CodeWeekCounts("1", "purrf", WEEK_2, merged=1),
                CodeWeekCounts("1", "admin", WEEK_2, merged=1),
            ],
        )

        self.assertEqual(await self.repo.list_repos(self.session), ["admin", "purrf"])

    async def test_github_ids_by_ldap_reads_the_confirmed_company_address(self):
        ids = await self.repo.github_ids_by_ldap(
            self.session, ["alice", "personal", "absent"]
        )

        # personal's company address is unconfirmed, so it gives no ldap.
        self.assertEqual(ids, {"alice": ALICE_GITHUB_ID})

    async def test_github_ids_by_ldap_answers_for_either_address_of_one_person(self):
        ids = await self.repo.github_ids_by_ldap(self.session, ["robert", "Bob"])

        self.assertEqual(ids, {"robert": BOB_GITHUB_ID, "Bob": BOB_GITHUB_ID})

    async def test_week_start_must_be_a_monday(self):
        with self.assertRaises(Exception):
            await self.insert_entities([
                _gerrit("alice", "purrf", date(2026, 6, 9), merged=1)
            ])


if __name__ == "__main__":
    unittest.main()
