"""Reading the Linear sets and counts the sync keeps in Redis."""

import unittest
from datetime import datetime, timezone

from backend.historical_data.linear_issues import (
    DONE_KEY,
    IN_PROGRESS_KEY,
    TODO_KEY,
    LinearIssues,
)
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

ALICE = "alice@example.org"
BOB = "bob@example.org"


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

    def test_current_open_counts_per_address(self):
        self.redis.hset(IN_PROGRESS_KEY, mapping={ALICE: 2})
        self.redis.hset(TODO_KEY, mapping={ALICE: 1, BOB: 4})

        in_progress, todo = self.issues.current_open_counts([ALICE, BOB])

        self.assertEqual(in_progress, {ALICE: 2, BOB: 0})
        self.assertEqual(todo, {ALICE: 1, BOB: 4})
        self.assertEqual(self.issues.current_open_counts([]), ({}, {}))

    def test_reads_go_through_the_retry(self):
        retry = RecordingRetry()
        issues = LinearIssues(self.redis, retry_utils=retry)
        self.redis.zadd(DONE_KEY.format(email=ALICE), {"CIR-1": _ts(3).timestamp()})
        self.redis.hset(TODO_KEY, mapping={ALICE: 2})

        self.assertEqual(issues.done_counts([ALICE], _ts(1), _ts(30)), {ALICE: 1})
        self.assertEqual(issues.current_open_counts([ALICE]), ({ALICE: 0}, {ALICE: 2}))
        self.assertEqual(retry.pipelines, 2)


if __name__ == "__main__":
    unittest.main()
