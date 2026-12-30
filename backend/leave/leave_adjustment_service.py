"""Hand-written ledger corrections."""

import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.leave_enums import (
    LEAVE_LEDGER_SUBJECT,
    LeaveEntryType,
    LeaveEvent,
    LeaveRegion,
)
from backend.dto.leave_adjustment_dto import LeaveAdjustmentResultDto
from backend.entity.leave_ledger_entity import LeaveLedgerEntity
from backend.leave.leave_accrual import NO_HOURS, format_hours
from backend.leave.leave_clock import business_today
from backend.leave.leave_policy import HOURS_PER_DAY
from backend.notification_management.event_recorder import record_event

# A guard against a mistyped figure, well inside what the ledger column holds.
# A real year's entitlement is at most a few hundred hours.
MAX_ADJUSTMENT_HOURS = Decimal("1000")


class LeaveAdjustmentService:
    """Adjusts one person's balance by hand, for a stated reason.

    Two jobs at launch, both the same entry type. The balance carried in from
    the previous year arrives as a positive correction dated 31 December; leave
    already taken this year arrives as negative hours, because a request cannot
    be dated in the past. Which one a row is lives in its note.

    Either way the person whose balance it is gets told, with the note and the
    balance it left them with.

    Corrections are deliberately outside the ledger's double-write index: an
    admin may legitimately book several for one person on one day. Nothing here
    dedupes, so a form that submits twice writes twice -- the balance returned
    is what an admin checks against.
    """

    def __init__(
        self,
        logger,
        leave_ledger_repository,
        users_repository,
        leave_request_service,
    ):
        """
        Args:
            logger: Structured logger.
            leave_ledger_repository (LeaveLedgerRepository): Ledger rows.
            users_repository (UsersRepository): Existence check for the target.
            leave_request_service (LeaveRequestService): Whose rules the target
                is under and what they hold.
        """
        self.logger = logger
        self.leave_ledger_repository = leave_ledger_repository
        self.users_repository = users_repository
        self.leave_request_service = leave_request_service

    async def adjust(
        self,
        session: AsyncSession,
        user_id: int,
        hours: Decimal,
        effective_date: datetime.date,
        note: str,
        author_user_id: int,
    ) -> LeaveAdjustmentResultDto:
        """Appends one correction and returns the balance it produced.

        Args:
            session: Active async session.
            user_id: Whose balance is being corrected.
            hours: Signed. Negative books leave taken before the system ran.
                Whole days in the United States.
            effective_date: The day it counts for, where they are. Not in the
                future, and in the United States in this year.
            note: Why. Required, since it is the only record of the reason.
            author_user_id: The admin doing it, recorded as ``created_by``.

        Returns:
            The row as written, plus the resulting balance.

        Raises:
            ValueError: The note is blank, the hours are zero, more than
                1000 either way or past two decimal places, or not whole days
                in the United States, the date is not allowed, or there is no
                such person. Each becomes a 400.
        """
        reason = note.strip()
        if not reason:
            raise ValueError("A leave adjustment needs a note saying why.")
        if hours == NO_HOURS:
            raise ValueError("A leave adjustment of zero hours changes nothing.")
        # Checked before the places: quantize raises on a number too large for
        # the decimal context, and the size is the more useful thing to say.
        if abs(hours) > MAX_ADJUSTMENT_HOURS:
            raise ValueError(
                f"{format_hours(hours)} hours is more than the "
                f"{MAX_ADJUSTMENT_HOURS} a single adjustment may move."
            )
        if hours != hours.quantize(NO_HOURS):
            raise ValueError(
                f"{hours} has more than two decimal places, which is all a "
                "balance keeps."
            )
        if await self.users_repository.get_user_by_user_id(session, user_id) is None:
            raise ValueError(f"No user with id {user_id}.")
        region, _ = await self.leave_request_service.held(session, user_id)
        today = business_today(region)
        if effective_date > today:
            raise ValueError(
                f"{effective_date} is in the future. A balance is the sum of "
                "every row, so hours dated ahead would count from now."
            )
        if region is LeaveRegion.US and effective_date.year != today.year:
            raise ValueError(
                f"United States leave is counted by year, so an adjustment "
                f"dated in {effective_date.year} would change nothing in {today.year}."
            )

        if region is LeaveRegion.US and hours % HOURS_PER_DAY != 0:
            raise ValueError("United States leave is adjusted in whole days only.")

        entry = LeaveLedgerEntity(
            user_id=user_id,
            entry_type=LeaveEntryType.MANUAL_ADJUSTMENT,
            hours=hours,
            effective_date=effective_date,
            note=reason,
            region=region,
            created_by=author_user_id,
        )
        await self.leave_ledger_repository.add_entries(session, [entry])

        # Read before the commit, so the notification and the row it reports
        # land together; the flushed row is already counted.
        _, balance = await self.leave_request_service.held(session, user_id)
        await record_event(
            session,
            subject_type=LEAVE_LEDGER_SUBJECT,
            subject_id=entry.leave_ledger_id,
            actor_id=author_user_id,
            event_type=LeaveEvent.BALANCE_ADJUSTED,
            details={
                "hours": format_hours(hours),
                "effectiveDate": effective_date.isoformat(),
                "note": reason,
                "balanceHours": format_hours(balance),
                "region": region.value,
            },
        )
        await session.commit()
        self.logger.info(
            "Leave balance adjusted by %s: user %s, %s hours on %s",
            author_user_id,
            user_id,
            format_hours(hours),
            effective_date,
        )
        return LeaveAdjustmentResultDto(
            user_id=user_id,
            hours=format_hours(hours),
            effective_date=effective_date,
            note=reason,
            balance_hours=format_hours(balance),
        )
