"""Reading the Linear sets and counts the sync keeps in Redis."""

import json
import unittest
from unittest.mock import MagicMock
from datetime import datetime, timezone

from backend.common.exceptions import ActivityDataUnavailableError
from backend.common.linear_client import NO_PROJECT
from backend.historical_data.linear_issues import (
    DONE_DETAILS_KEY,
    DONE_KEY,
    IN_PROGRESS_KEY,
    PROJECTS_KEY,
    TODO_KEY,
    open_field,
    LinearIssues,
)
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

ALICE = "alice@example.org"
BOB = "bob@example.org"
PROJECT_A = "project-a-id"
PROJECT_B = "project-b-id"


class RecordingRetry:
    """Stands in for RetryUtils: runs each pipeline once and notes it."""

    def __init__(self):
        self.pipelines = 0

    def execute_pipeline(self, pipeline):
        self.pipelines += 1
        return pipeline.execute()


def _ts(day, hour=0, minute=0, second=0):
    return datetime(2026, 11, day, hour, minute, second, tzinfo=timezone.utc)


class TestLinearIssuesReads(unittest.TestCase):
    def setUp(self):
        self.redis = FakeRedis()
        self.issues = LinearIssues(self.redis)

    def test_done_counts_include_both_ends_of_the_range(self):
        self.redis.zadd(
            DONE_KEY.format(email=ALICE),
            {
                "CIR-1": _ts(2, 0, 0, 0).timestamp(),
                "CIR-2": _ts(4, 13).timestamp(),
                "CIR-3": _ts(8, 23, 59, 59).timestamp(),
                "CIR-4": _ts(9).timestamp(),
            },
        )
        self.redis.zadd(DONE_KEY.format(email=BOB), {"CIR-5": _ts(1).timestamp()})

        counts = self.issues.done_counts(
            [ALICE, BOB, ALICE], _ts(2), _ts(8, 23, 59, 59)
        )

        self.assertEqual(counts, {ALICE: 3, BOB: 0})

    def test_an_address_without_a_set_counts_nothing(self):
        self.assertEqual(
            self.issues.done_counts(["nobody@example.org"], _ts(1), _ts(30)),
            {"nobody@example.org": 0},
        )
        self.assertEqual(self.issues.done_counts([], _ts(1), _ts(30)), {})

    def test_done_counts_of_some_projects(self):
        self.redis.zadd(
            DONE_KEY.format(email=ALICE),
            {
                "CIR-1": _ts(3).timestamp(),
                "CIR-2": _ts(4).timestamp(),
                "CIR-3": _ts(5).timestamp(),
                "CIR-4": _ts(20).timestamp(),
            },
        )
        self.redis.zadd(DONE_KEY.format(email=BOB), {"CIR-5": _ts(6).timestamp()})
        self.redis.hset(
            DONE_DETAILS_KEY,
            mapping={
                identifier: json.dumps({"project_id": project})
                for identifier, project in (
                    ("CIR-1", PROJECT_A),
                    ("CIR-2", PROJECT_B),
                    ("CIR-3", NO_PROJECT),
                    ("CIR-4", PROJECT_A),
                    ("CIR-5", PROJECT_B),
                )
            },
        )

        counts = self.issues.done_counts(
            [ALICE, BOB], _ts(1), _ts(10), projects=[PROJECT_A, NO_PROJECT]
        )

        self.assertEqual(counts, {ALICE: 2, BOB: 0})

    def test_current_open_counts_per_address(self):
        self.redis.hset(
            IN_PROGRESS_KEY,
            mapping={
                open_field(ALICE, PROJECT_A): 2,
                open_field(ALICE, NO_PROJECT): 3,
                open_field("other@example.org", PROJECT_A): 9,
            },
        )
        self.redis.hset(
            TODO_KEY,
            mapping={open_field(ALICE, PROJECT_B): 1, open_field(BOB, PROJECT_A): 4},
        )

        in_progress, todo = self.issues.current_open_counts([ALICE, BOB])

        self.assertEqual(in_progress, {ALICE: 5, BOB: 0})
        self.assertEqual(todo, {ALICE: 1, BOB: 4})
        self.assertEqual(self.issues.current_open_counts([]), ({}, {}))

    def test_current_open_counts_of_some_projects(self):
        self.redis.hset(
            IN_PROGRESS_KEY,
            mapping={open_field(ALICE, PROJECT_A): 2, open_field(ALICE, PROJECT_B): 3},
        )
        self.redis.hset(TODO_KEY, mapping={open_field(BOB, PROJECT_A): 4})

        in_progress, todo = self.issues.current_open_counts(
            [ALICE, BOB], projects=[PROJECT_B]
        )

        self.assertEqual(in_progress, {ALICE: 3, BOB: 0})
        self.assertEqual(todo, {ALICE: 0, BOB: 0})

    def test_project_names(self):
        self.assertEqual(self.issues.project_names(), {})
        self.redis.hset(PROJECTS_KEY, mapping={PROJECT_A: "Chat Service"})

        self.assertEqual(self.issues.project_names(), {PROJECT_A: "Chat Service"})

    def test_reads_go_through_the_retry(self):
        retry = RecordingRetry()
        issues = LinearIssues(self.redis, retry_utils=retry)
        self.redis.zadd(DONE_KEY.format(email=ALICE), {"CIR-1": _ts(3).timestamp()})
        self.redis.hset(TODO_KEY, mapping={open_field(ALICE, PROJECT_A): 2})

        self.redis.hset(DONE_DETAILS_KEY, mapping={"CIR-1": '{"project_id": "p"}'})

        self.assertEqual(issues.done_counts([ALICE], _ts(1), _ts(30)), {ALICE: 1})
        self.assertEqual(
            issues.done_counts([ALICE], _ts(1), _ts(30), projects=["p"]), {ALICE: 1}
        )
        self.assertEqual(issues.current_open_counts([ALICE]), ({ALICE: 0}, {ALICE: 2}))
        issues.project_names()
        # One read unfiltered, two filtered, one for open counts, one for names.
        self.assertEqual(retry.pipelines, 5)

    def test_a_short_reply_is_unavailable_data_not_zero(self):
        retry = MagicMock()
        retry.execute_pipeline.return_value = []
        issues = LinearIssues(self.redis, retry_utils=retry)

        for read in (
            lambda: issues.done_counts([ALICE], _ts(1), _ts(30)),
            lambda: issues.current_open_counts([ALICE]),
            lambda: issues.project_names(),
        ):
            with (
                self.subTest(read=read),
                self.assertRaises(ActivityDataUnavailableError),
            ):
                read()

    def test_an_issue_without_details_is_in_no_project_asked_for(self):
        self.redis.zadd(
            DONE_KEY.format(email=ALICE),
            {"CIR-1": _ts(3).timestamp(), "CIR-2": _ts(4).timestamp()},
        )
        self.redis.hset(
            DONE_DETAILS_KEY,
            mapping={"CIR-1": json.dumps({"project_id": PROJECT_A})},
        )

        self.assertEqual(
            self.issues.done_counts([ALICE], _ts(1), _ts(30), projects=[PROJECT_A]),
            {ALICE: 1},
        )


if __name__ == "__main__":
    unittest.main()
