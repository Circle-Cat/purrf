import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock

from backend.common.github_client import Actor, PullActivity
from tools.github_identity_backfill import (
    Account,
    collect_accounts,
    normalize_email,
    propose,
    render_sql,
)

NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)


def _pull(number, author, merged=True):
    return PullActivity(
        number=number,
        state="MERGED" if merged else "OPEN",
        is_draft=False,
        additions=1,
        merged_at=NOW if merged else None,
        closed_at=NOW if merged else None,
        updated_at=NOW,
        author=author,
    )


class TestNormalizeEmail(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(normalize_email("AQLI@u.circlecat.org"), "aqli@circlecat.org")
        self.assertEqual(normalize_email("me@gmail.com"), "me@gmail.com")
        self.assertIsNone(normalize_email("1+x@users.noreply.github.com"))
        self.assertIsNone(normalize_email(""))
        self.assertIsNone(normalize_email(None))


class TestCollectAccounts(unittest.TestCase):
    def test_counts_merged_pulls_by_people_and_reads_their_commit_addresses(self):
        anqi = Actor(103280095, "iqna126", False)
        bot = Actor(9, "purrf-bot", True)
        client = MagicMock()
        client.list_repositories.return_value = ["purrf"]
        client.list_pulls.return_value = iter([
            _pull(1, anqi),
            _pull(2, anqi, merged=False),
            _pull(3, bot),
            _pull(4, None),
        ])
        client.list_pull_commits.return_value = [
            {"commit": {"author": {"email": "aqli@u.circlecat.org"}}},
            {"commit": {"author": {"email": "1+iqna126@users.noreply.github.com"}}},
        ]

        accounts = collect_accounts(client)

        self.assertEqual(list(accounts), [103280095])
        self.assertEqual(accounts[103280095].merged, 1)
        self.assertEqual(accounts[103280095].emails, {"aqli@circlecat.org"})
        client.list_pull_commits.assert_called_once_with("Circle-Cat", "purrf", 1)


class TestPropose(unittest.TestCase):
    def test_matches_one_user_and_leaves_the_rest_with_a_reason(self):
        accounts = {
            1: Account(1, "anqi", merged=9, emails={"aqli@circlecat.org"}),
            2: Account(2, "noreply-only", merged=3),
            3: Account(3, "stranger", merged=2, emails={"x@gmail.com"}),
            4: Account(
                4, "two-people", merged=1, emails={"a@circlecat.org", "b@circlecat.org"}
            ),
            5: Account(5, "already-claimed", merged=1, emails={"c@circlecat.org"}),
            6: Account(6, "user-taken", merged=1, emails={"d@circlecat.org"}),
        }
        users_by_email = {
            "aqli@circlecat.org": {177},
            "a@circlecat.org": {10},
            "b@circlecat.org": {11},
            "c@circlecat.org": {12},
            "d@circlecat.org": {13},
        }
        claimed = {12: 5, 13: 99}

        matches, left = propose(accounts, users_by_email, claimed)

        self.assertEqual(
            [(a.login, uid, email) for a, uid, email in matches],
            [("anqi", 177, "aqli@circlecat.org")],
        )
        reasons = {a.login: why for a, why in left}
        self.assertIn("noreply", reasons["noreply-only"])
        self.assertIn("no confirmed", reasons["stranger"])
        self.assertIn("several users", reasons["two-people"])
        self.assertIn("already has", reasons["user-taken"])
        self.assertNotIn("already-claimed", reasons)

    def test_two_accounts_for_one_user_propose_only_the_busier_one(self):
        accounts = {
            1: Account(1, "main", merged=9, emails={"m@circlecat.org"}),
            2: Account(2, "alt", merged=1, emails={"m@circlecat.org"}),
        }

        matches, left = propose(accounts, {"m@circlecat.org": {5}}, {})

        self.assertEqual([a.login for a, _, _ in matches], ["main"])
        self.assertEqual([a.login for a, _ in left], ["alt"])


class TestRenderSql(unittest.TestCase):
    def test_only_fills_empty_ids_and_lists_the_rest(self):
        sql = render_sql(
            [(Account(103280095, "iqna126", merged=9), 177, "aqli@circlecat.org")],
            [(Account(2, "ghost", merged=3), "no confirmed Purrf address matches")],
        )

        self.assertIn(
            "UPDATE users SET github_user_id = 103280095 WHERE user_id = 177 "
            "AND github_user_id IS NULL;",
            sql,
        )
        self.assertTrue(
            sql.index("BEGIN;") < sql.index("UPDATE") < sql.index("COMMIT;")
        )
        self.assertIn("ghost (id 2, 3 merged): no confirmed", sql)


if __name__ == "__main__":
    unittest.main()
