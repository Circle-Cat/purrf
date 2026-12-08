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
    OPEN_KEY,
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

    def test_done_issues_are_listed_earliest_first_with_both_ends(self):
        self.redis.zadd(
            DONE_KEY.format(email=ALICE),
            {
                "CIR-3": _ts(10).timestamp(),
                "CIR-1": _ts(1).timestamp(),
                "CIR-2": _ts(5, 23, 59, 59).timestamp(),
                "CIR-4": _ts(11).timestamp(),
            },
        )

        self.assertEqual(
            self.issues.done_issues([ALICE, BOB], _ts(1), _ts(10)),
            {ALICE: ["CIR-1", "CIR-2", "CIR-3"], BOB: []},
        )
        self.assertEqual(self.issues.done_issues([], _ts(1), _ts(10)), {})

    def test_done_issues_of_some_projects(self):
        self.redis.zadd(
            DONE_KEY.format(email=ALICE),
            {
                "CIR-1": _ts(2).timestamp(),
                "CIR-2": _ts(3).timestamp(),
                "CIR-3": _ts(4).timestamp(),
                "CIR-4": _ts(5).timestamp(),
            },
        )
        self.redis.hset(
            DONE_DETAILS_KEY,
            mapping={
                "CIR-1": json.dumps({"project_id": PROJECT_A}),
                "CIR-2": json.dumps({"project_id": PROJECT_B}),
                "CIR-3": json.dumps({"project_id": NO_PROJECT}),
            },
        )

        self.assertEqual(
            self.issues.done_issues(
                [ALICE], _ts(1), _ts(30), projects=[PROJECT_A, NO_PROJECT]
            ),
            {ALICE: ["CIR-1", "CIR-3"]},
        )

    def _open(self, identifier, email, state_type, project=PROJECT_A):
        self.redis.hset(
            OPEN_KEY,
            mapping={
                identifier: json.dumps({
                    "title": f"Title of {identifier}",
                    "url": f"https://linear.example/{identifier}",
                    "project_id": project,
                    "assignee_email": email,
                    "state_type": state_type,
                })
            },
        )

    def test_open_issues_per_address_and_status(self):
        self._open("CIR-2", ALICE, "started")
        self._open("CIR-1", ALICE, "started", project=PROJECT_B)
        self._open("CIR-3", ALICE, "backlog")
        self._open("CIR-4", BOB, "unstarted")
        self._open("CIR-5", "left@example.org", "started")
        # Not a state the sync keeps; read past, never listed.
        self._open("CIR-6", ALICE, "triage")

        self.assertEqual(
            self.issues.open_issues([ALICE, BOB]),
            ({ALICE: ["CIR-1", "CIR-2"], BOB: []}, {ALICE: ["CIR-3"], BOB: ["CIR-4"]}),
        )
        self.assertEqual(
            self.issues.open_issues([ALICE], projects=[PROJECT_B]),
            ({ALICE: ["CIR-1"]}, {ALICE: []}),
        )
        self.assertEqual(self.issues.open_issues([]), ({}, {}))

    def test_open_issues_are_in_number_order(self):
        for identifier in ("CIR-10", "CIR-9", "CIR-100"):
            self._open(identifier, ALICE, "unstarted")

        _, todo = self.issues.open_issues([ALICE])

        self.assertEqual(todo, {ALICE: ["CIR-9", "CIR-10", "CIR-100"]})

    def test_open_issues_before_any_sync_are_none(self):
        self.assertEqual(self.issues.open_issues([ALICE]), ({ALICE: []}, {ALICE: []}))

    def test_issue_details_of_finished_and_open_issues(self):
        self.redis.hset(
            DONE_DETAILS_KEY,
            mapping={"CIR-1": json.dumps({"title": "Done one"})},
        )
        self._open("CIR-2", ALICE, "unstarted")
        # Reopened since it was listed finished: the finished entry wins.
        self._open("CIR-1", ALICE, "started")

        finished, still_open = self.issues.issue_details([
            "CIR-1",
            "10001",
            "CIR-2",
            "CIR-1",
        ])

        self.assertEqual(finished, {"CIR-1": {"title": "Done one"}})
        self.assertEqual(set(still_open), {"CIR-2"})
        self.assertEqual(still_open["CIR-2"]["state_type"], "unstarted")
        self.assertEqual(self.issues.issue_details([]), ({}, {}))

    def test_list_reads_fail_as_unavailable_on_a_short_reply(self):
        retry = MagicMock()
        retry.execute_pipeline.return_value = []
        issues = LinearIssues(self.redis, retry_utils=retry)

        for read in (
            lambda: issues.done_issues([ALICE], _ts(1), _ts(30)),
            lambda: issues.open_issues([ALICE]),
            lambda: issues.issue_details(["CIR-1"]),
        ):
            with (
                self.subTest(read=read),
                self.assertRaises(ActivityDataUnavailableError),
            ):
                read()


if __name__ == "__main__":
    unittest.main()
