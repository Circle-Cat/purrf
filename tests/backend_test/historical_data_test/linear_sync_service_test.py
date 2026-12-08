"""The daily Linear sync: weekly rows in Postgres, recent detail in Redis."""

import json
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from backend.common.linear_client import NO_PROJECT, LinearIssue
from backend.historical_data.linear_issues import (
    DONE_ACCOUNTS_KEY,
    DONE_DETAILS_KEY,
    DONE_KEY,
    DONE_SINCE_KEY,
    IN_PROGRESS_KEY,
    OPEN_ACCOUNTS_KEY,
    OPEN_INDEX_KEY,
    OPEN_KEY,
    PROJECTS_KEY,
    TODO_KEY,
    LinearIssues,
    open_field,
)
from backend.historical_data.linear_sync_service import LinearSyncService, count_weeks
from backend.repository.issue_weekly_stats_repository import (
    LINEAR_SOURCE,
    IssueWeekCounts,
)
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

# Friday. The window is the 12 weeks from Monday 2026-09-14.
NOW = datetime(2026, 12, 4, 15, 30, tzinfo=timezone.utc)
WINDOW_MONDAY = date(2026, 9, 14)
WINDOW_WEEKS = {WINDOW_MONDAY + timedelta(weeks=i) for i in range(12)}

PROJECT_A = "project-a-id"
PROJECT_B = "project-b-id"
ALICE = "alice@example.org"
BOB = "bob@example.org"


def _issue(
    identifier,
    email,
    completed_at=None,
    project=PROJECT_A,
    state="completed",
):
    return LinearIssue(
        identifier=identifier,
        title=f"Title of {identifier}",
        url=f"https://linear.example/{identifier}",
        project_id=project,
        assignee_email=email,
        state_type=state,
        completed_at=completed_at,
    )


def _at(day: date, hour=12, minute=0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


class FakeRepository:
    def __init__(self, has_rows):
        self._has_rows = has_rows
        self.replaced = None

    async def has_rows(self, session, source):
        assert source == LINEAR_SOURCE
        return self._has_rows

    async def replace_weeks(self, session, source, week_starts, rows):
        # As the real one does: a row outside the weeks cleared is refused.
        assert {row.week_start for row in rows} <= set(week_starts)
        self.replaced = (source, set(week_starts), sorted(rows, key=_row_key))


def _row_key(row: IssueWeekCounts):
    return (row.account, row.project, row.week_start)


class TestCountWeeks(unittest.TestCase):
    def test_counts_per_assignee_project_and_monday_based_week(self):
        sunday_late = datetime(2026, 11, 29, 23, 59, tzinfo=timezone.utc)
        monday_start = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)
        rows = count_weeks([
            _issue("CIR-1", ALICE, sunday_late),
            _issue("CIR-2", ALICE, monday_start),
            _issue("CIR-3", ALICE, monday_start + timedelta(days=2)),
            _issue("OPS-4", ALICE, monday_start, project=PROJECT_B),
            _issue("CIR-5", BOB, monday_start),
        ])

        self.assertEqual(
            sorted(rows, key=_row_key),
            [
                IssueWeekCounts(ALICE, PROJECT_A, date(2026, 11, 23), done=1),
                IssueWeekCounts(ALICE, PROJECT_A, date(2026, 11, 30), done=2),
                IssueWeekCounts(ALICE, PROJECT_B, date(2026, 11, 30), done=1),
                IssueWeekCounts(BOB, PROJECT_A, date(2026, 11, 30), done=1),
            ],
        )

    def test_a_finish_time_in_another_zone_lands_in_its_utc_week(self):
        # Monday 01:00 at UTC+8 is Sunday 17:00 UTC.
        plus_eight = timezone(timedelta(hours=8))
        rows = count_weeks([
            _issue("CIR-1", ALICE, datetime(2026, 11, 30, 1, 0, tzinfo=plus_eight))
        ])

        self.assertEqual([row.week_start for row in rows], [date(2026, 11, 23)])

    def test_unassigned_and_unfinished_issues_count_for_no_one(self):
        rows = count_weeks([
            _issue("CIR-1", None, _at(date(2026, 11, 30))),
            _issue("CIR-2", ALICE, None, state="started"),
        ])

        self.assertEqual(rows, [])


