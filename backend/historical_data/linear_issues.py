"""Each person's recent finished Linear issues, and their open ones right now.

The weekly rows in Postgres can only answer whole weeks. For ranges inside the
activity window (see ``backend.common.activity_window``), finished issues come
from here instead: one sorted set per assignee address, holding every issue
they finished in the window, scored by when it was finished, plus the
details to list them. Issues in progress or still to do are kept as they are
right now, each with its details. The Linear sync rebuilds all of it after
every run, along with the names of Linear's projects.
"""

import json
from collections.abc import Iterable
from datetime import datetime

from backend.common.linear_client import STARTED_STATES, TODO_STATES, LinearIssue
from backend.internal_activity_service.pipeline_results import (
    checked_pipeline_results,
)

# Assignee address (lowercase) -> sorted set of issue identifiers, scored by
# the Unix time each was finished.
DONE_KEY = "linear:done:{email}"
# The addresses that have a done key, so a rebuild can clear them all.
DONE_ACCOUNTS_KEY = "linear:done:accounts"
# The earliest moment the done sets cover, ISO 8601; absent until the first
# build.
DONE_SINCE_KEY = "linear:done:since"
# Issue identifier -> JSON with its title, url, project id and when it was
# finished (ISO 8601), for every issue in the done sets.
DONE_DETAILS_KEY = "linear:done:details"
# open_field(address, project id) -> how many issues the assignee has in
# progress in that project, and still to do.
IN_PROGRESS_KEY = "linear:in_progress"
TODO_KEY = "linear:todo"
# Issue identifier -> JSON with its title, url, project id, assignee address
# and Linear state type (one of STARTED_STATES or TODO_STATES), for every
# assigned issue in progress or still to do.
OPEN_KEY = "linear:open"
# Assignee address (lowercase) -> set of the identifiers in OPEN_KEY assigned
# to it, so one person's open issues are read without reading everyone's.
OPEN_INDEX_KEY = "linear:open:{email}"
# The addresses that have an open index, so a rebuild can clear them all.
OPEN_ACCOUNTS_KEY = "linear:open:accounts"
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


def listed_open(issues: Iterable[LinearIssue]) -> list[LinearIssue]:
    """The assigned issues in progress or still to do: those kept open."""
    return [
        issue
        for issue in issues
        if issue.assignee_email and issue.state_type in STARTED_STATES + TODO_STATES
    ]


def open_by_account(issues: Iterable[LinearIssue]) -> dict[str, set[str]]:
    """The OPEN_INDEX_KEY sets: each assignee's open issue identifiers."""
    index: dict[str, set[str]] = {}
    for issue in listed_open(issues):
        index.setdefault(issue.assignee_email, set()).add(issue.identifier)
    return index


