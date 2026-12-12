from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, exists, func, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entity.meeting_weekly_stats_entity import MeetingWeeklyStatsEntity

# Rows per upsert statement: five parameters each, well under the 32767 a
# statement may carry.
_UPSERT_ROWS = 1000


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

    async def keep_larger(
        self, session: AsyncSession, rows: list[MeetingWeekCounts]
    ) -> None:
        """Store rows without ever lowering a stored count.

        A row new to its person, calendar and week is inserted. Where one is
        stored, the row with more time is kept whole, so counting again from
        fewer meetings than before leaves the row as it was, and time and
        meetings always come from the same count. Rows with no meeting are
        not stored.

        Args:
            session (AsyncSession): The active async database session.
            rows (list[MeetingWeekCounts]): The counts to store.
        """
        values = [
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
        if not values:
            return
        stats = MeetingWeeklyStatsEntity
        for start in range(0, len(values), _UPSERT_ROWS):
            statement = upsert(stats).values(values[start : start + _UPSERT_ROWS])
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[stats.ldap, stats.calendar_id, stats.week_start],
                    set_={
                        "seconds": statement.excluded.seconds,
                        "meetings": statement.excluded.meetings,
                    },
                    where=statement.excluded.seconds > stats.seconds,
                )
            )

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

    async def held_weeks(
        self, session: AsyncSession, before: date
    ) -> set[tuple[str, str, date]]:
        """Which person, calendar and week rows are stored before a day.

        Args:
            session (AsyncSession): The active async database session.
            before (date): Only weeks starting before this day.

        Returns:
            set[tuple[str, str, date]]: ``(ldap, calendar_id, week_start)``
            of every such row, ldap as stored.
        """
        stats = MeetingWeeklyStatsEntity
        result = await session.execute(
            select(stats.ldap, stats.calendar_id, stats.week_start).where(
                stats.week_start < before
            )
        )
        return {tuple(row) for row in result.all()}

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