class TestLinearSyncService(unittest.IsolatedAsyncioTestCase):
    def _service(self, has_rows, finished, open_issues=()):
        self.client = MagicMock()
        self.client.list_completed.return_value = iter(finished)
        self.client.list_open.return_value = iter(open_issues)
        self.client.list_projects.return_value = {
            PROJECT_A: "Chat Service",
            PROJECT_B: "Feed Service",
        }
        self.redis = FakeRedis()
        self.repository = FakeRepository(has_rows)
        self.session = AsyncMock()
        return LinearSyncService(
            logger=MagicMock(),
            linear_client=self.client,
            redis_client=self.redis,
            issue_weekly_stats_repository=self.repository,
            now=lambda: NOW,
        )

    async def test_first_run_reads_every_finished_issue_and_writes_every_week(self):
        old_week = date(2026, 5, 4)
        service = self._service(
            has_rows=False,
            finished=[
                _issue("CIR-1", ALICE, _at(old_week + timedelta(days=1))),
                _issue("CIR-2", BOB, _at(date(2026, 11, 30))),
                _issue("CIR-3", None, _at(date(2026, 11, 30))),
            ],
        )

        report = await service.sync(self.session)

        self.client.list_completed.assert_called_once_with(None)
        source, weeks, rows = self.repository.replaced
        self.assertEqual(source, LINEAR_SOURCE)
        self.assertEqual(weeks, WINDOW_WEEKS | {old_week})
        self.assertEqual(
            rows,
            [
                IssueWeekCounts(ALICE, PROJECT_A, old_week, done=1),
                IssueWeekCounts(BOB, PROJECT_A, date(2026, 11, 30), done=1),
            ],
        )
        self.session.commit.assert_awaited_once()
        self.assertTrue(report["first_run"])
        self.assertEqual(report["issues_finished"], 3)
        self.assertEqual(report["unassigned"], 1)
        # Only the window's issues are kept in Redis.
        self.assertEqual(self.redis.smembers(DONE_ACCOUNTS_KEY), {BOB})
        self.assertNotIn(DONE_KEY.format(email=ALICE), self.redis.zsets)

    async def test_later_runs_read_and_overwrite_only_the_window(self):
        service = self._service(
            has_rows=True,
            finished=[_issue("CIR-9", ALICE, _at(date(2026, 10, 7)))],
        )

        await service.sync(self.session)

        self.client.list_completed.assert_called_once_with(
            datetime(2026, 9, 14, tzinfo=timezone.utc)
        )
        _, weeks, rows = self.repository.replaced
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(
            rows, [IssueWeekCounts(ALICE, PROJECT_A, date(2026, 10, 5), 1)]
        )

    async def test_window_issues_are_kept_per_assignee_with_their_details(self):
        finished_at = _at(date(2026, 11, 3), hour=9, minute=15)
        service = self._service(
            has_rows=True,
            finished=[
                _issue("CIR-7", ALICE, finished_at, project=PROJECT_B),
                _issue("CIR-8", None, finished_at),
            ],
        )

        await service.sync(self.session)

        self.assertEqual(
            self.redis.zsets[DONE_KEY.format(email=ALICE)],
            {"CIR-7": finished_at.timestamp()},
        )
        self.assertEqual(
            json.loads(self.redis.hashes[DONE_DETAILS_KEY]["CIR-7"]),
            {
                "title": "Title of CIR-7",
                "url": "https://linear.example/CIR-7",
                "project_id": PROJECT_B,
                "completed_at": "2026-11-03T09:15:00+00:00",
            },
        )
        self.assertNotIn("CIR-8", self.redis.hashes[DONE_DETAILS_KEY])
        self.assertEqual(self.redis.get(DONE_SINCE_KEY), "2026-09-14T00:00:00+00:00")

    async def test_an_issue_finished_as_the_window_opens_is_kept(self):
        window_opens = datetime(2026, 9, 14, tzinfo=timezone.utc)
        service = self._service(
            has_rows=True, finished=[_issue("CIR-4", ALICE, window_opens)]
        )

        await service.sync(self.session)

        self.assertEqual(
            self.redis.zsets[DONE_KEY.format(email=ALICE)],
            {"CIR-4": window_opens.timestamp()},
        )

    async def test_a_rebuild_overlapping_another_clears_the_others_sets(self):
        service = self._service(
            has_rows=True,
            finished=[_issue("CIR-5", ALICE, _at(date(2026, 11, 2)))],
        )

        def other_rebuild_commits():
            self.redis.zadd(DONE_KEY.format(email=BOB), {"CIR-6": 1.0})
            self.redis.sadd(DONE_ACCOUNTS_KEY, BOB)

        self.redis.before_commit = other_rebuild_commits

        await service.sync(self.session)

        self.assertEqual(self.redis.smembers(DONE_ACCOUNTS_KEY), {ALICE})
        self.assertNotIn(DONE_KEY.format(email=BOB), self.redis.zsets)

    async def test_an_issue_no_longer_finished_leaves_the_sets(self):
        service = self._service(
            has_rows=True,
            finished=[_issue("CIR-1", ALICE, _at(date(2026, 11, 2)))],
        )
        await service.sync(self.session)
        # Reopened since: Linear lists only Bob's issue now.
        self.client.list_completed.return_value = iter([
            _issue("CIR-2", BOB, _at(date(2026, 11, 3)))
        ])

        await service.sync(self.session)

        self.assertEqual(self.redis.smembers(DONE_ACCOUNTS_KEY), {BOB})
        self.assertNotIn(DONE_KEY.format(email=ALICE), self.redis.zsets)
        self.assertEqual(set(self.redis.hashes[DONE_DETAILS_KEY]), {"CIR-2"})

    async def test_open_issues_are_counted_as_in_progress_or_to_do(self):
        service = self._service(
            has_rows=True,
            finished=[],
            open_issues=[
                _issue("CIR-1", ALICE, state="started"),
                _issue("CIR-2", ALICE, state="started"),
                _issue("CIR-8", ALICE, state="started", project=NO_PROJECT),
                _issue("CIR-3", ALICE, state="backlog", project=PROJECT_B),
                _issue("CIR-4", BOB, state="unstarted"),
                _issue("CIR-5", BOB, state="backlog"),
                _issue("CIR-6", BOB, state="triage"),
                _issue("CIR-7", None, state="started"),
            ],
        )
        stale = open_field("left@example.org", PROJECT_A)
        self.redis.hset(IN_PROGRESS_KEY, mapping={stale: 3})

        await service.sync(self.session)

        self.assertEqual(
            self.redis.hashes[IN_PROGRESS_KEY],
            {open_field(ALICE, PROJECT_A): "2", open_field(ALICE, NO_PROJECT): "1"},
        )
        self.assertEqual(
            self.redis.hashes[TODO_KEY],
            {open_field(ALICE, PROJECT_B): "1", open_field(BOB, PROJECT_A): "2"},
        )

    async def test_open_issues_are_kept_with_their_details(self):
        service = self._service(
            has_rows=True,
            finished=[],
            open_issues=[
                _issue("CIR-1", ALICE, state="started"),
                _issue("CIR-3", ALICE, state="backlog", project=NO_PROJECT),
                _issue("CIR-4", BOB, state="unstarted", project=PROJECT_B),
                _issue("CIR-6", BOB, state="triage"),
                _issue("CIR-7", None, state="started"),
            ],
        )
        self.redis.hset(OPEN_KEY, mapping={"CIR-0": "{}"})

        await service.sync(self.session)

        stored = {
            identifier: json.loads(detail)
            for identifier, detail in self.redis.hashes[OPEN_KEY].items()
        }
        self.assertEqual(
            stored,
            {
                "CIR-1": {
                    "title": "Title of CIR-1",
                    "url": "https://linear.example/CIR-1",
                    "project_id": PROJECT_A,
                    "assignee_email": ALICE,
                    "state_type": "started",
                },
                "CIR-3": {
                    "title": "Title of CIR-3",
                    "url": "https://linear.example/CIR-3",
                    "project_id": NO_PROJECT,
                    "assignee_email": ALICE,
                    "state_type": "backlog",
                },
                "CIR-4": {
                    "title": "Title of CIR-4",
                    "url": "https://linear.example/CIR-4",
                    "project_id": PROJECT_B,
                    "assignee_email": BOB,
                    "state_type": "unstarted",
                },
            },
        )
        self.assertEqual(
            self.redis.smembers(OPEN_INDEX_KEY.format(email=ALICE)), {"CIR-1", "CIR-3"}
        )
        self.assertEqual(
            self.redis.smembers(OPEN_INDEX_KEY.format(email=BOB)), {"CIR-4"}
        )
        self.assertEqual(self.redis.smembers(OPEN_ACCOUNTS_KEY), {ALICE, BOB})

    async def test_no_open_issues_clears_the_old_ones(self):
        service = self._service(has_rows=True, finished=[], open_issues=[])
        self.redis.hset(OPEN_KEY, mapping={"CIR-0": "{}"})
        self.redis.sadd(OPEN_INDEX_KEY.format(email="left@example.org"), "CIR-0")
        self.redis.sadd(OPEN_ACCOUNTS_KEY, "left@example.org")

        await service.sync(self.session)

        self.assertNotIn(OPEN_KEY, self.redis.hashes)
        self.assertNotIn(
            OPEN_INDEX_KEY.format(email="left@example.org"), self.redis.sets
        )
        self.assertNotIn(OPEN_ACCOUNTS_KEY, self.redis.sets)

    async def test_an_open_rebuild_overlapping_another_clears_the_others_index(self):
        redis = FakeRedis()

        def other_rebuild_commits():
            redis.sadd(OPEN_INDEX_KEY.format(email=BOB), "CIR-6")
            redis.sadd(OPEN_ACCOUNTS_KEY, BOB)

        redis.before_commit = other_rebuild_commits

        LinearIssues(redis).replace_open_counts([
            _issue("CIR-1", ALICE, state="started")
        ])

        self.assertEqual(redis.smembers(OPEN_ACCOUNTS_KEY), {ALICE})
        self.assertNotIn(OPEN_INDEX_KEY.format(email=BOB), redis.sets)

    async def test_project_names_are_updated_and_purged_ones_kept(self):
        service = self._service(has_rows=True, finished=[])
        self.redis.hset(
            PROJECTS_KEY, mapping={"purged-id": "Purged", PROJECT_A: "Old name"}
        )

        await service.sync(self.session)

        self.assertEqual(
            self.redis.hashes[PROJECTS_KEY],
            {
                "purged-id": "Purged",
                PROJECT_A: "Chat Service",
                PROJECT_B: "Feed Service",
            },
        )

    def test_open_field_is_the_address_then_the_project(self):
        self.assertEqual(open_field(ALICE, PROJECT_A), "alice@example.org project-a-id")

    async def test_a_failed_read_of_projects_writes_nothing(self):
        service = self._service(
            has_rows=True,
            finished=[_issue("CIR-1", ALICE, _at(date(2026, 11, 2)))],
        )
        self.client.list_projects.side_effect = RuntimeError("Linear down")

        with self.assertRaises(RuntimeError):
            await service.sync(self.session)

        self.assertIsNone(self.repository.replaced)
        self.session.commit.assert_not_awaited()
        self.assertEqual(self.redis.zsets, {})

    async def test_a_failed_write_leaves_redis_untouched(self):
        service = self._service(
            has_rows=True,
            finished=[_issue("CIR-1", ALICE, _at(date(2026, 11, 2)))],
        )
        self.redis.set(DONE_SINCE_KEY, "2026-09-07T00:00:00+00:00")
        self.redis.zadd(DONE_KEY.format(email=BOB), {"CIR-0": 1.0})
        self.session.commit.side_effect = RuntimeError("database down")

        with self.assertRaises(RuntimeError):
            await service.sync(self.session)

        self.assertEqual(self.redis.get(DONE_SINCE_KEY), "2026-09-07T00:00:00+00:00")
        self.assertEqual(self.redis.zsets, {DONE_KEY.format(email=BOB): {"CIR-0": 1.0}})
        self.assertNotIn(IN_PROGRESS_KEY, self.redis.hashes)
        self.assertNotIn(OPEN_KEY, self.redis.hashes)
        self.assertNotIn(OPEN_ACCOUNTS_KEY, self.redis.sets)
        self.assertNotIn(PROJECTS_KEY, self.redis.hashes)

    async def test_a_failed_read_of_open_issues_writes_nothing(self):
        service = self._service(
            has_rows=True,
            finished=[_issue("CIR-1", ALICE, _at(date(2026, 11, 2)))],
        )
        self.client.list_open.side_effect = RuntimeError("Linear down")

        with self.assertRaises(RuntimeError):
            await service.sync(self.session)

        self.assertIsNone(self.repository.replaced)
        self.session.commit.assert_not_awaited()
        self.assertEqual(self.redis.zsets, {})

    async def test_refuses_to_run_without_a_linear_app(self):
        service = LinearSyncService(
            logger=MagicMock(),
            linear_client=None,
            redis_client=FakeRedis(),
            issue_weekly_stats_repository=FakeRepository(has_rows=True),
        )

        self.assertFalse(service.is_configured)
        with self.assertRaises(RuntimeError):
            await service.sync(AsyncMock())


if __name__ == "__main__":
    unittest.main()
