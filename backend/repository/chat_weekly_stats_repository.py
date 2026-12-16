from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entity.chat_weekly_stats_entity import ChatWeeklyStatsEntity

GOOGLE_CHAT_SOURCE = "google"
MICROSOFT_CHAT_SOURCE = "microsoft"
# Teams messages are not kept by chat; their rows carry this space.
NO_SPACE = ""


@dataclass(frozen=True)
class ChatWeekCounts:
    """One person's messages in one place for one week."""

    ldap: str
    space: str
    week_start: date
    messages: int = 0


class ChatWeeklyStatsRepository:
    """Database operations for chat_weekly_stats."""

    async def replace_weeks(
        self,
        session: AsyncSession,
        source: str,
        week_starts: set[date],
        rows: list[ChatWeekCounts],
    ) -> None:
        """Make the given weeks hold exactly these rows for one source.

        Every row of that source in those weeks is deleted first, so a person
        with no messages left in a week loses its row instead of keeping a
        stale one. Other sources are never touched. Rows with no messages are
        not stored.

        Args:
            session (AsyncSession): The active async database session.
            source (str): GOOGLE_CHAT_SOURCE or MICROSOFT_CHAT_SOURCE.
            week_starts (set[date]): The Mondays being recomputed.
            rows (list[ChatWeekCounts]): The new rows; each must fall in one
                of ``week_starts``.

        Raises:
            ValueError: If a row's week is not among ``week_starts``, which
                would leave it next to stale rows of a week not cleared.
        """
        outside = {row.week_start for row in rows} - week_starts
        if outside:
            raise ValueError(f"Rows for weeks not being replaced: {sorted(outside)}")
        if not week_starts:
            return
        await session.execute(
            delete(ChatWeeklyStatsEntity).where(
                ChatWeeklyStatsEntity.source == source,
                ChatWeeklyStatsEntity.week_start.in_(week_starts),
            )
        )
        new_rows = [
            {
                "source": source,
                "ldap": row.ldap,
                "space": row.space,
                "week_start": row.week_start,
                "messages": row.messages,
            }
            for row in rows
            if row.messages
        ]
        if new_rows:
            await session.execute(insert(ChatWeeklyStatsEntity), new_rows)

    async def latest_week(self, session: AsyncSession, source: str) -> date | None:
        """The last week a source has rows for.

        Args:
            session (AsyncSession): The active async database session.
            source (str): GOOGLE_CHAT_SOURCE or MICROSOFT_CHAT_SOURCE.

        Returns:
            date | None: Its Monday, or None before the source's first count.
        """
        result = await session.execute(
            select(func.max(ChatWeeklyStatsEntity.week_start)).where(
                ChatWeeklyStatsEntity.source == source
            )
        )
        return result.scalar()

    async def counts_by_ldap(
        self,
        session: AsyncSession,
        source: str,
        ldaps: list[str],
        first_week: date,
        last_week: date,
        spaces: list[str] | None = None,
    ) -> dict[str, dict[str, int]]:
        """One source's messages added up per ldap and space over a range of weeks.

        Args:
            session (AsyncSession): The active async database session.
            source (str): GOOGLE_CHAT_SOURCE or MICROSOFT_CHAT_SOURCE.
            ldaps (list[str]): Whose messages to add up, matched without
                regard to case.
            first_week (date): Monday of the first week, inclusive.
            last_week (date): Monday of the last week, inclusive.
            spaces (list[str] | None): Only these spaces, an empty list
                counting none; None for every space stored, including spaces
                a caller's default list may leave out.

        Returns:
            dict[str, dict[str, int]]: Per ldap as given, to its count per
            space (NO_SPACE for Teams), for those with any messages; the rest
            are absent.
        """
        by_lower: dict[str, list[str]] = {}
        for ldap in dict.fromkeys(ldaps):
            by_lower.setdefault(ldap.lower(), []).append(ldap)
        if not by_lower or spaces == []:
            return {}
        stats = ChatWeeklyStatsEntity
        query = (
            select(func.lower(stats.ldap), stats.space, func.sum(stats.messages))
            .where(
                stats.source == source,
                func.lower(stats.ldap).in_(by_lower),
                stats.week_start >= first_week,
                stats.week_start <= last_week,
            )
            .group_by(func.lower(stats.ldap), stats.space)
        )
        if spaces is not None:
            query = query.where(stats.space.in_(spaces))
        result = await session.execute(query)
        counts: dict[str, dict[str, int]] = {}
        for lower, space, messages in result.all():
            for ldap in by_lower[lower]:
                counts.setdefault(ldap, {})[space] = int(messages)
        return counts
