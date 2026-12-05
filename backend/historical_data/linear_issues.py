"""Each person's recent finished Linear issues, and their open ones right now.

The weekly rows in Postgres can only answer whole weeks. For ranges inside the
activity window (see ``backend.common.activity_window``), finished issues come
from here instead: one sorted set per assignee address, holding every issue
they finished in the window, scored by when it was finished, plus the
details to list them. Issues in progress or still to do are kept only as a
count of right now, per assignee and project. The Linear sync rebuilds all of
it after every run, along with the names of Linear's projects.
"""

import json
from collections.abc import Iterable
from datetime import datetime

from backend.common.linear_client import STARTED_STATES, TODO_STATES, LinearIssue

# Assignee address (lowercase) -> sorted set of issue identifiers, scored by
# the Unix time each was finished.
DONE_KEY = "linear:done:{email}"
# The addresses that have a done key, so a rebuild can clear them all.
DONE_ACCOUNTS_KEY = "linear:done:accounts"
# The earliest moment the done sets cover, ISO 8601; absent until the first
# build.
DONE_SINCE_KEY = "linear:done:since"
# Issue identifier -> JSON with its title, url and project id, for every issue
# in the done sets.
DONE_DETAILS_KEY = "linear:done:details"
# open_field(address, project id) -> how many issues the assignee has in
# progress in that project, and still to do.
IN_PROGRESS_KEY = "linear:in_progress"
TODO_KEY = "linear:todo"
# Project id -> name, for every Linear project seen. Names are never removed:
# weeks no longer rewritten still name projects Linear has since purged.
PROJECTS_KEY = "linear:projects"


def open_field(email: str, project_id: str) -> str:
    """The field of an assignee's open issues in one project.

    A project id holds no space, so ``field.rsplit(" ", 1)`` splits it back.
    """
    return f"{email} {project_id}"


def done_by_account(
    issues: Iterable[LinearIssue], since: datetime
) -> dict[str, dict[str, float]]:
    """Issues finished at or after ``since``, per assignee, as sorted-set entries.

    Issues nobody is assigned to count for no one and are left out.

    Returns:
        dict[str, dict[str, float]]: Address to identifier to Unix time.
    """
    done: dict[str, dict[str, float]] = {}
    for issue in issues:
        if (
            issue.assignee_email
            and issue.completed_at is not None
            and issue.completed_at >= since
        ):
            done.setdefault(issue.assignee_email, {})[issue.identifier] = (
                issue.completed_at.timestamp()
            )
    return done


def open_counts(issues: Iterable[LinearIssue]) -> tuple[dict[str, int], dict[str, int]]:
    """How many issues each assignee has in progress, and still to do, in
    each project.

    Returns:
        tuple[dict[str, int], dict[str, int]]: In progress and to do, per
        open_field; unassigned issues are left out.
    """
    in_progress: dict[str, int] = {}
    todo: dict[str, int] = {}
    for issue in issues:
        if not issue.assignee_email:
            continue
        if issue.state_type in STARTED_STATES:
            counts = in_progress
        elif issue.state_type in TODO_STATES:
            counts = todo
        else:
            continue
        field = open_field(issue.assignee_email, issue.project_id)
        counts[field] = counts.get(field, 0) + 1
    return in_progress, todo


