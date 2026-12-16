"""Weekly totals of chat messages, kept in Postgres.

Chat messages reach Redis as they are sent, so a count inside the activity
window is always read from Redis. These totals are only for the weeks before
the window (see ``backend.common.activity_window``), which a read that starts
there takes whole from here.

A source's first count writes every week from its first message stored up to
the window's oldest week. After that, each count writes from the week after
the oldest week the last count wrote up to the window's oldest week now: that
week leaves the window next Monday, so it is in the totals before any read
needs it, and a week left out by a missed count is written by the next. The
totals do not repeat the rest of what Redis serves. Weeks already before the
window keep what they were counted as; a message deleted or backfilled there
later is not reflected, as old weeks are not meant to be exact.

After counting, what Redis keeps of messages sent before the week the previous
count ended with is removed; the totals have had those since then. With a
count every week that leaves the window and the week before it. A message
whose details still hold its text is left until the text has been moved to
the chat message bucket.

A message counts once it is in its sender's created index and falls in the
week it was sent (UTC). Deleting a message moves it out of that index, so
deleted messages are not counted. Google Chat messages are counted per space,
every space stored, so a read can pick its spaces. Teams messages are not
stored per chat and are counted per person only.

The ldap is kept as it appears in the Redis key, so two keys whose ldaps
differ only in case give two rows rather than two counts for one row; reads
match ldaps without regard to case and add them up.
"""

import asyncio
import json
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.activity_window import day_end, day_start, week_of, window_start
from backend.common.constants import (
    CHAT_WEEKLY_LAST_COUNTED_WEEK_KEY,
    CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY,
    DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY,
    MICROSOFT_CHAT_MESSAGES_DETAILS_KEY,
    MICROSOFT_CHAT_MESSAGES_INDEX_KEY,
    MicrosoftChatMessagesChangeType,
)
from backend.repository.chat_weekly_stats_repository import (
    GOOGLE_CHAT_SOURCE,
    MICROSOFT_CHAT_SOURCE,
    NO_SPACE,
    ChatWeekCounts,
)

GOOGLE_INDEX_PATTERN = CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
    sender_ldap="*", space_id="*"
)
MICROSOFT_INDEX_PATTERN = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
    message_status=MicrosoftChatMessagesChangeType.CREATED.value, sender_ldap="*"
)
CHAT_SOURCES = (GOOGLE_CHAT_SOURCE, MICROSOFT_CHAT_SOURCE)
# Both indexes of every person, per source: what a trim goes through.
_TRIM_PATTERNS = {
    GOOGLE_CHAT_SOURCE: (
        GOOGLE_INDEX_PATTERN,
        DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(sender_ldap="*", space_id="*"),
    ),
    MICROSOFT_CHAT_SOURCE: (
        MICROSOFT_INDEX_PATTERN,
        MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.DELETED.value,
            sender_ldap="*",
        ),
    ),
}
# Indexes read per round trip.
_READ_BATCH = 200
# Messages removed per round trip.
_TRIM_BATCH = 500


def _google_index(key: str) -> tuple[str, str] | None:
    """(ldap, space) of a Google Chat created index, or None for another key."""
    parts = key.split(":")
    if len(parts) != 5 or not parts[3] or not parts[4]:
        return None
    return parts[3], parts[4]


def _microsoft_index(key: str) -> tuple[str, str] | None:
    """(ldap, NO_SPACE) of a Teams created index, or None for another key."""
    parts = key.split(":")
    if len(parts) != 4 or not parts[3]:
        return None
    return parts[3], NO_SPACE


