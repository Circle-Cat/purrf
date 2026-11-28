"""Turning GitHub pull requests into weekly counts.

Everything here is a pure function over plain data, so the counting rules can
be tested without GitHub, Redis or a database.

The rules match what Gerrit counted, since the two are shown added together:

- merged: a pull request merged that week, counted for its author, with its
  added lines (Gerrit counted insertions only);
- closed: a pull request closed without merging that week, for its author;
- reviewed: the first review or conversation comment a person left on someone
  else's pull request, counted once per person per pull request in the week
  of that first one (Gerrit counted any comment-added the same way).

Bots never count: not as authors and not as reviewers.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from backend.common.github_client import Actor, PullActivity
from backend.repository.code_weekly_stats_repository import CodeWeekCounts


@dataclass(frozen=True)
class PullRecord:
    """What a pull request contributes to the counts, small enough to keep.

    Attributes:
        repo: Repository name.
        number: Pull request number.
        author_id: The author's numeric GitHub id; None for a bot or a
            deleted account, which add nothing as authors.
        additions: Lines added.
        merged_at: When it merged, if it did.
        closed_at: When it closed, if it did; set for merged ones too.
        reviewers: Numeric GitHub id to the time of that person's first
            review or comment, for everyone but the author and bots.
    """

    repo: str
    number: int
    author_id: int | None
    additions: int
    merged_at: datetime | None
    closed_at: datetime | None
    reviewers: dict[int, datetime]

    def to_json(self) -> dict:
        """A JSON-safe dict, read back by from_json."""
        return {
            "repo": self.repo,
            "number": self.number,
            "author_id": self.author_id,
            "additions": self.additions,
            "merged_at": _iso(self.merged_at),
            "closed_at": _iso(self.closed_at),
            "reviewers": {str(k): v.isoformat() for k, v in self.reviewers.items()},
        }

    @classmethod
    def from_json(cls, data: dict) -> "PullRecord":
        """The inverse of to_json."""
        return cls(
            repo=data["repo"],
            number=data["number"],
            author_id=data["author_id"],
            additions=data["additions"],
            merged_at=_from_iso(data["merged_at"]),
            closed_at=_from_iso(data["closed_at"]),
            reviewers={
                int(k): datetime.fromisoformat(v) for k, v in data["reviewers"].items()
            },
        )


def _is_person(actor: Actor | None) -> bool:
    """Whether an actor is a person with an id we can count against."""
    return actor is not None and not actor.is_bot and actor.id is not None


def pull_record(repo: str, pull: PullActivity) -> PullRecord:
    """Reduce a pull request to what counting it needs.

    Args:
        repo: The repository it belongs to.
        pull: The pull request with its reviews and comments.

    Returns:
        PullRecord: Its author (if a person), size, merge and close times,
        and each other person's first review or comment.
    """
    author_id = pull.author.id if _is_person(pull.author) else None
    reviewers: dict[int, datetime] = {}
    for activity in [*pull.reviews, *pull.comments]:
        if not _is_person(activity.actor) or activity.actor.id == author_id:
            continue
        first = reviewers.get(activity.actor.id)
        if first is None or activity.at < first:
            reviewers[activity.actor.id] = activity.at
    return PullRecord(
        repo=repo,
        number=pull.number,
        author_id=author_id,
        additions=pull.additions,
        merged_at=pull.merged_at,
        closed_at=pull.closed_at,
        reviewers=reviewers,
    )


def week_start(moment: datetime) -> date:
    """The Monday (UTC) of the week a moment falls in."""
    day = moment.astimezone(timezone.utc).date()
    return day - timedelta(days=day.weekday())


def recent_weeks(now: datetime, count: int) -> set[date]:
    """The Mondays of the ``count`` weeks ending with the one ``now`` is in."""
    current = week_start(now)
    return {current - timedelta(weeks=i) for i in range(count)}


def count_weeks(
    records: list[PullRecord], weeks: set[date] | None
) -> list[CodeWeekCounts]:
    """Add pull requests up into per-account, per-repository weekly counts.

    Args:
        records: The pull requests to count. Each should appear once.
        weeks: Only events in these weeks count; None counts every week.

    Returns:
        list[CodeWeekCounts]: One row per account, repository and week with
        anything in it, sorted for a stable order.
    """
    totals: dict[tuple[str, str, date], list[int]] = {}

    def add(account: int, repo: str, moment: datetime, index: int, amount: int):
        week = week_start(moment)
        if weeks is not None and week not in weeks:
            return
        counts = totals.setdefault((str(account), repo, week), [0, 0, 0, 0])
        counts[index] += amount

    for record in records:
        if record.author_id is not None:
            if record.merged_at is not None:
                add(record.author_id, record.repo, record.merged_at, 0, 1)
                add(
                    record.author_id, record.repo, record.merged_at, 1, record.additions
                )
            elif record.closed_at is not None:
                add(record.author_id, record.repo, record.closed_at, 3, 1)
        for reviewer, first in record.reviewers.items():
            add(reviewer, record.repo, first, 2, 1)

    return [
        CodeWeekCounts(account, repo, week, merged, loc, reviewed, closed)
        for (account, repo, week), (merged, loc, reviewed, closed) in sorted(
            totals.items()
        )
    ]


def open_pull_counts(pulls: list[PullActivity]) -> dict[int, int]:
    """Open, non-draft pull requests per author, for the "under review" column.

    Drafts are left out, as Gerrit left out work-in-progress changes.
    """
    counts: dict[int, int] = {}
    for pull in pulls:
        if pull.state == "OPEN" and not pull.is_draft and _is_person(pull.author):
            counts[pull.author.id] = counts.get(pull.author.id, 0) + 1
    return counts


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def _from_iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
