"""The United States paid leave allowance: a fixed grant for one calendar year.

Unlike China's balance, which is one running total, every year here stands on
its own. A day off is charged to the year it falls in, so December can already
spend next January's days, and what a year has left at its end is gone.
"""

import datetime
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.leave_enums import LeaveRegion
from backend.entity.leave_request_entity import LeaveRequestEntity
from backend.leave.leave_policy import HOURS_PER_DAY
from backend.leave.leave_workdays import format_days, hours_by_day

# Six working days.
ANNUAL_GRANT_HOURS = Decimal("48.00")

NO_HOURS = Decimal("0.00")


@dataclass(frozen=True)
class AllowanceYear:
    """One person's allowance for one year, in hours.

    ``remaining`` already excludes ``used``; it does not exclude ``pending``.
    """

    remaining: Decimal
    pending: Decimal
    used: Decimal

    @property
    def available(self) -> Decimal:
        """What a new request may still spend."""
        return self.remaining - self.pending


class AnnualAllowance:
    """Reads an allowance year, and judges a request against it."""

    def __init__(
        self,
        leave_ledger_repository,
        leave_request_repository,
        leave_holiday_repository,
    ):
        """
        Args:
            leave_ledger_repository (LeaveLedgerRepository): Grants and days
                taken.
            leave_request_repository (LeaveRequestRepository): Requests still
                waiting.
            leave_holiday_repository (LeaveHolidayRepository): Splits a waiting
                request that crosses New Year.
        """
        self._ledger = leave_ledger_repository
        self._requests = leave_request_repository
        self._holidays = leave_holiday_repository

    async def year(
        self,
        session: AsyncSession,
        user_id: int,
        year: int,
        *,
        assume_grant: bool = True,
    ) -> AllowanceYear:
        """Where somebody stands in one year.

        Args:
            session: Active async session.
            user_id: Whose allowance.
            year: Which calendar year.
            assume_grant: Count the full grant when it is not on the ledger
                yet, which is how next year's days are spent in December. False
                for somebody who will not be granted one.

        Returns:
            The year's figures.
        """
        ledger = await self._ledger.allowance_year(session, user_id, year)
        granted = ledger.granted
        if granted is None:
            granted = ANNUAL_GRANT_HOURS if assume_grant else NO_HOURS
        pending = NO_HOURS
        for request in await self._requests.list_pending_paid(
            session, user_id, LeaveRegion.US
        ):
            by_year = await self.hours_by_year(session, request)
            pending += by_year.get(year, NO_HOURS)
        return AllowanceYear(
            remaining=granted + ledger.other,
            pending=pending,
            used=ledger.used,
        )

    async def hours_by_year(
        self, session: AsyncSession, request: LeaveRequestEntity
    ) -> dict[int, Decimal]:
        """A request's hours, split by the year each day falls in.

        Args:
            session: Active async session.
            request: The request.

        Returns:
            Hours by year. Years it takes nothing from are absent.
        """
        first, last = request.start_date.year, request.end_date.year
        if first == last:
            return {first: request.hours}
        holidays: set[datetime.date] = set()
        for year in range(first, last + 1):
            rows = await self._holidays.list_by_year(session, request.region, year)
            holidays.update(row.date for row in rows)
        return _sum_by_year(
            hours_by_day(
                request.type,
                request.start_date,
                request.end_date,
                request.start_time,
                request.end_time,
                frozenset(holidays),
                request.region,
            )
        )

    async def shortfall(
        self,
        session: AsyncSession,
        user_id: int,
        days: list[tuple[datetime.date, Decimal]],
        *,
        count_pending: bool,
    ) -> str | None:
        """Why a request does not fit, or None when it does.

        Args:
            session: Active async session.
            user_id: Whose allowance.
            days: The request's days and what each is worth.
            count_pending: Whether hours held by waiting requests are spoken
                for. True when filing; False when approving, where the request
                being judged is itself one of them.

        Returns:
            A sentence naming the first year that falls short.
        """
        for year, needed in sorted(_sum_by_year(days).items()):
            standing = await self.year(session, user_id, year)
            left = standing.available if count_pending else standing.remaining
            if needed > left:
                verb = "is" if left == HOURS_PER_DAY else "are"
                rest = (
                    f"only {format_days(left)} {verb} left"
                    if left > NO_HOURS
                    else "none is left"
                )
                held = (
                    ", counting requests waiting for a decision"
                    if count_pending and standing.pending
                    else ""
                )
                return (
                    f"This needs {format_days(needed)} of paid leave in {year}, "
                    f"but {rest}{held}."
                )
        return None


def _sum_by_year(days: list[tuple[datetime.date, Decimal]]) -> dict[int, Decimal]:
    totals: dict[int, Decimal] = defaultdict(lambda: NO_HOURS)
    for day, hours in days:
        totals[day.year] += hours
    return dict(totals)
