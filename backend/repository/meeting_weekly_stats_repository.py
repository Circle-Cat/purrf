from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, exists, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entity.meeting_weekly_stats_entity import MeetingWeeklyStatsEntity


@dataclass(frozen=True)
class MeetingWeekCounts:
    """One person's meeting time on one calendar for one week."""

    ldap: str
    calendar_id: str
    week_start: date
    seconds: int = 0
    meetings: int = 0


@dataclass(frozen=True)
class MeetingTotals:
    """Meeting time added up over a range of weeks."""

    seconds: int = 0
    meetings: int = 0


class MeetingWeeklyStatsRepository:
    """Database operations for meeting_weekly_stats."""

    async def replace_weeks(
        self,
        session: AsyncSession,
        week_starts: set[date],
        rows: list[MeetingWeekCounts],
    ) -> None:
        """Make the given weeks hold exactly these rows.

        Every row in those weeks is deleted first, so a person who no longer
        has a meeting in a week loses its row instead of keeping a stale one.
        Rows with no meeting are not stored.

        Args:
            session (AsyncSession): The active async database session.
            week_starts (set[date]): The Mondays being recomputed.
            rows (list[MeetingWeekCounts]): The new rows; each must fall in
                one of ``week_starts``.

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
            delete(MeetingWeeklyStatsEntity).where(
                MeetingWeeklyStatsEntity.week_start.in_(week_starts)
            )
        )
        new_rows = [
            {
                "ldap": row.ldap,
                "calendar_id": row.calendar_id,
                "week_start": row.week_start,
                "seconds": row.seconds,
                "meetings": row.meetings,
            }
            for row in rows
            if row.meetings
        ]
        if new_rows:
            await session.execute(insert(MeetingWeeklyStatsEntity), new_rows)

    async def has_rows(self, session: AsyncSession) -> bool:
        """Whether any week has been written yet.

        Args:
            session (AsyncSession): The active async database session.

        Returns:
            bool: True once any row exists.
        """
        result = await session.execute(
            select(exists().select_from(MeetingWeeklyStatsEntity))
        )
        return bool(result.scalar())

    async def totals_by_ldap(
        self,
        session: AsyncSession,
        ldaps: list[str],
        first_week: date,
        last_week: date,
        calendar_ids: list[str] | None = None,
    ) -> dict[str, MeetingTotals]:
        """Meeting time added up per ldap over a range of weeks.

        Args:
            session (AsyncSession): The active async database session.
            ldaps (list[str]): Whose meetings to add up, matched without
                regard to case.
            first_week (date): Monday of the first week, inclusive.
            last_week (date): Monday of the last week, inclusive.
            calendar_ids (list[str] | None): Only these calendars, with
                ``personal`` for members' own; None for all.

        Returns:
            dict[str, MeetingTotals]: Per ldap as given, for those with any
            meetings; the rest are absent.
        """
        by_lower: dict[str, list[str]] = {}
        for ldap in dict.fromkeys(ldaps):
            by_lower.setdefault(ldap.lower(), []).append(ldap)
        if not by_lower:
            return {}
        stats = MeetingWeeklyStatsEntity
        query = (
            select(
                func.lower(stats.ldap),
                func.sum(stats.seconds),
                func.sum(stats.meetings),
            )
            .where(
                func.lower(stats.ldap).in_(by_lower),
                stats.week_start >= first_week,
                stats.week_start <= last_week,
            )
            .group_by(func.lower(stats.ldap))
        )
        if calendar_ids is not None:
            query = query.where(stats.calendar_id.in_(calendar_ids))
        result = await session.execute(query)
        totals = {}
        for lower, seconds, meetings in result.all():
            for ldap in by_lower[lower]:
                totals[ldap] = MeetingTotals(int(seconds), int(meetings))
        return totals
