import os
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus

import requests

from backend.common.environment_constants import (
    LINEAR_CLIENT_ID,
    LINEAR_CLIENT_SECRET,
)

LINEAR_TOKEN_URL = "https://api.linear.app/oauth/token"
LINEAR_GRAPHQL_URL = "https://api.linear.app/graphql"
_PAGE_SIZE = 100
_TIMEOUT_SECONDS = 30
# A client credentials token lives 30 days. Minting another does not revoke
# the old one, so renewing early is harmless.
_TOKEN_RENEW_MARGIN_SECONDS = 24 * 3600

# Linear's workflow state types: an issue in a "started" state is in progress,
# one in "unstarted" or "backlog" is still to do. "completed" and "canceled"
# are closed; "triage" has not been accepted yet and counts as neither.
STARTED_STATES = ("started",)
TODO_STATES = ("unstarted", "backlog")

# Stands for the project of an issue that belongs to none. Linear's project
# ids are UUIDs and Jira's are numbers, so it cannot name a real project.
NO_PROJECT = "linear-no-project"


def is_linear_project(project_id: str) -> bool:
    """Whether a project id is Linear's: a UUID, or NO_PROJECT."""
    if project_id == NO_PROJECT:
        return True
    try:
        uuid.UUID(project_id)
    except ValueError:
        return False
    return True


_ISSUE_FIELDS = """
  identifier title url completedAt trashed
  project { id }
  assignee { email }
  state { type }
"""

# Archived issues are part of history, so finished ones are read with them;
# without includeArchived, Linear leaves them out. Deleted issues come back
# too, until Linear purges them 30 days on, and are skipped.
_COMPLETED_QUERY = f"""
query($after: String, $filter: IssueFilter) {{
  issues(first: {_PAGE_SIZE}, after: $after, includeArchived: true, filter: $filter) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{ {_ISSUE_FIELDS} }}
  }}
}}
"""

_OPEN_QUERY = f"""
query($after: String, $types: [String!]) {{
  issues(first: {_PAGE_SIZE}, after: $after, filter: {{ state: {{ type: {{ in: $types }} }} }}) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{ {_ISSUE_FIELDS} }}
  }}
}}
"""

_PROJECTS_QUERY = f"""
query($after: String) {{
  projects(first: {_PAGE_SIZE}, after: $after, includeArchived: true) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{ id name }}
  }}
}}
"""


@dataclass(frozen=True)
class LinearIssue:
    """One Linear issue with what counting it needs.

    Attributes:
        identifier: The team key and number, such as ``CIR-123``.
        title: The issue's title.
        url: Its page in Linear.
        project_id: The id of the project it belongs to; NO_PROJECT when it
            belongs to none.
        assignee_email: The assignee's address, lowercase; None when nobody is
            assigned.
        state_type: The type of its workflow state, such as ``completed``.
        completed_at: When it was finished; None unless it is.
    """

    identifier: str
    title: str
    url: str
    project_id: str
    assignee_email: str | None
    state_type: str
    completed_at: datetime | None