class ChatWeeklyCounter:
    """Counts chat messages per source, person, space and week."""

    def __init__(
        self,
        logger,
        redis_client,
        chat_weekly_stats_repository,
        today: Callable[[], date] | None = None,
    ):
        """
        Args:
            logger: The logger instance for logging messages.
            redis_client: Redis client with decoded responses.
            chat_weekly_stats_repository: ChatWeeklyStatsRepository.
            today: Returns today's UTC date; for tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.chat_weekly_stats_repository = chat_weekly_stats_repository
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    def _last_counted_week(self, source: str) -> date | None:
        """The oldest window week the last count of a source wrote, if any."""
        last = self.redis_client.get(
            CHAT_WEEKLY_LAST_COUNTED_WEEK_KEY.format(source=source)
        )
        return date.fromisoformat(last) if last else None

    async def recount(
        self, session: AsyncSession, sources: tuple[str, ...] = CHAT_SOURCES
    ) -> dict:
        """Write each source's weeks from the one after the oldest window week
        its last count wrote up to the oldest window week now; on its first
        count, every week up to it. Without a record of the last count, the
        last week with rows stands in for it. Then trim Redis.

        Args:
            session (AsyncSession): A session this call commits.
            sources: Which sources to count.

        Returns:
            dict: Per source, how many weeks and rows were written, whether it
            was the first count, and how many messages were ``trimmed`` from
            Redis or ``kept_with_text`` there, for the job's log.
        """
        oldest = window_start(self.today())
        report = {}
        last_counted = {}
        for source in sources:
            latest = await self.chat_weekly_stats_repository.latest_week(
                session, source
            )
            # End the read before the Redis count so the connection does not
            # sit idle in a transaction.
            await session.commit()
            last_counted[source] = self._last_counted_week(source)
            start = None
            if latest is not None:
                done = last_counted[source] or latest
                start = min(done + timedelta(weeks=1), oldest)
            rows = await asyncio.to_thread(
                self.count_messages,
                source,
                None if start is None else day_start(start),
                day_end(oldest + timedelta(days=6)),
            )
            first = min([start or oldest, *(row.week_start for row in rows)])
            weeks = {
                first + timedelta(weeks=i)
                for i in range((oldest - first).days // 7 + 1)
            }
            await self.chat_weekly_stats_repository.replace_weeks(
                session, source, weeks, rows
            )
            await session.commit()
            self.redis_client.set(
                CHAT_WEEKLY_LAST_COUNTED_WEEK_KEY.format(source=source),
                oldest.isoformat(),
            )
            self.logger.info(
                "Chat weekly counts (%s): wrote %d rows over %d weeks from %s%s",
                source,
                len(rows),
                len(weeks),
                first,
                " (first run)" if latest is None else "",
            )
            report[source] = {
                "weeks": len(weeks),
                "rows": len(rows),
                "first_run": latest is None,
                "trimmed": 0,
                "kept_with_text": 0,
            }

        # After every source is counted, so a failure here leaves none out.
        for source, week in last_counted.items():
            if week is None:
                continue
            # Up to the week the previous count ended with, not this one: a
            # recount running at the same time may have read that record, and
            # counts from the week after it.
            before = day_start(min(week, oldest))
            trimmed, kept = await asyncio.to_thread(self.trim_messages, source, before)
            self.logger.info(
                "Chat messages sent before %s (%s): trimmed %d, kept %d with text",
                before.date(),
                source,
                trimmed,
                kept,
            )
            report[source].update(trimmed=trimmed, kept_with_text=kept)
        return report

    def count_messages(
        self,
        source: str,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[ChatWeekCounts]:
        """Messages per person, space and week of one source, from Redis.

        Args:
            source: GOOGLE_CHAT_SOURCE or MICROSOFT_CHAT_SOURCE.
            since: Count messages sent from this moment on; None for all.
            until: Count messages sent up to this moment; None for all.

        Returns:
            list[ChatWeekCounts]: One row per person, space and week with any
            message.
        """
        if source == GOOGLE_CHAT_SOURCE:
            pattern, parse = GOOGLE_INDEX_PATTERN, _google_index
        elif source == MICROSOFT_CHAT_SOURCE:
            pattern, parse = MICROSOFT_INDEX_PATTERN, _microsoft_index
        else:
            raise ValueError(f"Unknown chat source: {source}")

        indexes = []
        # SCAN may return a key more than once.
        for key in set(self.redis_client.scan_iter(match=pattern, count=1000)):
            parsed = parse(key)
            if parsed:
                indexes.append((key, *parsed))

        low = "-inf" if since is None else since.timestamp()
        high = "+inf" if until is None else until.timestamp()
        totals: dict[tuple[str, str, date], int] = {}
        for start in range(0, len(indexes), _READ_BATCH):
            batch = indexes[start : start + _READ_BATCH]
            pipe = self.redis_client.pipeline(transaction=False)
            for key, _, _ in batch:
                pipe.zrangebyscore(key, low, high, withscores=True)
            for (_, ldap, space), members in zip(batch, pipe.execute()):
                for _, score in members or []:
                    week = week_of(datetime.fromtimestamp(score, timezone.utc))
                    totals[(ldap, space, week)] = totals.get((ldap, space, week), 0) + 1
        return [
            ChatWeekCounts(ldap=ldap, space=space, week_start=week, messages=messages)
            for (ldap, space, week), messages in totals.items()
        ]

    def trim_messages(self, source: str, before: datetime) -> tuple[int, int]:
        """Remove what Redis keeps of a source's messages sent before a moment.

        Args:
            source: GOOGLE_CHAT_SOURCE or MICROSOFT_CHAT_SOURCE.
            before: Messages sent from this moment on stay.

        Returns:
            tuple[int, int]: How many messages were removed, and how many were
            left because their details still hold text.
        """
        parse = _google_index if source == GOOGLE_CHAT_SOURCE else _microsoft_index
        trimmed = kept = 0
        for pattern in _TRIM_PATTERNS[source]:
            for key in set(self.redis_client.scan_iter(match=pattern, count=1000)):
                parsed = parse(key)
                if not parsed:
                    continue
                old = self.redis_client.zrangebyscore(
                    key, "-inf", f"({before.timestamp()}"
                )
                for start in range(0, len(old), _TRIM_BATCH):
                    ids = old[start : start + _TRIM_BATCH]
                    removable = self._without_text(source, parsed[1], ids)
                    kept += len(ids) - len(removable)
                    trimmed += len(removable)
                    if not removable:
                        continue
                    # In one transaction: a deletion that finds the details
                    # expects the index entry too.
                    pipe = self.redis_client.pipeline()
                    pipe.zrem(key, *removable)
                    pipe.delete(*removable.values())
                    pipe.execute()
        return trimmed, kept

    def _without_text(self, source: str, space: str, ids: list[str]) -> dict[str, str]:
        """The messages whose details in Redis hold no text, if they have any:
        message ID to the key of the details."""
        keys = [
            f"spaces/{space}/messages/{message_id}"
            if source == GOOGLE_CHAT_SOURCE
            else MICROSOFT_CHAT_MESSAGES_DETAILS_KEY.format(message_id=message_id)
            for message_id in ids
        ]
        return {
            message_id: key
            for message_id, key, raw in zip(ids, keys, self.redis_client.mget(keys))
            if not (raw and json.loads(raw).get("text"))
        }
