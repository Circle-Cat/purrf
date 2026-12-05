import os
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import requests

from backend.common.linear_client import (
    LINEAR_GRAPHQL_URL,
    LINEAR_TOKEN_URL,
    NO_PROJECT,
    LinearClient,
    is_linear_project,
    LinearIssue,
)

_ENV = {"LINEAR_CLIENT_ID": "client-7", "LINEAR_CLIENT_SECRET": "secret-9"}
_THIRTY_DAYS = 30 * 24 * 3600


def _response(body, status=200):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = body
    response.text = str(body)
    if status >= 400:
        error = requests.HTTPError(f"{status}")
        error.response = response
        response.raise_for_status.side_effect = error
    return response


def _token(token="tok-1", expires_in=_THIRTY_DAYS):
    return _response({
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "scope": "read",
    })


def _node(
    identifier,
    email="Someone@Example.org",
    completed_at=None,
    state="started",
    trashed=None,
    project="proj-3",
):
    return {
        "trashed": trashed,
        "identifier": identifier,
        "title": f"Title {identifier}",
        "url": f"https://linear.example/{identifier}",
        "project": {"id": project} if project else None,
        "assignee": {"email": email} if email else None,
        "state": {"type": state},
        "completedAt": completed_at,
    }


def _page(nodes, cursor=None):
    return _response({
        "data": {
            "issues": {
                "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
                "nodes": nodes,
            }
        }
    })


