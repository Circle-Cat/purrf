import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.code_activity.github_counting import (
    PullRecord,
    count_weeks,
    open_pull_counts,
    pull_record,
    recent_weeks,
    week_start,
)
from backend.code_activity.github_events import PULL_RECORD_KEY, GitHubEvents
from backend.common.activity_window import WINDOW_WEEKS, day_start, window_start

GITHUB_ORG = "Circle-Cat"

# Pull request records (PULL_RECORD_KEY) kept for recounting recent weeks.
# Each is stored again, with a fresh expiry, every time the pull request is
# seen to change.
PULL_RECORD_PATTERN = "github:pr:*"
PULL_RECORD_TTL = timedelta(days=90)
# Numeric GitHub id -> open, non-draft pull requests, replaced on every run.
OPEN_PULLS_KEY = "github:open_prs"
# When the last successful run started; the next one reads changes from there.
LAST_SUCCESS_KEY = "github:sync:last_success"

# Weeks recounted on every run. 12 weeks is 84 days, inside the records'
# 90-day expiry: anything that happened in a recounted week happened within
# 84 days, so its pull request changed then and was stored then.
# They are the activity window, which the event sets cover too.
RECOUNT_WEEKS = WINDOW_WEEKS
# Changes are read from a day before the last successful start, so a run that
# overlapped a change still sees it. Recounting whole weeks makes the overlap
# harmless.
SINCE_OVERLAP = timedelta(days=1)
_MGET_BATCH = 500


