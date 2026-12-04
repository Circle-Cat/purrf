import unittest
from datetime import datetime, timedelta, timezone

from backend.code_activity.github_counting import PullRecord
from backend.code_activity.github_events import (
    EVENT_ACCOUNTS_KEY,
    EVENTS_KEY,
    EVENTS_SINCE_KEY,
    GitHubEvents,
    account_events,
)
from backend.repository.code_weekly_stats_repository import CodeTotals
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

UTC = timezone.utc
SINCE = datetime(2026, 9, 7, tzinfo=UTC)
AUTHOR = 1001
OTHER_AUTHOR = 1003
REVIEWER = 1002


def _record(
    number,
    repo="purrf",
    author=AUTHOR,
    additions=10,
    merged=None,
    closed=None,
    reviewers=None,
):
    return PullRecord(
        repo=repo,
        number=number,
        author_id=author,
        additions=additions,
        merged_at=merged,
        closed_at=closed or merged,
        reviewers=reviewers or {},
    )


def _at(month, day, hour=12):
    return datetime(2026, month, day, hour, tzinfo=UTC)


class TestAccountEvents(unittest.TestCase):
    def test_counts_the_events_count_weeks_counts(self):
        records = [
            _record(1, merged=_at(11, 2), reviewers={REVIEWER: _at(11, 1)}),
            _record(2, author=OTHER_AUTHOR, closed=_at(11, 3)),
            # Still open: a review but nothing for the author.
            _record(3, reviewers={REVIEWER: _at(11, 4)}),
            # A bot or deleted account adds nothing as the author.
            _record(4, author=None, merged=_at(11, 5)),
        ]

        self.assertEqual(
            account_events(records, SINCE),
            {
                AUTHOR: {"merged:purrf#1": _at(11, 2).timestamp()},
                OTHER_AUTHOR: {"closed:purrf#2": _at(11, 3).timestamp()},
                REVIEWER: {
                    "reviewed:purrf#1": _at(11, 1).timestamp(),
                    "reviewed:purrf#3": _at(11, 4).timestamp(),
                },
            },
        )

    def test_a_review_before_since_leaves_the_merge_after_it(self):
        records = [
            _record(
                1,
                merged=SINCE + timedelta(days=1),
                reviewers={REVIEWER: SINCE - timedelta(days=1)},
            )
        ]

        self.assertEqual(
            account_events(records, SINCE),
            {AUTHOR: {"merged:purrf#1": (SINCE + timedelta(days=1)).timestamp()}},
        )

    def test_leaves_out_events_before_since(self):
        records = [
            _record(1, merged=datetime(2026, 9, 6, 23, 59, tzinfo=UTC)),
            _record(2, merged=SINCE),
        ]

        self.assertEqual(
            account_events(records, SINCE),
            {AUTHOR: {"merged:purrf#2": SINCE.timestamp()}},
        )


class TestGitHubEvents(unittest.TestCase):
    def setUp(self):
        self.redis = FakeRedis()
        self.events = GitHubEvents(self.redis)

    def _store(self, *records):
        for r in records:
            self.redis.set(f"github:pr:{r.repo}#{r.number}", r.model_dump_json())
        self.events.rebuild(records, SINCE)

    def test_covers_only_once_built_and_from_since_on(self):
        now = _at(11, 28)
        self.assertFalse(self.events.covers(SINCE, now))

        self.events.rebuild([], SINCE)

        self.assertTrue(self.events.covers(SINCE, now))
        self.assertTrue(self.events.covers(_at(11, 1), now))
        self.assertFalse(self.events.covers(datetime(2026, 9, 6, tzinfo=UTC), now))
        self.assertEqual(self.redis.get(EVENTS_SINCE_KEY), SINCE.isoformat())

    def test_covers_stops_once_the_earliest_records_may_have_expired(self):
        self.events.rebuild([], SINCE)
        # Records of events at SINCE live at least 90 days.
        expiry = SINCE + timedelta(days=90)

        self.assertTrue(self.events.covers(_at(11, 1), expiry - timedelta(seconds=1)))
        self.assertFalse(self.events.covers(_at(11, 1), expiry))

    def test_rebuild_overlapping_another_clears_the_other_sets_too(self):
        self._store(_record(1, merged=_at(11, 2)))

        def other_rebuild_commits():
            self.redis.delete(EVENTS_KEY.format(github_id=AUTHOR))
            self.redis.zadd(EVENTS_KEY.format(github_id=OTHER_AUTHOR), {"x": 1.0})
            self.redis.delete(EVENT_ACCOUNTS_KEY)
            self.redis.sadd(EVENT_ACCOUNTS_KEY, str(OTHER_AUTHOR))

        self.redis.before_commit = other_rebuild_commits
        self.events.rebuild([_record(2, author=REVIEWER, merged=_at(11, 3))], SINCE)

        self.assertEqual(
            list(self.redis.zsets), [EVENTS_KEY.format(github_id=REVIEWER)]
        )
        self.assertEqual(self.redis.smembers(EVENT_ACCOUNTS_KEY), {str(REVIEWER)})

    def test_rebuild_drops_accounts_left_without_events(self):
        self._store(_record(1, merged=_at(11, 2)))
        self.assertEqual(self.redis.smembers(EVENT_ACCOUNTS_KEY), {str(AUTHOR)})

        self.events.rebuild([], SINCE)

        self.assertEqual(self.redis.zsets, {})
        self.assertEqual(self.redis.smembers(EVENT_ACCOUNTS_KEY), set())

    def test_totals_count_to_the_moment_with_lines_from_the_records(self):
        self._store(
            _record(1, additions=7, merged=_at(11, 2, 0)),
            _record(2, additions=5, merged=_at(11, 9, 23)),
            # A day after the range ends.
            _record(3, additions=100, merged=_at(11, 10, 0)),
            _record(4, closed=_at(11, 3)),
            _record(5, author=OTHER_AUTHOR, reviewers={AUTHOR: _at(11, 4)}),
        )

        totals = self.events.totals(
            [AUTHOR, REVIEWER],
            _at(11, 2, 0),
            datetime(2026, 11, 9, 23, 59, 59, 999999, tzinfo=UTC),
        )

        self.assertEqual(
            totals, {AUTHOR: CodeTotals(merged=2, loc_merged=12, reviewed=1, closed=1)}
        )

    def test_totals_keep_only_the_repositories_asked_for(self):
        self._store(
            _record(1, repo="purrf", merged=_at(11, 2)),
            _record(2, repo="matcher", additions=3, merged=_at(11, 3)),
        )

        totals = self.events.totals(
            [AUTHOR], _at(11, 1, 0), _at(11, 30, 0), repos=["matcher"]
        )

        self.assertEqual(totals, {AUTHOR: CodeTotals(merged=1, loc_merged=3)})

    def test_totals_of_no_one_read_nothing(self):
        self.assertEqual(self.events.totals([], _at(11, 1), _at(11, 2)), {})


if __name__ == "__main__":
    unittest.main()
