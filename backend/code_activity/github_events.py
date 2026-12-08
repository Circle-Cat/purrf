"""Each person's recent GitHub events, for counting a range to the day.

The weekly rows in Postgres can only answer whole weeks. For ranges inside the
activity window (see ``backend.common.activity_window``), counts come from
here instead: one sorted set per GitHub account, holding every merge, close
and first review of theirs in the window, scored by when it happened. The
sync rebuilds it from its pull request records after every run.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta

from backend.code_activity.github_counting import PullRecord
from backend.repository.code_weekly_stats_repository import CodeTotals

# Pull request records the sync keeps; see GitHubSyncService. Each is stored
# again, with a fresh expiry, every time the pull request is seen to change.
# The expiry must outlast the activity window (WINDOW_WEEKS weeks), so every
# pull request with an event in a recounted week is still stored.
PULL_RECORD_KEY = "github:pr:{repo}#{number}"
PULL_RECORD_TTL = timedelta(days=90)
# Numeric GitHub id -> sorted set of "<kind>:<repo>#<number>", scored by the
# event's Unix time.
EVENTS_KEY = "github:events:{github_id}"
# The ids that have an events key, so a rebuild can clear them all.
EVENT_ACCOUNTS_KEY = "github:events:accounts"
# The earliest moment the events cover, ISO 8601; absent until the first build.
EVENTS_SINCE_KEY = "github:events:since"

MERGED = "merged"
CLOSED = "closed"
REVIEWED = "reviewed"


def account_events(
    records: Iterable[PullRecord], since: datetime
) -> dict[int, dict[str, float]]:
    """Every event at or after ``since``, per account, as sorted-set entries.

    The same events ``count_weeks`` counts: a merge or an unmerged close for
    the author, and each other person's first review or comment.

    Args:
        records: Pull requests, each once.
        since: Events before this are left out.

    Returns:
        dict[int, dict[str, float]]: Numeric GitHub id to member to Unix time.
    """
    events: dict[int, dict[str, float]] = {}

    def add(account: int, kind: str, record: PullRecord, moment: datetime):
        if moment >= since:
            member = f"{kind}:{record.repo}#{record.number}"
            events.setdefault(account, {})[member] = moment.timestamp()

    for record in records:
        if record.author_id is not None:
            if record.merged_at is not None:
                add(record.author_id, MERGED, record, record.merged_at)
            elif record.closed_at is not None:
                add(record.author_id, CLOSED, record, record.closed_at)
        for reviewer, first in record.reviewers.items():
            add(reviewer, REVIEWED, record, first)
    return events


class GitHubEvents:
    """Reads and rebuilds the per-account event sets in Redis."""

    def __init__(self, redis_client):
        """
        Args:
            redis_client: Redis client with decoded responses.
        """
        self.redis_client = redis_client

    def rebuild(self, records: Iterable[PullRecord], since: datetime) -> int:
        """Replace every account's events with those in these records.

        Done in one transaction, so a reader sees the old sets or the new ones,
        never a mix. The list of accounts is watched, so a rebuild that
        overlaps another starts over instead of leaving the other's sets
        behind unlisted.

        Args:
            records: Every pull request with an event at or after ``since``.
            since: The earliest moment the sets will cover.

        Returns:
            int: How many accounts have events.
        """
        events = account_events(records, since)

        def replace(pipe):
            old = pipe.smembers(EVENT_ACCOUNTS_KEY) or set()
            pipe.multi()
            for github_id in old:
                pipe.delete(EVENTS_KEY.format(github_id=github_id))
            pipe.delete(EVENT_ACCOUNTS_KEY)
            for github_id, members in events.items():
                pipe.zadd(EVENTS_KEY.format(github_id=github_id), members)
            if events:
                pipe.sadd(EVENT_ACCOUNTS_KEY, *[str(i) for i in events])
            pipe.set(EVENTS_SINCE_KEY, since.isoformat())

        self.redis_client.transaction(replace, EVENT_ACCOUNTS_KEY)
        return len(events)

    def covers(self, start: datetime, now: datetime) -> bool:
        """Whether the sets can count every event from ``start`` on.

        They can until the records behind their earliest events expire, which
        a daily sync never lets happen; after a long outage the weekly rows
        are the safer read.

        Args:
            start: First moment to be counted.
            now: The current time.

        Returns:
            bool: True when the sets start at or before ``start`` and their
            earliest records are still kept.
        """
        since = self.redis_client.get(EVENTS_SINCE_KEY)
        if since is None:
            return False
        since = datetime.fromisoformat(since)
        return since <= start and now < since + PULL_RECORD_TTL

    def totals(
        self,
        github_ids: Iterable[int],
        start: datetime,
        end: datetime,
        repos: list[str] | None = None,
    ) -> dict[int, CodeTotals]:
        """Each account's counts between two moments, both included.

        Args:
            github_ids: Whose counts to add up.
            start: First moment counted.
            end: Last moment counted.
            repos: Only these repositories; None for all.

        Returns:
            dict[int, CodeTotals]: Per id with any events.
        """
        ids = list(dict.fromkeys(github_ids))
        if not ids:
            return {}
        pipe = self.redis_client.pipeline(transaction=False)
        for github_id in ids:
            pipe.zrangebyscore(
                EVENTS_KEY.format(github_id=github_id),
                start.timestamp(),
                end.timestamp(),
            )
        wanted = set(repos) if repos else None
        counts: dict[int, dict[str, list[str]]] = {}
        for github_id, members in zip(ids, pipe.execute()):
            for member in members:
                kind, pull = member.split(":", 1)
                repo, number = pull.rsplit("#", 1)
                if wanted is None or repo in wanted:
                    counts.setdefault(github_id, {}).setdefault(kind, []).append(
                        PULL_RECORD_KEY.format(repo=repo, number=number)
                    )
        additions = self._additions([
            key for kinds in counts.values() for key in kinds.get(MERGED, [])
        ])
        return {
            github_id: CodeTotals(
                merged=len(kinds.get(MERGED, [])),
                loc_merged=sum(additions.get(k, 0) for k in kinds.get(MERGED, [])),
                reviewed=len(kinds.get(REVIEWED, [])),
                closed=len(kinds.get(CLOSED, [])),
            )
            for github_id, kinds in counts.items()
        }

    def _additions(self, record_keys: list[str]) -> dict[str, int]:
        """Lines added by each merged pull request, from its record."""
        if not record_keys:
            return {}
        values = self.redis_client.mget(record_keys)
        return {
            key: PullRecord.model_validate_json(value).additions
            for key, value in zip(record_keys, values)
            # While covers() holds no record is missing; one deleted by hand
            # adds no lines.
            if value is not None
        }
