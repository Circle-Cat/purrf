import fnmatch
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from backend.code_activity.github_counting import PullRecord
from backend.code_activity.github_sync_service import (
    LAST_SUCCESS_KEY,
    OPEN_PULLS_KEY,
    PULL_RECORD_TTL,
    GitHubSyncService,
)
from backend.common.github_client import Activity, Actor, PullActivity
from backend.repository.code_weekly_stats_repository import CodeWeekCounts

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 6, 0, tzinfo=UTC)
THIS_WEEK = date(2026, 11, 23)
AUTHOR = Actor(1001, "author-one", False)
REVIEWER = Actor(1002, "reviewer-two", False)


class FakeRedis:
    """Just enough of redis-py, with decoded responses, for this service."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.expiry: dict[str, timedelta] = {}
        self.hashes: dict[str, dict[str, str]] = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value
        if ex is not None:
            self.expiry[key] = ex

    def mget(self, keys):
        return [self.values.get(k) for k in keys]

    def scan_iter(self, match, count=None):
        return [k for k in list(self.values) if fnmatch.fnmatchcase(k, match)]

    def delete(self, key):
        self.values.pop(key, None)
        self.hashes.pop(key, None)

    def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update({k: str(v) for k, v in mapping.items()})

    def pipeline(self, transaction=True):
        redis = self
        calls = []

        class Pipe:
            def __getattr__(self, name):
                return lambda *a, **k: calls.append((name, a, k))

            def execute(self):
                for name, args, kwargs in calls:
                    getattr(redis, name)(*args, **kwargs)

        return Pipe()


def _pull(number, merged_at=None, reviews=(), state="MERGED", is_draft=False):
    return PullActivity(
        number=number,
        state=state,
        is_draft=is_draft,
        additions=10,
        merged_at=merged_at,
        closed_at=merged_at,
        updated_at=merged_at or NOW,
        author=AUTHOR,
        reviews=list(reviews),
    )


class TestGitHubSyncService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.list_repositories.return_value = ["purrf"]
        self.pulls: list[PullActivity] = []
        self.open_pulls: list[PullActivity] = []
        self.client.list_pulls.side_effect = (
            lambda owner, repo, since, open_only=False: (
                iter(self.open_pulls if open_only else self.pulls)
            )
        )
        self.redis = FakeRedis()
        self.repo = MagicMock()
        self.repo.replace_github_weeks = AsyncMock()
        self.session = MagicMock()
        self.session.commit = AsyncMock()
        # Record the order of the writes that matter.
        self.order = []
        self.repo.replace_github_weeks.side_effect = lambda *a: self.order.append(
            "replace"
        )
        self.session.commit.side_effect = lambda: self.order.append("commit")
        self.service = GitHubSyncService(
            logger=MagicMock(),
            github_client=self.client,
            redis_client=self.redis,
            code_weekly_stats_repository=self.repo,
            now=lambda: NOW,
        )

    def _replaced(self):
        _, weeks, rows = self.repo.replace_github_weeks.await_args.args
        return weeks, rows

    async def test_unconfigured_service_refuses(self):
        service = GitHubSyncService(MagicMock(), None, self.redis, self.repo)

        self.assertFalse(service.is_configured)
        with self.assertRaises(RuntimeError):
            await service.sync(self.session)

    async def test_first_run_reads_everything_and_counts_every_week(self):
        old_merge = datetime(2026, 6, 15, 10, tzinfo=UTC)
        recent_merge = datetime(2026, 11, 25, 10, tzinfo=UTC)
        self.pulls = [
            _pull(2, recent_merge, reviews=[Activity(recent_merge, REVIEWER)]),
            _pull(1, old_merge),
        ]

        report = await self.service.sync(self.session)

        self.assertIsNone(self.client.list_pulls.call_args_list[0].args[2])
        weeks, rows = self._replaced()
        self.assertIn(date(2026, 6, 15), weeks)
        self.assertEqual(len(weeks), 13)  # 12 recent weeks plus June's
        self.assertEqual(
            rows,
            [
                CodeWeekCounts(str(AUTHOR.id), "purrf", date(2026, 6, 15), 1, 10),
                CodeWeekCounts(str(AUTHOR.id), "purrf", THIS_WEEK, 1, 10),
                CodeWeekCounts(str(REVIEWER.id), "purrf", THIS_WEEK, reviewed=1),
            ],
        )
        self.assertTrue(report["backfill"])
        # Only the pull request inside the expiry window is kept.
        self.assertEqual(
            list(self.redis.values), ["github:pr:purrf#2", LAST_SUCCESS_KEY]
        )
        self.assertEqual(self.redis.expiry["github:pr:purrf#2"], PULL_RECORD_TTL)

    async def test_later_run_reads_from_a_day_before_the_last_success(self):
        self.redis.set(LAST_SUCCESS_KEY, "2026-11-27T06:00:00+00:00")

        report = await self.service.sync(self.session)

        self.assertEqual(
            self.client.list_pulls.call_args_list[0].args[2],
            datetime(2026, 11, 26, 6, 0, tzinfo=UTC),
        )
        weeks, _ = self._replaced()
        self.assertEqual(len(weeks), 12)
        self.assertEqual(max(weeks), THIS_WEEK)
        self.assertFalse(report["backfill"])

    async def test_later_run_recounts_from_stored_records_and_fresh_ones(self):
        self.redis.set(LAST_SUCCESS_KEY, "2026-11-27T06:00:00+00:00")
        earlier = datetime(2026, 11, 10, 10, tzinfo=UTC)
        # Stored from an earlier run and not changed since.
        stored = PullRecord(
            repo="purrf",
            number=5,
            author_id=AUTHOR.id,
            additions=7,
            merged_at=earlier,
            closed_at=earlier,
            reviewers={},
        )
        self.redis.set("github:pr:purrf#5", stored.model_dump_json())
        # Stored before, and changed now: the fresh copy wins.
        stale = PullRecord(
            repo="purrf",
            number=6,
            author_id=AUTHOR.id,
            additions=1,
            merged_at=None,
            closed_at=None,
            reviewers={},
        )
        self.redis.set("github:pr:purrf#6", stale.model_dump_json())
        merged = datetime(2026, 11, 26, 10, tzinfo=UTC)
        self.pulls = [_pull(6, merged)]

        await self.service.sync(self.session)

        _, rows = self._replaced()
        self.assertEqual(
            rows,
            [
                CodeWeekCounts(str(AUTHOR.id), "purrf", date(2026, 11, 9), 1, 7),
                CodeWeekCounts(str(AUTHOR.id), "purrf", THIS_WEEK, 1, 10),
            ],
        )

    async def test_writes_open_counts_and_last_success_after_commit(self):
        self.open_pulls = [
            _pull(8, state="OPEN"),
            _pull(9, state="OPEN"),
            _pull(10, state="OPEN", is_draft=True),
        ]
        self.redis.hset(OPEN_PULLS_KEY, {"1": 5})

        await self.service.sync(self.session)

        self.assertEqual(self.order, ["replace", "commit"])
        self.assertEqual(self.redis.hashes[OPEN_PULLS_KEY], {str(AUTHOR.id): "2"})
        self.assertEqual(self.redis.get(LAST_SUCCESS_KEY), NOW.isoformat())

    async def test_failed_write_leaves_last_success_alone(self):
        self.redis.set(LAST_SUCCESS_KEY, "2026-11-27T06:00:00+00:00")
        self.repo.replace_github_weeks.side_effect = RuntimeError("db down")

        with self.assertRaises(RuntimeError):
            await self.service.sync(self.session)

        self.session.commit.assert_not_awaited()
        self.assertEqual(self.redis.get(LAST_SUCCESS_KEY), "2026-11-27T06:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