class LinearIssues:
    """Reads and rebuilds the Linear issue sets and counts in Redis."""

    def __init__(self, redis_client, retry_utils=None):
        """
        Args:
            redis_client: Redis client with decoded responses.
            retry_utils: RetryUtils the reads retry transient errors with;
                without it they run once.
        """
        self.redis_client = redis_client
        self.retry_utils = retry_utils

    def _execute(self, pipe) -> list:
        if self.retry_utils:
            return self.retry_utils.execute_pipeline(pipe)
        return pipe.execute()

    def rebuild_done(self, issues: Iterable[LinearIssue], since: datetime) -> int:
        """Replace every assignee's finished issues with those in ``issues``.

        Done in one transaction, so a reader sees the old sets or the new ones,
        never a mix. The list of addresses is watched, so a rebuild that
        overlaps another starts over instead of leaving the other's sets
        behind unlisted.

        Args:
            issues: Every issue finished at or after ``since``.
            since: The earliest moment the sets will cover.

        Returns:
            int: How many assignees have finished issues.
        """
        issues = list(issues)
        done = done_by_account(issues, since)
        kept = {member for members in done.values() for member in members}
        details = {
            issue.identifier: json.dumps({
                "title": issue.title,
                "url": issue.url,
                "project_id": issue.project_id,
            })
            for issue in issues
            if issue.identifier in kept
        }

        def replace(pipe):
            old = pipe.smembers(DONE_ACCOUNTS_KEY) or set()
            pipe.multi()
            for email in old:
                pipe.delete(DONE_KEY.format(email=email))
            pipe.delete(DONE_ACCOUNTS_KEY)
            pipe.delete(DONE_DETAILS_KEY)
            for email, members in done.items():
                pipe.zadd(DONE_KEY.format(email=email), members)
            if done:
                pipe.sadd(DONE_ACCOUNTS_KEY, *done)
            if details:
                pipe.hset(DONE_DETAILS_KEY, mapping=details)
            pipe.set(DONE_SINCE_KEY, since.isoformat())

        self.redis_client.transaction(replace, DONE_ACCOUNTS_KEY)
        return len(done)

    def replace_open_counts(self, issues: Iterable[LinearIssue]) -> None:
        """Replace the in-progress and to-do counts in one transaction."""
        in_progress, todo = open_counts(issues)
        pipe = self.redis_client.pipeline(transaction=True)
        pipe.delete(IN_PROGRESS_KEY)
        pipe.delete(TODO_KEY)
        if in_progress:
            pipe.hset(IN_PROGRESS_KEY, mapping=in_progress)
        if todo:
            pipe.hset(TODO_KEY, mapping=todo)
        pipe.execute()

    def update_projects(self, projects: dict[str, str]) -> None:
        """Add or rename projects, keeping those Linear no longer lists.

        Args:
            projects: Project id to name.
        """
        if projects:
            self.redis_client.hset(PROJECTS_KEY, mapping=projects)

    def done_counts(
        self, emails: Iterable[str], start: datetime, end: datetime
    ) -> dict[str, int]:
        """How many issues each address finished between two moments, both
        included.

        Only moments inside the window the sets were built for are counted;
        an address with no set, or no Linear sync yet, counts 0.

        Args:
            emails: Assignee addresses, lowercase.
            start: First moment counted.
            end: Last moment counted.

        Returns:
            dict[str, int]: Per address given.
        """
        emails = list(dict.fromkeys(emails))
        if not emails:
            return {}
        pipe = self.redis_client.pipeline(transaction=False)
        for email in emails:
            pipe.zcount(
                DONE_KEY.format(email=email), start.timestamp(), end.timestamp()
            )
        return dict(zip(emails, self._execute(pipe)))

    def current_open_counts(
        self, emails: Iterable[str]
    ) -> tuple[dict[str, int], dict[str, int]]:
        """How many issues each address has in progress, and still to do,
        as of the last sync.

        Args:
            emails: Assignee addresses, lowercase.

        Returns:
            tuple[dict[str, int], dict[str, int]]: In progress and to do, per
            address given; 0 for none.
        """
        emails = list(dict.fromkeys(emails))
        if not emails:
            return {}, {}
        pipe = self.redis_client.pipeline(transaction=False)
        pipe.hmget(IN_PROGRESS_KEY, emails)
        pipe.hmget(TODO_KEY, emails)
        in_progress, todo = self._execute(pipe)
        return (
            {email: int(n or 0) for email, n in zip(emails, in_progress)},
            {email: int(n or 0) for email, n in zip(emails, todo)},
        )