class LinearClient:
    """Read-only access to the Linear workspace as an OAuth app.

    The app authenticates with the client credentials grant, scope ``read``.
    Its token is kept and renewed a day before it expires; the lock keeps two
    threads from both renewing it.

    Configuration is checked in the constructor, from the environment alone;
    Linear itself is not contacted until the first call.
    """

    def __init__(self, logger, session: requests.Session | None = None):
        """Read the app's credentials from the environment.

        Args:
            logger: Logger instance.
            session: HTTP session to use; a new one by default.

        Raises:
            ValueError: If the client id or secret is missing.
        """
        self.logger = logger
        self._client_id = os.environ.get(LINEAR_CLIENT_ID)
        self._client_secret = os.environ.get(LINEAR_CLIENT_SECRET)
        missing = [
            name
            for name, value in (
                (LINEAR_CLIENT_ID, self._client_id),
                (LINEAR_CLIENT_SECRET, self._client_secret),
            )
            if not value
        ]
        if missing:
            raise ValueError(
                f"Linear app not configured, missing: {', '.join(missing)}"
            )

        self.session = session or requests.Session()
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._token_lock = threading.Lock()

    def _access_token(self) -> str:
        """The current token, minting a new one when it is about to expire."""
        with self._token_lock:
            if self._token and time.time() < self._token_expires_at:
                return self._token
            response = self.session.post(
                LINEAR_TOKEN_URL,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "scope": "read",
                },
                timeout=_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            body = response.json()
            self._token = body["access_token"]
            self._token_expires_at = (
                time.time() + body["expires_in"] - _TOKEN_RENEW_MARGIN_SECONDS
            )
            return self._token

    def _query(self, query: str, variables: dict) -> dict:
        """Run one GraphQL query and return its data.

        A token Linear no longer accepts, such as one revoked from Linear's
        settings, is dropped and the query tried once more with a new one.

        Raises:
            requests.HTTPError: If Linear answers with an error status.
            RuntimeError: If the query itself failed.
        """
        response = self._post_query(query, variables)
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            with self._token_lock:
                self._token = None
            response = self._post_query(query, variables)
        try:
            response.raise_for_status()
        except requests.HTTPError as error:
            # Linear says why in the body, such as RATELIMITED on a 400.
            raise requests.HTTPError(
                f"{error}: {response.text[:500]}", response=response
            ) from error
        body = response.json()
        if body.get("errors"):
            raise RuntimeError(f"Linear query failed: {body['errors']}")
        return body["data"]

    def _post_query(self, query: str, variables: dict) -> requests.Response:
        return self.session.post(
            LINEAR_GRAPHQL_URL,
            json={"query": query, "variables": variables},
            headers={"Authorization": f"Bearer {self._access_token()}"},
            timeout=_TIMEOUT_SECONDS,
        )

    def _issues(self, query: str, variables: dict) -> Iterator[LinearIssue]:
        """Every issue a query matches, page by page."""
        after = None
        while True:
            page = self._query(query, {**variables, "after": after})["issues"]
            for node in page["nodes"]:
                if not node.get("trashed"):
                    yield _issue(node)
            if not page["pageInfo"]["hasNextPage"]:
                return
            after = page["pageInfo"]["endCursor"]

    def list_completed(self, since: datetime | None) -> Iterator[LinearIssue]:
        """Every finished issue, archived ones included.

        An issue reopened after it was finished has no finish time any more
        and is not listed, nor is a deleted one. Canceled issues are never
        finished.

        Args:
            since: Only issues finished at or after this; None for all.

        Yields:
            LinearIssue: Each with ``completed_at`` set.
        """
        completed = {"null": False}
        if since is not None:
            completed["gte"] = since.isoformat()
        return self._issues(_COMPLETED_QUERY, {"filter": {"completedAt": completed}})

    def list_open(self) -> Iterator[LinearIssue]:
        """Every issue in progress or still to do, archived ones left out.

        Yields:
            LinearIssue: Each with a ``state_type`` in STARTED_STATES or
            TODO_STATES.
        """
        return self._issues(_OPEN_QUERY, {"types": [*STARTED_STATES, *TODO_STATES]})

    def list_projects(self) -> dict[str, str]:
        """Every project's name, archived ones included, as their issues still
        count.

        Returns:
            dict[str, str]: Project id to name.
        """
        projects = {}
        after = None
        while True:
            page = self._query(_PROJECTS_QUERY, {"after": after})["projects"]
            for node in page["nodes"]:
                projects[node["id"]] = node["name"]
            if not page["pageInfo"]["hasNextPage"]:
                return projects
            after = page["pageInfo"]["endCursor"]


def _issue(node: dict) -> LinearIssue:
    assignee = node.get("assignee")
    email = (assignee or {}).get("email")
    completed_at = node.get("completedAt")
    return LinearIssue(
        identifier=node["identifier"],
        title=node["title"],
        url=node["url"],
        project_id=(node.get("project") or {}).get("id") or NO_PROJECT,
        assignee_email=email.lower() if email else None,
        state_type=node["state"]["type"],
        completed_at=(
            datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
            if completed_at
            else None
        ),
    )
