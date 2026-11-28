import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import quote

import jwt
import requests

from backend.common.environment_constants import (
    GITHUB_APP_ID,
    GITHUB_APP_INSTALLATION_ID,
    GITHUB_APP_PRIVATE_KEY,
)

GITHUB_API_URL = "https://api.github.com"
GITHUB_GRAPHQL_URL = f"{GITHUB_API_URL}/graphql"
_PAGE_SIZE = 100
_TIMEOUT_SECONDS = 30
# An installation token lives an hour; renew it with a few minutes to spare.
_TOKEN_RENEW_MARGIN_SECONDS = 300
# The App JWT may live ten minutes at most. Backdate it a minute for clock skew.
_APP_JWT_LIFETIME_SECONDS = 540
_APP_JWT_BACKDATE_SECONDS = 60


# A page of pull requests with what counting them needs. A deleted account
# comes back as a null author.
_PULLS_QUERY = """
query($owner: String!, $repo: String!, $cursor: String, $states: [PullRequestState!]) {
  repository(owner: $owner, name: $repo) {
    pullRequests(first: 50, after: $cursor, states: $states,
                 orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number state isDraft additions mergedAt closedAt updatedAt
        author { __typename login ... on User { databaseId } ... on Bot { databaseId } }
        reviews(first: 100) {
          pageInfo { hasNextPage }
          nodes { submittedAt author { __typename login ... on User { databaseId } ... on Bot { databaseId } } }
        }
        comments(first: 100) {
          pageInfo { hasNextPage }
          nodes { createdAt author { __typename login ... on User { databaseId } ... on Bot { databaseId } } }
        }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class Actor:
    """Who did something: a numeric id, the username at the time, and whether
    the account is a bot rather than a person."""

    id: int | None
    login: str
    is_bot: bool


@dataclass(frozen=True)
class Activity:
    """A review or a comment: when, and by whom (None for a deleted account)."""

    at: datetime
    actor: Actor | None


@dataclass(frozen=True)
class PullActivity:
    """One pull request with what counting it needs."""

    number: int
    state: str
    is_draft: bool
    additions: int
    merged_at: datetime | None
    closed_at: datetime | None
    updated_at: datetime
    author: Actor | None
    reviews: list[Activity] = field(default_factory=list)
    comments: list[Activity] = field(default_factory=list)


class GitHubClient:
    """Read-only access to one GitHub organization as a GitHub App installation.

    The App signs a short-lived JWT with its private key and trades it for an
    installation token, which every other call uses. The token is kept and
    renewed shortly before it expires; the lock keeps two threads from both
    renewing it.

    Configuration is checked in the constructor, from the environment alone;
    GitHub itself is not contacted until the first call.
    """

    def __init__(self, logger, session: requests.Session | None = None):
        """Read the App's credentials from the environment.

        Args:
            logger: Logger instance.
            session: HTTP session to use; a new one by default.

        Raises:
            ValueError: If any of the App id, installation id or private key
                is missing.
        """
        self.logger = logger
        self._app_id = os.environ.get(GITHUB_APP_ID)
        self._installation_id = os.environ.get(GITHUB_APP_INSTALLATION_ID)
        self._private_key = os.environ.get(GITHUB_APP_PRIVATE_KEY)
        missing = [
            name
            for name, value in (
                (GITHUB_APP_ID, self._app_id),
                (GITHUB_APP_INSTALLATION_ID, self._installation_id),
                (GITHUB_APP_PRIVATE_KEY, self._private_key),
            )
            if not value
        ]
        if missing:
            raise ValueError(
                f"GitHub App not configured, missing: {', '.join(missing)}"
            )

        self.session = session or requests.Session()
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._token_lock = threading.Lock()

    def _app_jwt(self) -> str:
        """A JWT that authenticates as the App itself, for minting tokens."""
        now = int(time.time())
        return jwt.encode(
            {
                "iat": now - _APP_JWT_BACKDATE_SECONDS,
                "exp": now + _APP_JWT_LIFETIME_SECONDS,
                "iss": self._app_id,
            },
            self._private_key,
            algorithm="RS256",
        )

    def _installation_token(self) -> str:
        """The current installation token, minted again when close to expiry."""
        with self._token_lock:
            if self._token and time.time() < self._token_expires_at:
                return self._token
            response = self.session.post(
                f"{GITHUB_API_URL}/app/installations/{self._installation_id}/access_tokens",
                headers={
                    "Authorization": f"Bearer {self._app_jwt()}",
                    "Accept": "application/vnd.github+json",
                },
                timeout=_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            body = response.json()
            self._token = body["token"]
            self._token_expires_at = (
                _parse_time(body["expires_at"]).timestamp()
                - _TOKEN_RENEW_MARGIN_SECONDS
            )
            return self._token

    def _get(self, url: str, params: dict | None = None) -> requests.Response:
        """GET one page as the installation; raises on any non-2xx status."""
        response = self.session.get(
            url,
            params=params,
            headers={
                "Authorization": f"Bearer {self._installation_token()}",
                "Accept": "application/vnd.github+json",
            },
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response

    def _paginate(
        self, path: str, params: dict | None = None, items_key: str | None = None
    ) -> Iterator[dict]:
        """Yield every item of a list endpoint, following the Link header.

        Args:
            path: API path starting with "/".
            params: Query parameters for the first page; later pages carry
                their own in the "next" link.
            items_key: For endpoints that wrap the list in an object, the key
                holding it.
        """
        url = f"{GITHUB_API_URL}{path}"
        params = {**(params or {}), "per_page": _PAGE_SIZE}
        while url:
            response = self._get(url, params)
            body = response.json()
            yield from (body[items_key] if items_key else body)
            url = response.links.get("next", {}).get("url")
            params = None

    def list_repositories(self) -> list[str]:
        """Names of every repository the installation can see, sorted."""
        return sorted(
            repo["name"]
            for repo in self._paginate(
                "/installation/repositories", items_key="repositories"
            )
        )

    def _graphql(self, query: str, variables: dict) -> dict:
        """Run one GraphQL query as the installation and return its data.

        Raises:
            requests.HTTPError: On a non-2xx response.
            RuntimeError: When GraphQL reports errors in a 200 response.
        """
        response = self.session.post(
            GITHUB_GRAPHQL_URL,
            json={"query": query, "variables": variables},
            headers={"Authorization": f"Bearer {self._installation_token()}"},
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")
        return body["data"]

    def list_pulls(
        self, owner: str, repo: str, since: datetime | None, open_only: bool = False
    ) -> Iterator[PullActivity]:
        """Pull requests with their reviews and comments, most recently updated first.

        One GraphQL query brings back a page of pull requests together with
        their line counts, reviews and conversation comments; over REST that
        is three calls per pull request, which a full backfill of a few
        thousand pull requests would run out of hourly quota on. A pull
        request with more reviews or comments than one page holds has the
        rest read over REST.

        Paging stops at the first pull request updated before ``since``.

        Args:
            owner: The organization.
            repo: The repository name.
            since: Oldest update time to include, timezone-aware; None reads
                the whole history.
            open_only: Only pull requests that are still open.

        Yields:
            PullActivity: One per pull request.
        """
        cursor = None
        while True:
            data = self._graphql(
                _PULLS_QUERY,
                {
                    "owner": owner,
                    "repo": repo,
                    "cursor": cursor,
                    "states": ["OPEN"] if open_only else None,
                },
            )
            page = data["repository"]["pullRequests"]
            for node in page["nodes"]:
                pull = self._pull_from_node(owner, repo, node)
                if since is not None and pull.updated_at < since:
                    return
                yield pull
            if not page["pageInfo"]["hasNextPage"]:
                return
            cursor = page["pageInfo"]["endCursor"]

    def _pull_from_node(self, owner: str, repo: str, node: dict) -> PullActivity:
        """Turn one GraphQL pull request into a PullActivity, completing long lists."""
        number = node["number"]
        if node["reviews"]["pageInfo"]["hasNextPage"]:
            reviews = [
                Activity(_parse_time(r["submitted_at"]), _actor_from_rest(r["user"]))
                for r in self.list_reviews(owner, repo, number)
                if r.get("submitted_at")
            ]
        else:
            reviews = [
                Activity(
                    _parse_time(r["submittedAt"]), _actor_from_graphql(r["author"])
                )
                for r in node["reviews"]["nodes"]
                if r.get("submittedAt")
            ]
        if node["comments"]["pageInfo"]["hasNextPage"]:
            comments = [
                Activity(_parse_time(c["created_at"]), _actor_from_rest(c["user"]))
                for c in self.list_issue_comments(owner, repo, number)
            ]
        else:
            comments = [
                Activity(_parse_time(c["createdAt"]), _actor_from_graphql(c["author"]))
                for c in node["comments"]["nodes"]
            ]
        return PullActivity(
            number=number,
            state=node["state"],
            is_draft=node["isDraft"],
            additions=node["additions"],
            merged_at=_parse_time(node["mergedAt"]) if node["mergedAt"] else None,
            closed_at=_parse_time(node["closedAt"]) if node["closedAt"] else None,
            updated_at=_parse_time(node["updatedAt"]),
            author=_actor_from_graphql(node["author"]),
            reviews=reviews,
            comments=comments,
        )

    def list_reviews(self, owner: str, repo: str, number: int) -> list[dict]:
        """Every review submitted on a pull request, oldest first."""
        return list(
            self._paginate(
                f"/repos/{quote(owner)}/{quote(repo)}/pulls/{number}/reviews"
            )
        )

    def list_issue_comments(self, owner: str, repo: str, number: int) -> list[dict]:
        """Every comment on a pull request's conversation, oldest first.

        Comments on lines of code belong to reviews and come with list_reviews.
        """
        return list(
            self._paginate(
                f"/repos/{quote(owner)}/{quote(repo)}/issues/{number}/comments"
            )
        )

    def list_pull_commits(self, owner: str, repo: str, number: int) -> list[dict]:
        """The commits of a pull request, with their author email addresses."""
        return list(
            self._paginate(
                f"/repos/{quote(owner)}/{quote(repo)}/pulls/{number}/commits"
            )
        )

    def get_user_id(self, login: str) -> int | None:
        """The numeric id of a username, or None if no such user exists."""
        user = self._get_user(f"/users/{quote(login)}")
        return user["id"] if user else None

    def get_user_login(self, user_id: int) -> str | None:
        """The current username of a numeric id, or None if no such user exists."""
        user = self._get_user(f"/user/{int(user_id)}")
        return user["login"] if user else None

    def _get_user(self, path: str) -> dict | None:
        """A user record, or None on 404."""
        try:
            return self._get(f"{GITHUB_API_URL}{path}").json()
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                return None
            raise


def _parse_time(value: str) -> datetime:
    """Parse GitHub's ISO 8601 timestamps, which end in Z."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _actor_from_graphql(author: dict | None) -> Actor | None:
    """An Actor from a GraphQL author, or None for a deleted account."""
    if not author:
        return None
    return Actor(
        id=author.get("databaseId"),
        login=author["login"],
        is_bot=author["__typename"] == "Bot" or author["login"].endswith("[bot]"),
    )


def _actor_from_rest(user: dict | None) -> Actor | None:
    """An Actor from a REST user, or None for a deleted account."""
    if not user:
        return None
    return Actor(
        id=user.get("id"),
        login=user["login"],
        is_bot=user.get("type") == "Bot" or user["login"].endswith("[bot]"),
    )
