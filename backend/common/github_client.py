import os
import threading
import time
from collections.abc import Iterator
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
_PAGE_SIZE = 100
_TIMEOUT_SECONDS = 30
# An installation token lives an hour; renew it with a few minutes to spare.
_TOKEN_RENEW_MARGIN_SECONDS = 300
# The App JWT may live ten minutes at most. Backdate it a minute for clock skew.
_APP_JWT_LIFETIME_SECONDS = 540
_APP_JWT_BACKDATE_SECONDS = 60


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

    def list_pulls_updated_since(
        self, owner: str, repo: str, since: datetime | None
    ) -> Iterator[dict]:
        """Pull requests in any state, most recently updated first, back to ``since``.

        The list endpoint is used rather than search, which stops at 1000
        results. It is sorted by update time, so paging stops at the first pull
        request older than ``since``; None reads the whole history.

        Args:
            owner: The organization.
            repo: The repository name.
            since: Oldest update time to include, timezone-aware.

        Yields:
            dict: Pull request summaries as the list endpoint returns them. They
            do not carry line counts; see get_pull.
        """
        for pull in self._paginate(
            f"/repos/{quote(owner)}/{quote(repo)}/pulls",
            {"state": "all", "sort": "updated", "direction": "desc"},
        ):
            if since is not None and _parse_time(pull["updated_at"]) < since:
                return
            yield pull

    def get_pull(self, owner: str, repo: str, number: int) -> dict:
        """One pull request in full, including ``additions``."""
        return self._get(
            f"{GITHUB_API_URL}/repos/{quote(owner)}/{quote(repo)}/pulls/{number}"
        ).json()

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
