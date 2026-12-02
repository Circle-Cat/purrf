import os
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.common.github_client import (
    GITHUB_API_URL,
    GITHUB_GRAPHQL_URL,
    Activity,
    Actor,
    GitHubClient,
)

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE_PEM = _KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
_ENV = {
    "GITHUB_APP_ID": "12345",
    "GITHUB_APP_INSTALLATION_ID": "678",
    "GITHUB_APP_PRIVATE_KEY": _PRIVATE_PEM,
}


def _response(body, status=200, next_url=None):
    """A stand-in for requests.Response."""
    response = MagicMock()
    response.status_code = status
    response.json.return_value = body
    response.links = {"next": {"url": next_url}} if next_url else {}
    if status >= 400:
        error = requests.HTTPError(f"{status}")
        error.response = response
        response.raise_for_status.side_effect = error
    return response


def _token_response(token="tok-1", expires_in=3600):
    expires_at = datetime.fromtimestamp(time.time() + expires_in, tz=timezone.utc)
    return _response(
        {"token": token, "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M:%SZ")},
        status=201,
    )


def _author(login, database_id, typename="User"):
    return {"__typename": typename, "login": login, "databaseId": database_id}


def _node(
    number,
    updated_at,
    merged_at=None,
    closed_at=None,
    additions=0,
    author=None,
    reviews=(),
    comments=(),
    reviews_more=False,
    comments_more=False,
):
    """One pull request as the GraphQL query returns it."""
    return {
        "number": number,
        "state": "MERGED" if merged_at else "OPEN",
        "isDraft": False,
        "additions": additions,
        "mergedAt": merged_at,
        "closedAt": closed_at or merged_at,
        "updatedAt": updated_at,
        "author": author or _author("someone", 1),
        "reviews": {"pageInfo": {"hasNextPage": reviews_more}, "nodes": list(reviews)},
        "comments": {
            "pageInfo": {"hasNextPage": comments_more},
            "nodes": list(comments),
        },
    }


def _page(nodes, next_cursor=None):
    return {
        "pageInfo": {"hasNextPage": next_cursor is not None, "endCursor": next_cursor},
        "nodes": nodes,
    }


class TestGitHubClientConfig(unittest.TestCase):
    def test_missing_configuration_names_every_missing_variable(self):
        with patch.dict(os.environ, {"GITHUB_APP_ID": "1"}, clear=True):
            with self.assertRaises(ValueError) as raised:
                GitHubClient(logger=MagicMock())
        self.assertIn("GITHUB_APP_INSTALLATION_ID", str(raised.exception))
        self.assertIn("GITHUB_APP_PRIVATE_KEY", str(raised.exception))
        self.assertNotIn("GITHUB_APP_ID,", str(raised.exception))

    def test_constructor_does_not_contact_github(self):
        session = MagicMock()
        with patch.dict(os.environ, _ENV, clear=True):
            GitHubClient(logger=MagicMock(), session=session)
        session.post.assert_not_called()
        session.get.assert_not_called()