class TestLinearClient(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, _ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.http = MagicMock()
        self.client = LinearClient(logger=MagicMock(), session=self.http)

    def _calls(self, url):
        return [c for c in self.http.post.call_args_list if c.args[0] == url]

    def test_missing_credentials_are_refused_without_contacting_linear(self):
        with patch.dict(os.environ, {"LINEAR_CLIENT_ID": ""}):
            with self.assertRaises(ValueError) as raised:
                LinearClient(logger=MagicMock(), session=self.http)

        self.assertIn("LINEAR_CLIENT_ID", str(raised.exception))
        self.http.post.assert_not_called()

    def test_mints_a_read_token_with_client_credentials_and_reuses_it(self):
        self.http.post.side_effect = [
            _token("tok-1"),
            _page([_node("CIR-1")]),
            _page([_node("CIR-2")]),
        ]

        list(self.client.list_open())
        list(self.client.list_open())

        [mint] = self._calls(LINEAR_TOKEN_URL)
        self.assertEqual(
            mint.kwargs["data"],
            {
                "grant_type": "client_credentials",
                "client_id": "client-7",
                "client_secret": "secret-9",
                "scope": "read",
            },
        )
        for call in self._calls(LINEAR_GRAPHQL_URL):
            self.assertEqual(call.kwargs["headers"], {"Authorization": "Bearer tok-1"})

    @patch("backend.common.linear_client.time.time")
    def test_keeps_a_token_until_a_day_before_it_expires(self, clock):
        day = 24 * 3600
        self.http.post.side_effect = [
            _token("tok-1"),
            _page([]),
            _page([]),
            _token("tok-2"),
            _page([]),
        ]

        clock.return_value = 1_000_000.0
        list(self.client.list_open())
        clock.return_value = 1_000_000.0 + 28 * day
        list(self.client.list_open())
        clock.return_value = 1_000_000.0 + 29 * day + 1
        list(self.client.list_open())

        headers = [
            c.kwargs["headers"]["Authorization"]
            for c in self._calls(LINEAR_GRAPHQL_URL)
        ]
        self.assertEqual(headers, ["Bearer tok-1", "Bearer tok-1", "Bearer tok-2"])

    def test_a_rejected_token_is_replaced_and_the_query_tried_again(self):
        self.http.post.side_effect = [
            _token("tok-1"),
            _response({}, status=401),
            _token("tok-2"),
            _page([_node("CIR-1")]),
        ]

        issues = list(self.client.list_open())

        self.assertEqual([issue.identifier for issue in issues], ["CIR-1"])
        headers = [
            c.kwargs["headers"]["Authorization"]
            for c in self._calls(LINEAR_GRAPHQL_URL)
        ]
        self.assertEqual(headers, ["Bearer tok-1", "Bearer tok-2"])

    def test_a_token_rejected_twice_raises(self):
        self.http.post.side_effect = [
            _token("tok-1"),
            _response({}, status=401),
            _token("tok-2"),
            _response({}, status=401),
        ]

        with self.assertRaises(requests.HTTPError):
            list(self.client.list_open())

    def test_an_error_status_carries_linear_explanation(self):
        self.http.post.side_effect = [
            _token(),
            _response({"errors": [{"extensions": {"code": "RATELIMITED"}}]}, 400),
        ]

        with self.assertRaises(requests.HTTPError) as raised:
            list(self.client.list_open())

        self.assertIn("RATELIMITED", str(raised.exception))

    def test_list_completed_pages_through_archived_issues_finished_since(self):
        self.http.post.side_effect = [
            _token(),
            _page(
                [
                    _node(
                        "CIR-1",
                        completed_at="2026-11-30T08:15:00.000Z",
                        state="completed",
                    )
                ],
                cursor="c1",
            ),
            _page([
                _node(
                    "CIR-2",
                    email=None,
                    completed_at="2026-12-01T00:00:00.000Z",
                    state="completed",
                    project=None,
                )
            ]),
        ]
        since = datetime(2026, 9, 14, tzinfo=timezone.utc)

        issues = list(self.client.list_completed(since))

        self.assertEqual(
            issues,
            [
                LinearIssue(
                    identifier="CIR-1",
                    title="Title CIR-1",
                    url="https://linear.example/CIR-1",
                    project_id="proj-3",
                    assignee_email="someone@example.org",
                    state_type="completed",
                    completed_at=datetime(2026, 11, 30, 8, 15, tzinfo=timezone.utc),
                ),
                LinearIssue(
                    identifier="CIR-2",
                    title="Title CIR-2",
                    url="https://linear.example/CIR-2",
                    project_id=NO_PROJECT,
                    assignee_email=None,
                    state_type="completed",
                    completed_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                ),
            ],
        )
        first, second = self._calls(LINEAR_GRAPHQL_URL)
        self.assertIn("includeArchived: true", first.kwargs["json"]["query"])
        self.assertEqual(
            first.kwargs["json"]["variables"],
            {
                "filter": {
                    "completedAt": {"null": False, "gte": "2026-09-14T00:00:00+00:00"}
                },
                "after": None,
            },
        )
        self.assertEqual(second.kwargs["json"]["variables"]["after"], "c1")

    def test_deleted_issues_are_skipped(self):
        self.http.post.side_effect = [
            _token(),
            _page([
                _node("CIR-1", completed_at="2026-11-30T08:15:00.000Z", trashed=True),
                _node("CIR-2", completed_at="2026-11-30T09:00:00.000Z", trashed=False),
            ]),
        ]

        issues = list(self.client.list_completed(None))

        self.assertEqual([issue.identifier for issue in issues], ["CIR-2"])

    def test_list_completed_without_a_start_reads_all_history(self):
        self.http.post.side_effect = [_token(), _page([])]

        list(self.client.list_completed(None))

        [query] = self._calls(LINEAR_GRAPHQL_URL)
        self.assertEqual(
            query.kwargs["json"]["variables"]["filter"],
            {"completedAt": {"null": False}},
        )

    def test_list_projects_pages_through_archived_projects_too(self):
        self.http.post.side_effect = [
            _token(),
            _response({
                "data": {
                    "projects": {
                        "pageInfo": {"hasNextPage": True, "endCursor": "p1"},
                        "nodes": [{"id": "proj-3", "name": "Chat Service"}],
                    }
                }
            }),
            _response({
                "data": {
                    "projects": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "nodes": [{"id": "proj-4", "name": "Feed Service"}],
                    }
                }
            }),
        ]

        projects = self.client.list_projects()

        self.assertEqual(projects, {"proj-3": "Chat Service", "proj-4": "Feed Service"})
        first, second = self._calls(LINEAR_GRAPHQL_URL)
        self.assertIn("includeArchived: true", first.kwargs["json"]["query"])
        self.assertEqual(second.kwargs["json"]["variables"]["after"], "p1")

    def test_list_open_asks_for_started_and_to_do_states(self):
        self.http.post.side_effect = [_token(), _page([])]

        list(self.client.list_open())

        [query] = self._calls(LINEAR_GRAPHQL_URL)
        self.assertEqual(
            query.kwargs["json"]["variables"]["types"],
            ["started", "unstarted", "backlog"],
        )
        self.assertNotIn("includeArchived", query.kwargs["json"]["query"])

    def test_a_failed_query_raises(self):
        self.http.post.side_effect = [
            _token(),
            _response({"errors": [{"message": "bad filter"}], "data": None}),
        ]

        with self.assertRaises(RuntimeError) as raised:
            list(self.client.list_open())

        self.assertIn("bad filter", str(raised.exception))

    def test_an_error_status_raises(self):
        self.http.post.side_effect = [_token(), _response({}, status=429)]

        with self.assertRaises(requests.HTTPError):
            list(self.client.list_open())


class TestIsLinearProject(unittest.TestCase):
    def test_linear_projects_are_uuids_or_no_project(self):
        for project_id, expected in (
            ("4f2c9a1e-7b3d-4c8e-9a21-5d6f0b8c3e17", True),
            (NO_PROJECT, True),
            ("10100", False),
            ("", False),
        ):
            with self.subTest(project_id=project_id):
                self.assertEqual(is_linear_project(project_id), expected)


if __name__ == "__main__":
    unittest.main()
