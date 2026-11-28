import os
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.common.github_client import GITHUB_API_URL, GitHubClient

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

    def test_list_pulls_stops_at_the_first_pull_older_than_since(self):
        pulls = [
            {"number": 3, "updated_at": "2026-11-20T00:00:00Z"},
            {"number": 2, "updated_at": "2026-11-10T00:00:00Z"},
            {"number": 1, "updated_at": "2026-11-01T00:00:00Z"},
        ]
        self.session.get.return_value = _response(
            pulls, next_url=f"{GITHUB_API_URL}/never-fetched"
        )
        since = datetime(2026, 11, 5, tzinfo=timezone.utc)

        result = list(
            self.client.list_pulls_updated_since("Circle-Cat", "purrf", since)
        )

        self.assertEqual([p["number"] for p in result], [3, 2])
        self.assertEqual(self.session.get.call_count, 1)
        self.assertEqual(
            self.session.get.call_args.kwargs["params"],
            {"state": "all", "sort": "updated", "direction": "desc", "per_page": 100},
        )

    def test_list_pulls_without_since_reads_every_page(self):
        next_url = f"{GITHUB_API_URL}/repos/Circle-Cat/purrf/pulls?page=2"
        self.session.get.side_effect = [
            _response(
                [{"number": 2, "updated_at": "2026-11-20T00:00:00Z"}], next_url=next_url
            ),
            _response([{"number": 1, "updated_at": "2020-01-01T00:00:00Z"}]),
        ]

        result = list(self.client.list_pulls_updated_since("Circle-Cat", "purrf", None))

        self.assertEqual([p["number"] for p in result], [2, 1])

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

    def test_get_pull_returns_the_full_record(self):
        self.session.get.return_value = _response({"number": 7, "additions": 12})

        self.assertEqual(
            self.client.get_pull("Circle-Cat", "purrf", 7)["additions"], 12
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