def open_details(issues: Iterable[LinearIssue]) -> dict[str, str]:
    """The OPEN_KEY entries for the assigned issues in progress or to do."""
    entries = {}
    for issue in listed_open(issues):
        entries[issue.identifier] = json.dumps({
            "title": issue.title,
            "url": issue.url,
            "project_id": issue.project_id,
            "assignee_email": issue.assignee_email,
            "state_type": issue.state_type,
        })
    return entries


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

    def _execute(self, pipe, expected_count: int) -> list:
        """Run a read pipeline, failing as unavailable data on a short reply."""
        if self.retry_utils:
            results = self.retry_utils.execute_pipeline(pipe)
        else:
            results = pipe.execute()
        return checked_pipeline_results(results, expected_count)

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
                "completed_at": issue.completed_at.isoformat(),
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
        """Replace the in-progress and to-do counts, and the open issues
        themselves with each assignee's index of them.

        Done in one transaction, with the list of addresses watched, as in
        rebuild_done.
        """
        issues = list(issues)
        in_progress, todo = open_counts(issues)
        details = open_details(issues)
        index = open_by_account(issues)

        def replace(pipe):
            old = pipe.smembers(OPEN_ACCOUNTS_KEY) or set()
            pipe.multi()
            for email in old:
                pipe.delete(OPEN_INDEX_KEY.format(email=email))
            pipe.delete(OPEN_ACCOUNTS_KEY)
            pipe.delete(IN_PROGRESS_KEY)
            pipe.delete(TODO_KEY)
            pipe.delete(OPEN_KEY)
            if in_progress:
                pipe.hset(IN_PROGRESS_KEY, mapping=in_progress)
            if todo:
                pipe.hset(TODO_KEY, mapping=todo)
            if details:
                pipe.hset(OPEN_KEY, mapping=details)
            for email, identifiers in index.items():
                pipe.sadd(OPEN_INDEX_KEY.format(email=email), *identifiers)
            if index:
                pipe.sadd(OPEN_ACCOUNTS_KEY, *index)

        self.redis_client.transaction(replace, OPEN_ACCOUNTS_KEY)

    def update_projects(self, projects: dict[str, str]) -> None:
        """Add or rename projects, keeping those Linear no longer lists.

        Args:
            projects: Project id to name.
        """
        if projects:
            self.redis_client.hset(PROJECTS_KEY, mapping=projects)

    def project_names(self) -> dict[str, str]:
        """Every Linear project's name by id, as of the last sync."""
        pipe = self.redis_client.pipeline(transaction=False)
        pipe.hgetall(PROJECTS_KEY)
        [names] = self._execute(pipe, 1)
        return names or {}

    def done_counts(
        self,
        emails: Iterable[str],
        start: datetime,
        end: datetime,
        projects: Iterable[str] | None = None,
    ) -> dict[str, int]:
        """How many issues each address finished between two moments, both
        included.

        Only moments inside the window the sets were built for are counted;
        an address with no set, or no Linear sync yet, counts 0.

        Args:
            emails: Assignee addresses, lowercase.
            start: First moment counted.
            end: Last moment counted.
            projects: Only issues in these projects (NO_PROJECT for those in
                none); None for every project.

        Returns:
            dict[str, int]: Per address given.
        """
        emails = list(dict.fromkeys(emails))
        if not emails:
            return {}
        low, high = start.timestamp(), end.timestamp()
        pipe = self.redis_client.pipeline(transaction=False)
        if projects is None:
            for email in emails:
                pipe.zcount(DONE_KEY.format(email=email), low, high)
            return dict(zip(emails, self._execute(pipe, len(emails))))

        for email in emails:
            pipe.zrangebyscore(DONE_KEY.format(email=email), low, high)
        finished = dict(zip(emails, self._execute(pipe, len(emails))))
        identifiers = sorted({i for found in finished.values() for i in found})
        if not identifiers:
            return dict.fromkeys(emails, 0)
        pipe = self.redis_client.pipeline(transaction=False)
        pipe.hmget(DONE_DETAILS_KEY, identifiers)
        [details] = self._execute(pipe, 1)
        wanted = set(projects)
        kept = {
            identifier
            for identifier, detail in zip(identifiers, details)
            if detail and json.loads(detail).get("project_id") in wanted
        }
        return {
            email: sum(1 for i in found if i in kept)
            for email, found in finished.items()
        }

    def current_open_counts(
        self, emails: Iterable[str], projects: Iterable[str] | None = None
    ) -> tuple[dict[str, int], dict[str, int]]:
        """How many issues each address has in progress, and still to do,
        as of the last sync.

        Args:
            emails: Assignee addresses, lowercase.
            projects: Only issues in these projects (NO_PROJECT for those in
                none); None for every project.

        Returns:
            tuple[dict[str, int], dict[str, int]]: In progress and to do, per
            address given; 0 for none.
        """
        emails = list(dict.fromkeys(emails))
        if not emails:
            return {}, {}
        pipe = self.redis_client.pipeline(transaction=False)
        pipe.hgetall(IN_PROGRESS_KEY)
        pipe.hgetall(TODO_KEY)
        wanted = None if projects is None else set(projects)

        def per_address(counts):
            totals = dict.fromkeys(emails, 0)
            for field, n in (counts or {}).items():
                email, project = field.rsplit(" ", 1)
                if email in totals and (wanted is None or project in wanted):
                    totals[email] += int(n)
            return totals

        in_progress, todo = self._execute(pipe, 2)
        return per_address(in_progress), per_address(todo)