class GitHubSyncService:
    """Pulls GitHub code activity into code_weekly_stats once a day.

    Each run reads the pull requests changed since the last successful run,
    keeps a small record of each in Redis for 90 days, and recounts the last
    12 weeks from every record held, overwriting those weeks in Postgres.
    Older weeks are left as they are. The first run, with no last-success
    time, reads every pull request ever made and counts every week. Each run
    then rebuilds the per-account event sets (see GitHubEvents) for the same
    12 weeks, so ranges inside them can be counted to the day.

    Called from a controller with the session it opened; this service commits.
    """

    def __init__(
        self,
        logger,
        github_client,
        redis_client,
        code_weekly_stats_repository,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        """
        Args:
            logger: Logger instance.
            github_client: GitHubClient, or None where no GitHub App is
                configured.
            redis_client: Redis client with decoded responses.
            code_weekly_stats_repository: CodeWeeklyStatsRepository.
            now: Current time, timezone-aware; replaceable in tests.
        """
        self.logger = logger
        self.github_client = github_client
        self.redis_client = redis_client
        self.code_weekly_stats_repository = code_weekly_stats_repository
        self.events = GitHubEvents(redis_client)
        self.now = now

    @property
    def is_configured(self) -> bool:
        """Whether a GitHub App is configured in this environment."""
        return self.github_client is not None

    async def sync(self, session: AsyncSession) -> dict:
        """Run one sync and commit it.

        Postgres is written once, at the end, and the last-success time moves
        only after that commit; a run that fails part way leaves the counts as
        they were and the next run reads the same changes again.

        Args:
            session (AsyncSession): A session this call commits.

        Returns:
            dict: What the run did, for the job's log.

        Raises:
            RuntimeError: If no GitHub App is configured.
        """
        if not self.is_configured:
            raise RuntimeError("No GitHub App is configured in this environment.")

        started = self.now()
        since = self._since()
        backfill = since is None
        self.logger.info(
            "GitHub sync started: %s",
            "first run, reading every pull request"
            if backfill
            else f"reading changes since {since.isoformat()}",
        )

        repos = await asyncio.to_thread(self.github_client.list_repositories)
        self.logger.info("GitHub sync: %d repositories", len(repos))
        fetched: dict[str, PullRecord] = {}
        open_counts: dict[int, int] = {}
        for index, repo in enumerate(repos, start=1):
            pulls = await asyncio.to_thread(
                lambda: list(self.github_client.list_pulls(GITHUB_ORG, repo, since))
            )
            for pull in pulls:
                fetched[_record_key(repo, pull.number)] = pull_record(repo, pull)
            open_pulls = await asyncio.to_thread(
                lambda: list(
                    self.github_client.list_pulls(
                        GITHUB_ORG, repo, None, open_only=True
                    )
                )
            )
            for author, count in open_pull_counts(open_pulls).items():
                open_counts[author] = open_counts.get(author, 0) + count
            self.logger.info(
                "GitHub sync: [%d/%d] %s: %d pull requests read, %d open",
                index,
                len(repos),
                repo,
                len(pulls),
                len(open_pulls),
            )

        self._store_records(fetched, started)

        window = recent_weeks(started, RECOUNT_WEEKS)
        if backfill:
            records = list(fetched.values())
            weeks = window | {
                week_start(moment)
                for record in records
                for moment in _event_times(record)
            }
        else:
            records = list({**self._stored_records(), **fetched}.values())
            weeks = window
        rows = count_weeks(records, weeks)
        self.logger.info(
            "GitHub sync: counted %d pull requests into %d rows over %d weeks; writing",
            len(records),
            len(rows),
            len(weeks),
        )

        await self.code_weekly_stats_repository.replace_github_weeks(
            session, weeks, rows
        )
        await session.commit()

        event_accounts = self.events.rebuild(
            records, day_start(window_start(started.date()))
        )
        self._replace_open_counts(open_counts)
        self.redis_client.set(LAST_SUCCESS_KEY, started.isoformat())

        report = {
            "backfill": backfill,
            "repositories": len(repos),
            "pull_requests_read": len(fetched),
            "weeks_recounted": len(weeks),
            "rows_written": len(rows),
            "event_accounts": event_accounts,
        }
        self.logger.info("GitHub sync finished: %s", report)
        return report

    def _since(self) -> datetime | None:
        """Where this run reads changes from; None for a first run."""
        last = self.redis_client.get(LAST_SUCCESS_KEY)
        if not last:
            return None
        return datetime.fromisoformat(last) - SINCE_OVERLAP

    def _store_records(self, records: dict[str, PullRecord], now: datetime) -> None:
        """Keep records of pull requests that changed within the expiry window.

        Older ones, which only a backfill reads, cannot affect a recounted week
        and are not stored.
        """
        cutoff = now - PULL_RECORD_TTL
        pipe = self.redis_client.pipeline()
        for key, record in records.items():
            if _last_event(record) >= cutoff:
                pipe.set(key, record.model_dump_json(), ex=PULL_RECORD_TTL)
        pipe.execute()

    def _stored_records(self) -> dict[str, PullRecord]:
        """Every pull request record held in Redis, by key."""
        keys = list(self.redis_client.scan_iter(match=PULL_RECORD_PATTERN, count=1000))
        records: dict[str, PullRecord] = {}
        for i in range(0, len(keys), _MGET_BATCH):
            batch = keys[i : i + _MGET_BATCH]
            for key, value in zip(batch, self.redis_client.mget(batch)):
                # Expired between the scan and the read.
                if value is not None:
                    records[key] = PullRecord.model_validate_json(value)
        return records

    def _replace_open_counts(self, counts: dict[int, int]) -> None:
        """Replace the open pull request counts in one transaction."""
        pipe = self.redis_client.pipeline(transaction=True)
        pipe.delete(OPEN_PULLS_KEY)
        if counts:
            pipe.hset(OPEN_PULLS_KEY, mapping={str(k): v for k, v in counts.items()})
        pipe.execute()


def _record_key(repo: str, number: int) -> str:
    return PULL_RECORD_KEY.format(repo=repo, number=number)


def _event_times(record: PullRecord) -> list[datetime]:
    """Every moment at which a record adds to some count."""
    times = list(record.reviewers.values())
    if record.merged_at is not None:
        times.append(record.merged_at)
    elif record.closed_at is not None:
        times.append(record.closed_at)
    return times


def _last_event(record: PullRecord) -> datetime:
    """The latest moment a record counts, or its earliest possible for none."""
    times = _event_times(record)
    return max(times) if times else datetime.min.replace(tzinfo=timezone.utc)