class TestGitHubClient(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.post.return_value = _token_response()
        with patch.dict(os.environ, _ENV, clear=True):
            self.client = GitHubClient(logger=MagicMock(), session=self.session)

    def test_token_is_minted_with_an_app_jwt_signed_by_the_private_key(self):
        self.session.get.return_value = _response({"repositories": []})

        self.client.list_repositories()

        url = self.session.post.call_args.args[0]
        self.assertEqual(url, f"{GITHUB_API_URL}/app/installations/678/access_tokens")
        app_jwt = self.session.post.call_args.kwargs["headers"][
            "Authorization"
        ].removeprefix("Bearer ")
        claims = jwt.decode(app_jwt, _KEY.public_key(), algorithms=["RS256"])
        self.assertEqual(claims["iss"], "12345")
        self.assertLessEqual(claims["exp"] - claims["iat"], 600)
        self.assertEqual(
            self.session.get.call_args.kwargs["headers"]["Authorization"],
            "Bearer tok-1",
        )

    def test_token_is_reused_until_close_to_expiry(self):
        self.session.get.return_value = _response({"repositories": []})

        self.client.list_repositories()
        self.client.list_repositories()

        self.assertEqual(self.session.post.call_count, 1)

    def test_token_is_renewed_when_close_to_expiry(self):
        self.session.post.side_effect = [
            _token_response("tok-1", expires_in=60),
            _token_response("tok-2"),
        ]
        self.session.get.return_value = _response({"repositories": []})

        self.client.list_repositories()
        self.client.list_repositories()

        self.assertEqual(self.session.post.call_count, 2)
        self.assertEqual(
            self.session.get.call_args.kwargs["headers"]["Authorization"],
            "Bearer tok-2",
        )

    def test_list_repositories_follows_pages_and_sorts(self):
        next_url = f"{GITHUB_API_URL}/installation/repositories?page=2"
        self.session.get.side_effect = [
            _response({"repositories": [{"name": "purrf"}]}, next_url=next_url),
            _response({"repositories": [{"name": "admin"}]}),
        ]

        self.assertEqual(self.client.list_repositories(), ["admin", "purrf"])

        first, second = self.session.get.call_args_list
        self.assertEqual(first.kwargs["params"], {"per_page": 100})
        self.assertEqual(second.args[0], next_url)
        self.assertIsNone(second.kwargs["params"])

    def _graphql_pages(self, *pages):
        """Queue an installation token and then the given GraphQL pages."""
        self.session.post.side_effect = [_token_response()] + [
            _response({"data": {"repository": {"pullRequests": page}}})
            for page in pages
        ]

    def test_list_pulls_reads_pages_and_stops_at_the_first_pull_older_than_since(self):
        self._graphql_pages(
            _page([_node(3, "2026-11-20T00:00:00Z")], next_cursor="c1"),
            _page(
                [_node(2, "2026-11-10T00:00:00Z"), _node(1, "2026-11-01T00:00:00Z")],
                next_cursor="c2",
            ),
        )
        since = datetime(2026, 11, 5, tzinfo=timezone.utc)

        result = list(self.client.list_pulls("Circle-Cat", "purrf", since))

        self.assertEqual([p.number for p in result], [3, 2])
        graphql_calls = self.session.post.call_args_list[1:]
        self.assertEqual(len(graphql_calls), 2)
        self.assertEqual(graphql_calls[0].args[0], GITHUB_GRAPHQL_URL)
        self.assertIsNone(graphql_calls[0].kwargs["json"]["variables"]["cursor"])
        self.assertEqual(graphql_calls[1].kwargs["json"]["variables"]["cursor"], "c1")
        self.assertIsNone(graphql_calls[0].kwargs["json"]["variables"]["states"])

    def test_list_pulls_open_only_asks_for_open_states(self):
        self._graphql_pages(_page([]))

        list(self.client.list_pulls("Circle-Cat", "purrf", None, open_only=True))

        variables = self.session.post.call_args.kwargs["json"]["variables"]
        self.assertEqual(variables["states"], ["OPEN"])

    def test_list_pulls_turns_a_node_into_pull_activity(self):
        node = _node(
            7,
            "2026-11-20T00:00:00Z",
            merged_at="2026-11-19T00:00:00Z",
            additions=42,
            author=_author("Yanpei-Wang", 146617342),
            reviews=[
                {
                    "submittedAt": "2026-11-18T00:00:00Z",
                    "author": _author("wy0464", 189329286),
                },
                # A pending review has no submission time and is left out.
                {"submittedAt": None, "author": _author("jxie", 5)},
            ],
            comments=[
                {
                    "createdAt": "2026-11-17T00:00:00Z",
                    "author": _author("purrf-bot", 9, "Bot"),
                },
                {"createdAt": "2026-11-16T00:00:00Z", "author": None},
            ],
        )
        self._graphql_pages(_page([node]))

        [pull] = list(self.client.list_pulls("Circle-Cat", "purrf", None))

        self.assertEqual(pull.number, 7)
        self.assertEqual(pull.additions, 42)
        self.assertEqual(pull.merged_at, datetime(2026, 11, 19, tzinfo=timezone.utc))
        # GitHub also closes a pull request when it merges it.
        self.assertEqual(pull.closed_at, pull.merged_at)
        self.assertEqual(pull.author, Actor(146617342, "Yanpei-Wang", False))
        self.assertEqual(
            pull.reviews,
            [
                Activity(
                    datetime(2026, 11, 18, tzinfo=timezone.utc),
                    Actor(189329286, "wy0464", False),
                )
            ],
        )
        self.assertEqual(
            pull.comments,
            [
                Activity(
                    datetime(2026, 11, 17, tzinfo=timezone.utc),
                    Actor(9, "purrf-bot", True),
                ),
                Activity(datetime(2026, 11, 16, tzinfo=timezone.utc), None),
            ],
        )

    def test_list_pulls_reads_long_review_and_comment_lists_over_rest(self):
        node = _node(7, "2026-11-20T00:00:00Z", reviews_more=True, comments_more=True)
        self._graphql_pages(_page([node]))
        self.session.get.side_effect = [
            _response([
                {
                    "submitted_at": "2026-11-18T00:00:00Z",
                    "user": {"id": 1, "login": "a", "type": "User"},
                },
                {"submitted_at": None, "user": {"id": 2, "login": "b", "type": "User"}},
            ]),
            _response([
                {
                    "created_at": "2026-11-17T00:00:00Z",
                    "user": {"id": 3, "login": "x[bot]", "type": "Bot"},
                }
            ]),
        ]

        [pull] = list(self.client.list_pulls("Circle-Cat", "purrf", None))

        self.assertEqual([r.actor.id for r in pull.reviews], [1])
        self.assertEqual(pull.comments[0].actor, Actor(3, "x[bot]", True))
        urls = [c.args[0] for c in self.session.get.call_args_list]
        self.assertEqual(
            urls,
            [
                f"{GITHUB_API_URL}/repos/Circle-Cat/purrf/pulls/7/reviews",
                f"{GITHUB_API_URL}/repos/Circle-Cat/purrf/issues/7/comments",
            ],
        )

    def test_graphql_errors_raise(self):
        self.session.post.side_effect = [
            _token_response(),
            _response({"errors": [{"message": "Bad credentials"}]}),
        ]

        with self.assertRaises(RuntimeError):
            list(self.client.list_pulls("Circle-Cat", "purrf", None))

    def test_pull_detail_endpoints(self):
        self.session.get.return_value = _response([])
        cases = [
            (
                lambda: self.client.list_reviews("Circle-Cat", "purrf", 7),
                "/pulls/7/reviews",
            ),
            (
                lambda: self.client.list_issue_comments("Circle-Cat", "purrf", 7),
                "/issues/7/comments",
            ),
            (
                lambda: self.client.list_pull_commits("Circle-Cat", "purrf", 7),
                "/pulls/7/commits",
            ),
        ]
        for call, suffix in cases:
            with self.subTest(suffix=suffix):
                call()
                self.assertEqual(
                    self.session.get.call_args.args[0],
                    f"{GITHUB_API_URL}/repos/Circle-Cat/purrf{suffix}",
                )

    def test_user_lookups_both_ways(self):
        self.session.get.side_effect = [
            _response({"login": "iqna126", "id": 103280095}),
            _response({"login": "iqna126", "id": 103280095}),
        ]

        self.assertEqual(self.client.get_user_id("iqna126"), 103280095)
        self.assertEqual(
            self.session.get.call_args.args[0], f"{GITHUB_API_URL}/users/iqna126"
        )
        self.assertEqual(self.client.get_user_login(103280095), "iqna126")
        self.assertEqual(
            self.session.get.call_args.args[0], f"{GITHUB_API_URL}/user/103280095"
        )

    def test_user_lookup_returns_none_for_an_unknown_user(self):
        self.session.get.return_value = _response({"message": "Not Found"}, status=404)

        self.assertIsNone(self.client.get_user_login(1))
        self.assertIsNone(self.client.get_user_id("nobody-at-all"))

    def test_user_lookup_raises_on_other_errors(self):
        self.session.get.return_value = _response({}, status=500)

        with self.assertRaises(requests.HTTPError):
            self.client.get_user_login(1)


if __name__ == "__main__":
    unittest.main()
