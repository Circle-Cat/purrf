"""Submitting, withdrawing and deciding leave and exchange requests.

Three checks refuse a submission outright, and each exists because what it
prevents is silent. Leave dated in the past would rewrite the ledger behind a
year the annual close has already settled. A day already claimed by another
request would be deducted twice, and by the time anybody noticed both
deductions would be ledger rows that cannot be edited. A year with no company
holidays entered would have its hours computed against an empty calendar and
quietly come out too high.

Nothing reaches the ledger until somebody decides. The ledger records facts, and
a request nobody has decided is not one yet -- which is also why a pending
request's hours are held back from the balance separately.

Approval is the end of the line. There is no cancelling an approved request:
somebody who does not take leave they had approved has spent the hours, and
putting them back is an admin adjustment carrying a note.

Deciding and withdrawing run through the shared approval flow (see
leave_request_handler): the approval record says who decided, when and why,
and the request's own status says where it is.
"""

import datetime
import json
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.constants import ldap_from_email_rows
from backend.common.exceptions import ConflictError
from backend.common.leave_enums import (
    LEAVE_APPROVAL,
    LEAVE_REQUEST_SUBJECT,
    LeaveEntryType,
    LeaveEvent,
    LeaveRegion,
    LeaveRequestStatus,
    LeaveRequestType,
)
from backend.common.name_utils import user_display_name
from backend.common.permissions import AZURE_MANAGER_GRANT_SOURCE, Permission
from backend.dto.leave_request_dto import (
    LeaveDayNotCountedDto,
    LeaveRequestDto,
    LeaveRequestPreviewDto,
)
from backend.entity.leave_ledger_entity import LeaveLedgerEntity
from backend.entity.leave_request_entity import LeaveRequestEntity
from backend.leave.employment_profile import REGION_BY_PLAN, plan_of
from backend.leave.leave_clock import business_today
from backend.leave.leave_participants import resolve_names_and_ldaps
from backend.leave.leave_policy import HOURS_PER_DAY, REGION_RULES
from backend.leave.leave_workdays import (
    days_not_counted,
    hours_by_day,
    request_hours,
    required_notice_workdays,
    workdays_before,
)
from backend.notification_management.event_recorder import record_event

LEAVE_EMPLOYMENT_KEY = "leave:employment"

NO_HOURS = Decimal("0.00")

# "Over three days, talk to your manager" -- so three days exactly does not need
# one. Measured in hours, through the same working-day count as a deduction.
SICK_AUTO_APPROVE_HOURS = Decimal("24.00")

# Leave that spends nothing, so approving it writes nothing to the ledger.
WITHOUT_BALANCE = frozenset({LeaveRequestType.SICK, LeaveRequestType.UNPAID})


def _separate_part_days(
    date: datetime.date,
    start_time: datetime.time | None,
    end_time: datetime.time | None,
    other: LeaveRequestEntity,
) -> bool:
    """Whether a new part day and an existing request share a date but not a
    minute, which is the one way two requests may touch the same day.

    A morning and an afternoon off are two requests that do not overlap. A
    whole day overlaps every part day on its date, and anything spanning
    several days is whole days.

    Args:
        date: The new request's day (its only day, if it carries times).
        start_time: The new request's start, None for whole days.
        end_time: The new request's end, None for whole days.
        other: A live request already on file whose days touch the new one.

    Returns:
        True when both are part days on that same date and their times do not
        intersect.
    """
    if start_time is None or end_time is None:
        return False
    if other.start_time is None or other.end_time is None:
        return False
    if not (other.start_date == other.end_date == date):
        return False
    return end_time <= other.start_time or other.end_time <= start_time


def _describe_clash(other: LeaveRequestEntity) -> str:
    """How a refusal names a request it clashed with.

    A part day is named by its times, so somebody refused an afternoon can see
    it is those minutes that are taken and not the whole date.
    """
    if other.start_time is not None and other.end_time is not None:
        return (
            f"#{other.leave_request_id} ({other.start_time:%H:%M} to "
            f"{other.end_time:%H:%M} on {other.start_date})"
        )
    return f"#{other.leave_request_id} ({other.start_date} to {other.end_date})"


def _balance_delta(request_type: LeaveRequestType, hours: Decimal) -> Decimal:
    """What approving a request of this type does to a balance.

    An exchange credits the hours, paid leave spends them, and sick and unpaid
    leave move the balance not at all. The ledger row an approval writes and the figure an
    approver is shown both come from here, so the screen cannot promise one
    thing and the ledger record another.

    Args:
        request_type: Which kind of request.
        hours: The hours it covers, always positive.

    Returns:
        The signed change, zero for sick and unpaid leave.
    """
    if request_type in WITHOUT_BALANCE:
        return NO_HOURS
    if request_type is LeaveRequestType.EXCHANGE:
        return hours
    return -hours


@dataclass(frozen=True)
class LeaveStanding:
    """Whether leave applies to somebody, and what they can spend.

    Every figure is None when it does not apply. Zero is a real balance and
    would be read as one.
    """

    is_covered: bool
    region: LeaveRegion
    available: Decimal | None
    pending: Decimal | None
    used: Decimal | None
    # Who a request filed now would go to, or why nobody would. Both None for
    # somebody the feature does not apply to.
    approver: "LeaveApprover | None" = None
    approver_problem: str | None = None


@dataclass(frozen=True)
class LeaveApprover:
    """The account a request filed now would wait on."""

    user_id: int
    name: str | None
    ldap: str


async def load_calendar_rows(
    session: AsyncSession,
    leave_holiday_repository,
    region: LeaveRegion,
    today: datetime.date,
    start_date: datetime.date,
    end_date: datetime.date,
) -> list:
    """The holiday rows covering a request and its notice window.

    The read and the "has this year been entered" rule behind
    :func:`load_calendar`, for a caller that needs the rows themselves -- the
    preview names each holiday it skips. One rule, so the preview refuses
    exactly what filing refuses.

    Args:
        session: Active async session.
        leave_holiday_repository (LeaveHolidayRepository): The calendar.
        region: Whose holidays.
        today: The business day the request is judged on.
        start_date: First day of the leave.
        end_date: Last day of the leave.

    Returns:
        list[LeaveHolidayEntity]: Every holiday in those years.

    Raises:
        ValueError: A year the request covers has no holidays entered.
    """
    rows = []
    for year in range(min(today.year, start_date.year), end_date.year + 1):
        year_rows = await leave_holiday_repository.list_by_year(session, region, year)
        if not year_rows and start_date.year <= year <= end_date.year:
            raise ValueError(
                f"The company holidays for {year} have not been entered "
                "yet, so leave in that year cannot be worked out."
            )
        rows.extend(year_rows)
    return rows


async def load_calendar(
    session: AsyncSession,
    leave_holiday_repository,
    region: LeaveRegion,
    today: datetime.date,
    start_date: datetime.date,
    end_date: datetime.date,
) -> tuple[frozenset[datetime.date], frozenset[datetime.date]]:
    """Company holidays covering a request and its notice window.

    Every year the request itself touches must be entered. Without it the
    hours would be computed against a year with no holidays in it and
    quietly come out too high.

    The notice window can reach back into an earlier year -- asking in
    December for leave in January -- and that year is not required to be
    entered. A missing calendar there makes the notice count generous
    rather than wrong, which is the harmless direction.

    Args:
        session: Active async session.
        leave_holiday_repository (LeaveHolidayRepository): The calendar.
        region: Whose holidays.
        today: The business day the request is judged on.
        start_date: First day of the leave.
        end_date: Last day of the leave.

    Returns:
        All the holiday dates, and the subset that may be exchanged.

    Raises:
        ValueError: A year the request covers has no holidays entered.
    """
    rows = await load_calendar_rows(
        session, leave_holiday_repository, region, today, start_date, end_date
    )
    return (
        frozenset(row.date for row in rows),
        frozenset(row.date for row in rows if row.is_exchangeable),
    )


def unexchangeable_days(
    start_date: datetime.date,
    end_date: datetime.date,
    exchangeable: frozenset[datetime.date],
) -> list[datetime.date]:
    """The days of an exchange's range that cannot be exchanged.

    Args:
        start_date: First day of the exchange.
        end_date: Last day of the exchange.
        exchangeable: The holidays that may be exchanged, from load_calendar.

    Returns:
        Those days in order; empty when every day qualifies.
    """
    days = []
    day = start_date
    while day <= end_date:
        if day not in exchangeable:
            days.append(day)
        day += datetime.timedelta(days=1)
    return days


def ledger_entries_for(
    request: LeaveRequestEntity,
    holidays: frozenset[datetime.date],
    *,
    created_by: int | None,
) -> list[LeaveLedgerEntity]:
    """The rows approving a request writes: one per day it takes hours from.

    Each row is dated on its own day and points back at the request, so a
    request spanning New Year counts in the year each day falls in, and the
    days a changed calendar touches can be found. Readers that list the ledger
    merge them back into one line per request.

    Sick and unpaid leave deduct nothing, so they produce no rows at all -- not
    even zero ones, which would only be rows readers have to learn to ignore.

    Args:
        request: The request being approved.
        holidays: Company holidays covering its days. Approval checks the total
            against the stored hours with these same holidays first.
        created_by: Who approved it.

    Returns:
        The rows to write, in date order. Empty for sick and
        unpaid leave.

    Raises:
        ValueError: The days do not add up to the hours on the request, which
            would mean the calendar changed after approval checked it.
    """
    if request.type in WITHOUT_BALANCE:
        return []

    days = hours_by_day(
        request.type,
        request.start_date,
        request.end_date,
        request.start_time,
        request.end_time,
        holidays,
        request.region,
    )
    total = sum((hours for _, hours in days), NO_HOURS)
    if total != request.hours:
        raise ValueError(
            f"Request {request.leave_request_id} is for {request.hours:.2f} "
            f"hours, but its days come to {total:.2f}."
        )

    entry_type = (
        LeaveEntryType.EXCHANGE_CREDIT
        if request.type is LeaveRequestType.EXCHANGE
        else LeaveEntryType.LEAVE_DEDUCTION
    )
    return [
        LeaveLedgerEntity(
            user_id=request.user_id,
            entry_type=entry_type,
            hours=_balance_delta(request.type, hours),
            effective_date=day,
            source_request_id=request.leave_request_id,
            region=request.region,
            created_by=created_by,
        )
        for day, hours in days
    ]


def _may_overdraw(region: LeaveRegion, request_type: LeaveRequestType) -> bool:
    """Whether a request can be granted beyond the balance, and so marked."""
    return region is LeaveRegion.CN and request_type is LeaveRequestType.PAID


async def overdraft_now(
    session: AsyncSession,
    leave_ledger_repository,
    leave_request_repository,
    request: LeaveRequestEntity,
) -> bool:
    """Whether a waiting paid request is an overdraft against the balance as
    it stands now.

    The mark filed with a request goes stale: an admin adjustment, the weekly
    grant, or another request withdrawn or turned down all move what is left.
    This is the same test as at filing -- the balance less every paid hour
    still waiting, this request's included, must not go below zero -- run
    again for an approver who is looking at it today.

    Args:
        session: Active async session.
        leave_ledger_repository (LeaveLedgerRepository): The balance.
        leave_request_repository (LeaveRequestRepository): The hours held by
            waiting requests.
        request: A request still waiting.

    Returns:
        True when the balance does not cover it. Always False for leave that
        spends nothing, and in the United States, where a request the allowance
        does not cover is refused instead.
    """
    if not _may_overdraw(request.region, request.type):
        return False
    balance = await leave_ledger_repository.balance(session, request.user_id)
    held = await leave_request_repository.sum_pending_paid_hours(
        session, request.user_id
    )
    return balance - held < NO_HOURS


class LeaveRequestService:
    """The request lifecycle."""

    def __init__(
        self,
        logger,
        leave_request_repository,
        leave_ledger_repository,
        leave_holiday_repository,
        user_emails_repository,
        users_repository,
        redis_client,
        retry_utils,
        participant_resolver,
        approval_service,
        ldap_service,
        user_permissions_repository,
        annual_allowance,
    ):
        """
        Args:
            logger: Structured logger.
            leave_request_repository (LeaveRequestRepository): Requests.
            leave_ledger_repository (LeaveLedgerRepository): Ledger rows.
            leave_holiday_repository (LeaveHolidayRepository): The calendar.
            user_emails_repository (UserEmailsRepository): Finds the requester's
                corporate address, which is how their Azure profile is keyed.
            users_repository (UsersRepository): Names for an approver's queue.
            redis_client: Holds the cached employment profiles.
            retry_utils: Transient-failure retry wrapper.
            participant_resolver (LeaveParticipantResolver): Turns the manager's
                ldap into the account that will approve.
            approval_service (ApprovalService): Runs deciding and withdrawing,
                through the ``leave_approval`` handler.
            ldap_service (LdapService): The Azure directory, which tells an
                account's ldap from another company address it holds.
            user_permissions_repository (UserPermissionsRepository): Gives the
                approver LEAVE_APPROVE when a filing reaches them first.
            annual_allowance (AnnualAllowance): What somebody in the United
                States has left in a year.
        """
        self.logger = logger
        self.leave_request_repository = leave_request_repository
        self.leave_ledger_repository = leave_ledger_repository
        self.leave_holiday_repository = leave_holiday_repository
        self.user_emails_repository = user_emails_repository
        self.users_repository = users_repository
        self.redis_client = redis_client
        self.retry_utils = retry_utils
        self.participant_resolver = participant_resolver
        self.approval_service = approval_service
        self.ldap_service = ldap_service
        self.user_permissions_repository = user_permissions_repository
        self.annual_allowance = annual_allowance

    async def submit(
        self,
        session: AsyncSession,
        user_id: int,
        request_type: LeaveRequestType,
        start_date: datetime.date,
        end_date: datetime.date,
        start_time: datetime.time | None,
        end_time: datetime.time | None,
        reason: str | None,
    ) -> LeaveRequestDto:
        """Files one request, or refuses it with a reason.

        Args:
            session: Active async session, committed once at the end.
            user_id: Who is asking.
            request_type: Which kind of request.
            start_date: First day.
            end_date: Last day, equal to the first for a single day.
            start_time: Only for a single day of leave.
            end_time: As above.
            reason: Free text, optional.

        Returns:
            The stored request. Sick leave of three days or less comes back
            already approved, with no approval behind it: nobody decided it,
            so ``decided_by`` is empty. The employee and their manager are both told.

        Raises:
            ValueError: Any of the refusals. Each message says what to do
                about it, since every one of them is something a person has to
                fix rather than retry.
        """
        profile = await self._profile(session, user_id)
        region = REGION_BY_PLAN[plan_of(profile)]
        today = business_today(region)
        self._check_dates(today, start_date, end_date)
        self._check_type(region, request_type, start_time, end_time)

        approver_user_id, _ = await self._approver(session, profile)
        holidays, exchangeable, hours, _ = await self._hours_for(
            session,
            region,
            today,
            request_type,
            start_date,
            end_date,
            start_time,
            end_time,
        )

        await self.leave_request_repository.lock_filing(session, user_id)
        nearby = await self.leave_request_repository.list_overlapping(
            session, user_id, start_date, end_date
        )
        clashes = [
            other
            for other in nearby
            if not _separate_part_days(start_date, start_time, end_time, other)
        ]
        if clashes:
            named = ", ".join(_describe_clash(clash) for clash in clashes)
            raise ValueError(f"These days are already covered by {named}.")
        taken_that_day = sum((other.hours for other in nearby), NO_HOURS)
        if nearby and taken_that_day + hours > HOURS_PER_DAY:
            raise ValueError(
                f"{start_date} already has {taken_that_day:.2f} hours of leave, "
                f"so {hours:.2f} more would be longer than a working day of "
                f"{HOURS_PER_DAY} hours."
            )

        if request_type is LeaveRequestType.EXCHANGE:
            self._check_exchangeable(start_date, end_date, exchangeable)
        await self._check_allowance(
            session,
            user_id,
            region,
            request_type,
            hours_by_day(
                request_type,
                start_date,
                end_date,
                start_time,
                end_time,
                holidays,
                region,
            ),
        )

        notice_given = workdays_before(today, start_date, holidays, region)
        notice_needed = required_notice_workdays(hours)
        is_late_notice = self._notice(request_type, notice_given, notice_needed)

        request = LeaveRequestEntity(
            user_id=user_id,
            type=request_type,
            region=region,
            start_date=start_date,
            end_date=end_date,
            start_time=start_time,
            end_time=end_time,
            hours=hours,
            status=LeaveRequestStatus.PENDING,
            approver_user_id=approver_user_id,
            reason=reason,
            is_overdraft=await self._is_overdraft(
                session, user_id, region, request_type, hours
            ),
            is_late_notice=is_late_notice,
        )

        auto_approved = (
            request_type is LeaveRequestType.SICK and hours <= SICK_AUTO_APPROVE_HOURS
        )
        if auto_approved:
            # Approved on submission, and the approver is still recorded: what
            # is automatic is the decision, not who it belonged to. It never
            # goes to the approver for a decision, so there is no approval
            # behind it and nobody is named as having decided it; the approver
            # and the employee are only told.
            request.status = LeaveRequestStatus.APPROVED

        stored = await self.leave_request_repository.add(session, request)
        await self._ensure_can_approve(session, approver_user_id)
        # Before anything commits: a failed calendar read then stores nothing,
        # rather than storing the request and answering with an error.
        breakdowns = await self._day_breakdowns(session, [stored])
        approval = None
        if auto_approved:
            await self._record_auto_approval(session, stored)
            await session.commit()
        else:
            # Commits the request with its approval.
            approval = await self.approval_service.raise_request(
                session,
                action=LEAVE_APPROVAL,
                raised_by=user_id,
                target_id=str(stored.leave_request_id),
                payload=None,
                reason=None,
                reviewer_id=None,
            )
        self.logger.info(
            "Leave request %s: user %s, %s, %s to %s, %s hours, %s.",
            stored.leave_request_id,
            user_id,
            request_type.value,
            start_date,
            end_date,
            hours,
            stored.status.value,
        )
        return self._read_model(stored, approval, breakdowns)

    async def preview(
        self,
        session: AsyncSession,
        user_id: int,
        request_type: LeaveRequestType,
        start_date: datetime.date,
        end_date: datetime.date,
        start_time: datetime.time | None,
        end_time: datetime.time | None,
    ) -> LeaveRequestPreviewDto:
        """What a request would come to, without filing it.

        Runs the checks submitting makes on the dates themselves, with the
        same messages, then works out the hours and the days off the range
        skips. Nothing is stored and nobody is told. In the United States it
        also checks the year's allowance. Their manager and their other requests
        are left to submitting.

        Args:
            session: Active async session; only read from.
            user_id: Who is asking, which decides the rules that apply.
            request_type: Which kind of request.
            start_date: First day.
            end_date: Last day.
            start_time: Only for a single day of leave.
            end_time: As above.

        Returns:
            The hours, the working days counted, the days not counted, and
            whether filing today would be marked short notice.

        Raises:
            ValueError: The dates cannot be filed, for the same reasons and
                with the same messages as submitting; or the leave system
                does not cover this person.
        """
        region = REGION_BY_PLAN[plan_of(await self._profile(session, user_id))]
        today = business_today(region)
        self._check_dates(today, start_date, end_date)
        self._check_type(region, request_type, start_time, end_time)
        holidays, exchangeable, hours, names = await self._hours_for(
            session,
            region,
            today,
            request_type,
            start_date,
            end_date,
            start_time,
            end_time,
        )
        if request_type is LeaveRequestType.EXCHANGE:
            self._check_exchangeable(start_date, end_date, exchangeable)
        notice_needed = required_notice_workdays(hours)
        is_late_notice = self._notice(
            request_type,
            workdays_before(today, start_date, holidays, region),
            notice_needed,
        )

        counted = hours_by_day(
            request_type, start_date, end_date, start_time, end_time, holidays, region
        )
        await self._check_allowance(session, user_id, region, request_type, counted)
        skipped = days_not_counted(
            request_type, start_date, end_date, start_time, end_time, holidays, region
        )
        return LeaveRequestPreviewDto(
            hours=f"{hours:.2f}",
            workdays=len(counted),
            is_late_notice=is_late_notice,
            required_notice_workdays=(
                None if request_type is LeaveRequestType.SICK else notice_needed
            ),
            days_not_counted=[
                LeaveDayNotCountedDto(date=day, holiday_name=names.get(day))
                for day in skipped
            ],
        )

    @staticmethod
    def _check_dates(
        today: datetime.date, start_date: datetime.date, end_date: datetime.date
    ) -> None:
        """Refuses a range that starts in the past or runs backwards.

        Raises:
            ValueError: Either of those, saying which.
        """
        if start_date < today:
            raise ValueError(
                f"Leave cannot start on {start_date}, which has passed. The "
                "ledger is a history, so it is never written backwards."
            )
        if end_date < start_date:
            raise ValueError(f"{end_date} is before {start_date}.")

    @staticmethod
    def _check_type(
        region: LeaveRegion,
        request_type: LeaveRequestType,
        start_time: datetime.time | None,
        end_time: datetime.time | None,
    ) -> None:
        """Refuses a kind of request the region does not have, or a part day
        where leave is taken in whole days.

        Raises:
            ValueError: Either of those, saying which.
        """
        rules = REGION_RULES[region]
        if request_type not in rules.request_types:
            name = (
                "Holiday exchange"
                if request_type is LeaveRequestType.EXCHANGE
                else f"{request_type.value.capitalize()} leave"
            )
            raise ValueError(
                f"{name} is not available in the United States. Ask for paid or "
                "unpaid leave instead."
            )
        if rules.whole_days_only and (start_time is not None or end_time is not None):
            raise ValueError("Leave in the United States is taken in whole days.")

    async def _check_allowance(
        self,
        session: AsyncSession,
        user_id: int,
        region: LeaveRegion,
        request_type: LeaveRequestType,
        days: list[tuple[datetime.date, Decimal]],
    ) -> None:
        """Refuses paid leave in the United States beyond a year's allowance.

        Raises:
            ValueError: Naming the year that falls short.
        """
        if region is not LeaveRegion.US or request_type is not LeaveRequestType.PAID:
            return
        problem = await self.annual_allowance.shortfall(
            session, user_id, days, count_pending=True
        )
        if problem:
            raise ValueError(f"{problem} Ask for unpaid leave instead.")

    async def _hours_for(
        self,
        session: AsyncSession,
        region: LeaveRegion,
        today: datetime.date,
        request_type: LeaveRequestType,
        start_date: datetime.date,
        end_date: datetime.date,
        start_time: datetime.time | None,
        end_time: datetime.time | None,
    ):
        """The calendar a request is worked out against, and its hours.

        The calendar is read once; the holiday names come from the same read,
        for the preview to say which holidays a range skips.

        Returns:
            ``(holidays, exchangeable, hours, names)``, ``names`` being each
            holiday's name by date.

        Raises:
            ValueError: A year it covers has no calendar, the times have no
                reading, or every day in it is already time off.
        """
        rows = await load_calendar_rows(
            session,
            self.leave_holiday_repository,
            region,
            today,
            start_date,
            end_date,
        )
        holidays = frozenset(row.date for row in rows)
        exchangeable = frozenset(row.date for row in rows if row.is_exchangeable)
        hours = request_hours(
            request_type, start_date, end_date, start_time, end_time, holidays, region
        )
        if hours <= NO_HOURS:
            raise ValueError(
                "Those days are already time off, so there is nothing to request."
            )
        return holidays, exchangeable, hours, {row.date: row.name for row in rows}

    async def _record_auto_approval(
        self, session: AsyncSession, request: LeaveRequestEntity
    ) -> None:
        """Records the auto-approved sick leave, which tells the employee and
        the manager it was filed with. Nobody decided it, so the event names
        no actor.

        Args:
            session: The submission's session; the caller commits.
            request: The stored request, already approved.
        """
        employee = await self.users_repository.get_user_by_user_id(
            session, request.user_id
        )
        await record_event(
            session,
            subject_type=LEAVE_REQUEST_SUBJECT,
            subject_id=request.leave_request_id,
            actor_id=None,
            event_type=LeaveEvent.SICK_LEAVE_AUTO_APPROVED,
            details={
                "employeeName": (
                    user_display_name(
                        first_name=employee.first_name,
                        last_name=employee.last_name,
                        preferred_name=employee.preferred_name,
                    )
                    if employee is not None
                    else ""
                ),
                "leaveType": request.type.value,
                "startDate": request.start_date.isoformat(),
                "endDate": request.end_date.isoformat(),
                "hours": f"{request.hours:.2f}",
                "region": request.region.value,
            },
        )

    async def decide(
        self,
        session: AsyncSession,
        request_id: int,
        approver_user_id: int,
        approve: bool,
        comment: str | None = None,
    ) -> LeaveRequestDto:
        """Approves or rejects a pending request. Committed by the approval
        flow; approving writes the ledger row (see leave_request_handler).

        Args:
            session: Active async session.
            request_id: Which request.
            approver_user_id: Who is deciding. Must be the approver the request
                was submitted against.
            approve: True to approve, False to reject.
            comment: Why. Required to reject.

        Returns:
            The decided request.

        Raises:
            ValueError: No such request, or a rejection with no reason.
            PermissionError: Somebody other than the named approver. The
                approver was snapshotted at submission, so anybody else
                deciding would attribute the approval to the wrong person.
            ConflictError: It has already been decided, or approving it no
                longer holds (it started in a year that has ended, its hours have
                changed, an exchange's days are no longer exchangeable, a
                United States allowance no longer covers it, or its owner is
                no longer active); it stays pending.
        """
        pending = await self._pending_approval(
            session,
            request_id,
            may_act=lambda leave: leave.approver_user_id == approver_user_id,
            refusal=f"Request {request_id} is for somebody else to decide.",
        )
        approval = await self.approval_service.decide(
            session,
            request_id=pending.request_id,
            actor_id=approver_user_id,
            approve=approve,
            comment=comment,
        )
        request = await self.leave_request_repository.get_by_id(session, request_id)
        self.logger.info(
            "Leave request %s %s by %s.",
            request_id,
            request.status.value,
            approver_user_id,
        )
        breakdowns = await self._day_breakdowns(session, [request])
        return self._read_model(request, approval, breakdowns)

    async def withdraw(
        self, session: AsyncSession, request_id: int, user_id: int
    ) -> LeaveRequestDto:
        """Takes back a request nobody has decided yet. Committed by the
        approval flow, which tells the approver.

        No manager needed: nothing has reached the ledger. Once approved a
        request stays approved -- see the module docstring.

        Args:
            session: Active async session.
            request_id: Which request.
            user_id: Who is taking it back. Must be its owner.

        Returns:
            The withdrawn request.

        Raises:
            ValueError: No such request.
            PermissionError: Somebody other than its owner.
            ConflictError: It has already been decided.
        """
        pending = await self._pending_approval(
            session,
            request_id,
            may_act=lambda leave: leave.user_id == user_id,
            refusal=f"Request {request_id} belongs to somebody else.",
        )
        approval = await self.approval_service.withdraw(
            session, request_id=pending.request_id, actor_id=user_id
        )
        request = await self.leave_request_repository.get_by_id(session, request_id)
        self.logger.info("Leave request %s withdrawn by %s.", request_id, user_id)
        breakdowns = await self._day_breakdowns(session, [request])
        return self._read_model(request, approval, breakdowns)

    async def list_own(
        self, session: AsyncSession, user_id: int
    ) -> list[LeaveRequestDto]:
        """One person's own requests, newest first.

        Args:
            session: Active async session.
            user_id: Whose requests.

        Returns:
            Their requests. No name on them: it would be the reader's own.
        """
        requests = await self.leave_request_repository.list_for_user(session, user_id)
        approvals = await self._approvals_of(session, requests)
        breakdowns = await self._day_breakdowns(session, requests)
        return [
            self._read_model(
                request, approvals.get(str(request.leave_request_id)), breakdowns
            )
            for request in requests
        ]

    async def list_for_approver(
        self, session: AsyncSession, approver_user_id: int
    ) -> list[LeaveRequestDto]:
        """Everything ever filed against one approver: what is waiting, oldest
        first, then what has been decided, newest first.

        Waiting requests are a queue, worked from the front. Decided ones are a
        history, read from the latest, in the order a person's own list uses:
        by the day the leave starts.

        Every status, not just the ones waiting. Nobody carries a manager flag
        -- being an approver is not a permission, and a manager who gets no
        leave themselves has no employment profile to read it off -- so this
        list is what says somebody approves for others at all: it is non-empty
        exactly when somebody has filed against them. Narrowing it to pending
        would take that away the moment a manager finished deciding, and would
        leave nowhere to look up what they had decided.

        Each carries the name of whoever asked: a queue of user ids is
        unusable. A name that cannot be resolved is left empty rather than
        allowed to take the whole queue down -- a deleted account should not
        stop a manager working.

        A waiting paid request's overdraft mark is worked out again against
        the balance as it stands now, since the one filed with it goes stale;
        a decided one keeps the mark it was decided on.

        Args:
            session: Active async session.
            approver_user_id: The approver.

        Returns:
            The requests, decided ones included.
        """
        filed = await self.leave_request_repository.list_for_approver(
            session, approver_user_id, list(LeaveRequestStatus)
        )
        waiting = [r for r in filed if r.status is LeaveRequestStatus.PENDING]
        decided = sorted(
            (r for r in filed if r.status is not LeaveRequestStatus.PENDING),
            key=lambda r: (r.start_date, r.leave_request_id),
            reverse=True,
        )
        requests = waiting + decided
        user_ids = sorted({request.user_id for request in requests})

        name_by_id, ldap_by_id = await resolve_names_and_ldaps(
            session,
            user_ids,
            self.users_repository,
            self.user_emails_repository,
            directory_ldaps=self.ldap_service.get_directory_ldaps(),
        )

        # Only for what is still waiting: a decided request has already moved
        # the ledger, so there is no "would" left to answer.
        pending_user_ids = sorted({
            request.user_id
            for request in requests
            if request.status is LeaveRequestStatus.PENDING
        })
        balance_by_id = await self.leave_ledger_repository.balances_by_user_ids(
            session, pending_user_ids
        )
        held_by_id = {
            user_id: await self.leave_request_repository.sum_pending_paid_hours(
                session, user_id
            )
            for user_id in pending_user_ids
        }
        allowance_pairs = {
            request.leave_request_id: await self._allowance_pair(session, request)
            for request in waiting
            if request.region is LeaveRegion.US
        }
        approvals = await self._approvals_of(session, requests)
        breakdowns = await self._day_breakdowns(session, requests)
        return [
            LeaveRequestDto.of(
                request,
                approval=approvals.get(str(request.leave_request_id)),
                **breakdowns.get(request.leave_request_id, {}),
                employee_name=name_by_id.get(request.user_id),
                employee_ldap=ldap_by_id.get(request.user_id),
                required_notice_workdays=self._required_notice(request),
                is_overdraft=self._overdraft_mark(request, balance_by_id, held_by_id),
                **(
                    allowance_pairs.get(request.leave_request_id)
                    or self._balance_pair(request, balance_by_id)
                ),
            )
            for request in requests
        ]

    async def standing(self, session: AsyncSession, user_id: int) -> "LeaveStanding":
        """Where this person stands: whether leave applies, and the three
        figures a dashboard answers "what can I spend" with.

        All three are computed here. Available is the balance less the hours
        already held by undecided requests, which is the same definition the
        overdraft mark uses -- so a card cannot say somebody can afford leave
        that filing would then flag. Used is this year only: a figure summed
        across years would say somebody spent this year what they spent over
        their whole employment. In the United States all three are this year's
        allowance.

        The figures are None for somebody the feature does not apply to. Zero
        would read as an entitlement of nothing rather than as a feature with
        nothing to do with them.

        Args:
            session: Active async session.
            user_id: Whose standing.

        Returns:
            The standing.
        """
        profile = await self._cached_profile(session, user_id)
        if profile is None and not await self._has_history(session, user_id):
            return LeaveStanding(
                is_covered=False,
                region=LeaveRegion.CN,
                available=None,
                pending=None,
                used=None,
            )

        region = await self._region_of(session, user_id, profile)
        this_year = business_today(region).year
        if region is LeaveRegion.US:
            allowance = await self.annual_allowance.year(
                session, user_id, this_year, assume_grant=profile is not None
            )
            available, pending, used = (
                allowance.available,
                allowance.pending,
                allowance.used,
            )
        else:
            balance = await self.leave_ledger_repository.balance(session, user_id)
            pending = await self.leave_request_repository.sum_pending_paid_hours(
                session, user_id
            )
            available = balance - pending
            # Stored negative; shown as an amount spent.
            used = -await self.leave_ledger_repository.sum_deductions_for_year(
                session, user_id, this_year
            )
        # The same lookup filing makes, so the name shown before filing is who
        # filing will record -- unless the manager changes in between.
        approver, approver_problem = None, None
        try:
            approver_id, approver_ldap = await self._approver(
                session, await self._profile(session, user_id)
            )
        except ValueError as exc:
            approver_problem = str(exc)
        else:
            person = await self.users_repository.get_user_by_user_id(
                session, approver_id
            )
            approver = LeaveApprover(
                user_id=approver_id,
                name=(
                    user_display_name(
                        first_name=person.first_name,
                        last_name=person.last_name,
                        preferred_name=person.preferred_name,
                    )
                    if person is not None
                    else None
                ),
                ldap=approver_ldap,
            )
        return LeaveStanding(
            is_covered=True,
            region=region,
            available=available,
            pending=pending,
            used=used,
            approver=approver,
            approver_problem=approver_problem,
        )

    async def coverage(self, session: AsyncSession, user_id: int) -> bool:
        """Whether the leave system has anything to do with this account.

        Two ways of being covered, taken as an or. The nightly sync writes an
        employment profile for the people in scope and deletes everybody
        else's, so being in that cache is the live answer. History is the
        second, a ledger row or a request: neither is ever written for somebody
        who was not covered, so somebody who has since left the population
        keeps theirs rather than having it vanish the night their profile is
        dropped. The request counts on its own because unpaid leave writes no
        ledger row.

        The second half is also the degradation path. Reading Redis alone means
        that while the cache is cold, or before the sync has ever run, *nobody*
        looks covered and the whole feature disappears for everyone. With the
        ledger in the or, what disappears is only somebody in scope who has
        never been granted an hour.

        The corporate address is the whole of the join onto Azure, so an account
        without one has no profile to look for and the cache is not consulted at
        all -- there is no key to ask about, and the answer can only come from
        the ledger.

        Args:
            session: Active async session.
            user_id: Whose standing.

        Returns:
            True when the feature applies to them.
        """
        if await self._cached_profile(session, user_id) is not None:
            return True
        return await self._has_history(session, user_id)

    async def _has_history(self, session: AsyncSession, user_id: int) -> bool:
        """Whether this person has a ledger row or ever filed a request."""
        # Presence of rows, never the figure they sum to: a balance of zero is
        # a real balance, and testing the total would drop exactly the people
        # whose credits and deductions cancel out.
        return await self._latest_region(session, user_id) is not None

    async def _latest_region(
        self, session: AsyncSession, user_id: int
    ) -> LeaveRegion | None:
        """The region their history was last made under, or None without any."""
        return await self.leave_ledger_repository.latest_region(
            session, user_id
        ) or await self.leave_request_repository.latest_region(session, user_id)

    async def held(
        self, session: AsyncSession, user_id: int
    ) -> tuple[LeaveRegion, Decimal]:
        """Whose rules somebody is under, and the paid leave they hold now.

        Requests still waiting are not taken off. In the United States the
        figure is this year's allowance alone.

        Args:
            session: Active async session.
            user_id: Whose leave.

        Returns:
            The region and the hours.
        """
        profile = await self._cached_profile(session, user_id)
        region = await self._region_of(session, user_id, profile)
        if region is LeaveRegion.US:
            allowance = await self.annual_allowance.year(
                session,
                user_id,
                business_today(region).year,
                assume_grant=profile is not None,
            )
            return region, allowance.remaining
        return region, await self.leave_ledger_repository.balance(session, user_id)

    async def _region_of(
        self, session: AsyncSession, user_id: int, profile: dict | None
    ) -> LeaveRegion:
        """Whose rules this person is read under.

        From their profile while they have one. Somebody who has left the
        population is read under the rules their history was made with.
        """
        if profile is not None:
            return REGION_BY_PLAN[plan_of(profile)]
        return await self._latest_region(session, user_id) or LeaveRegion.CN

    def _read_model(
        self, request: LeaveRequestEntity, approval=None, breakdowns=None
    ) -> LeaveRequestDto:
        """One request as it is read back, in the shape the lists use.

        One resource answers with one shape, and the read model is that shape.
        The stored row cannot be sent in its place: FastAPI's encoder falls
        through to ``vars()`` for an ORM object, which sends snake_case keys
        where every list endpoint sends camelCase and puts ``hours`` through
        the Decimal encoder into a float -- 78.46 as 78.45999999999999, the one
        thing LeaveRequestDto exists to prevent.

        No name or ldap: whoever filed, took back or decided this is looking at
        a request they are already party to. No balance pair either -- that is
        the "where would approving leave me" figure an approver reads while a
        request is still waiting, and it has no answer once the ledger has
        moved.
        """
        return LeaveRequestDto.of(
            request,
            approval=approval,
            required_notice_workdays=self._required_notice(request),
            **(breakdowns or {}).get(request.leave_request_id, {}),
        )

    async def _holiday_names(
        self,
        session: AsyncSession,
        region: LeaveRegion,
        first_year: int,
        last_year: int,
    ) -> dict[datetime.date, str]:
        """A region's company holidays from ``first_year`` to ``last_year``, by date.

        Args:
            session: Active async session.
            region: Whose holidays.
            first_year: First calendar year to read.
            last_year: Last one, included.

        Returns:
            The holiday's name for each date.
        """
        names: dict[datetime.date, str] = {}
        for year in range(first_year, last_year + 1):
            for row in await self.leave_holiday_repository.list_by_year(
                session, region, year
            ):
                names[row.date] = row.name
        return names

    async def _day_breakdowns(self, session: AsyncSession, requests) -> dict[int, dict]:
        """How each request's hours come about: the days it counts and the
        days off inside its range it skips, by request id.

        Worked out from the calendar as it stands, one read per region
        and year the requests touch. A request whose days no longer add up to its stored
        hours -- the calendar changed after it was filed -- is left out, so it
        carries no breakdown rather than one that contradicts its hours.

        Only the total is compared. A holiday moved to another day inside the
        same range keeps the total and so keeps the breakdown, which then
        names the day as it stands in today's calendar.

        Args:
            session: Active async session.
            requests: The requests being read back.

        Returns:
            ``{"workdays": int, "days_not_counted": [...]}`` per request id.
        """
        names_by_region = {}
        for region in sorted({request.region for request in requests}):
            filed_there = [r for r in requests if r.region is region]
            names_by_region[region] = await self._holiday_names(
                session,
                region,
                min(request.start_date.year for request in filed_there),
                max(request.end_date.year for request in filed_there),
            )

        breakdowns = {}
        for request in requests:
            names = names_by_region[request.region]
            holidays = frozenset(names)
            days = hours_by_day(
                request.type,
                request.start_date,
                request.end_date,
                request.start_time,
                request.end_time,
                holidays,
                request.region,
            )
            if sum((hours for _, hours in days), NO_HOURS) != request.hours:
                continue
            skipped = days_not_counted(
                request.type,
                request.start_date,
                request.end_date,
                request.start_time,
                request.end_time,
                holidays,
                request.region,
            )
            breakdowns[request.leave_request_id] = {
                "workdays": len(days),
                "days_not_counted": [
                    LeaveDayNotCountedDto(date=day, holiday_name=names.get(day))
                    for day in skipped
                ],
            }
        return breakdowns

    async def _approvals_of(self, session: AsyncSession, requests) -> dict:
        """The approval behind each of these requests, by request id as text.

        Sick leave approved on submission has none.
        """
        return await self.approval_service.latest_for_targets(
            session,
            LEAVE_APPROVAL,
            [str(request.leave_request_id) for request in requests],
        )

    @staticmethod
    def _overdraft_mark(
        request: LeaveRequestEntity,
        balance_by_id: dict[int, Decimal],
        held_by_id: dict[int, Decimal],
    ) -> bool:
        """The overdraft mark an approver reads: worked out now for a waiting
        paid request, the stored one otherwise. Same test as ``overdraft_now``.
        """
        if request.status is not LeaveRequestStatus.PENDING or not _may_overdraw(
            request.region, request.type
        ):
            return request.is_overdraft
        balance = balance_by_id.get(request.user_id, NO_HOURS)
        return balance - held_by_id.get(request.user_id, NO_HOURS) < NO_HOURS

    @staticmethod
    def _required_notice(request: LeaveRequestEntity) -> int | None:
        """Working days of notice the rule asked of this request.

        Stated on every view of a request, not only where it fell short, so
        two views of one request cannot disagree about what it owed. Sick leave
        owes none: nobody schedules illness.
        """
        if request.type is LeaveRequestType.SICK:
            return None
        return required_notice_workdays(request.hours)

    @staticmethod
    def _balance_pair(
        request: LeaveRequestEntity, balance_by_id: dict[int, Decimal]
    ) -> dict[str, Decimal | None]:
        """Where this person's balance stands, and where approving would put it.

        Both empty unless the request is still waiting. An empty ledger means a
        balance of zero rather than an unknown one: the person is covered -- they
        filed this -- they simply have no rows yet.

        Two requests from the same person are each measured against the same
        balance, since neither has reached the ledger. Deciding one reloads the
        list, so the next is measured against the balance it actually faces.
        """
        if request.status is not LeaveRequestStatus.PENDING:
            return {"balance_before": None, "balance_after": None}
        before = balance_by_id.get(request.user_id, NO_HOURS)
        return {
            "balance_before": before,
            "balance_after": before + _balance_delta(request.type, request.hours),
        }

    async def _allowance_pair(
        self, session: AsyncSession, request: LeaveRequestEntity
    ) -> dict:
        """:meth:`_balance_pair` for a waiting United States request.

        Measured against the allowance of the year the leave starts in, and
        named by it: in December the leave being asked for is often next
        year's.
        """
        year = request.start_date.year
        standing = await self.annual_allowance.year(session, request.user_id, year)
        by_year = await self.annual_allowance.hours_by_year(session, request)
        spent = _balance_delta(request.type, by_year.get(year, NO_HOURS))
        return {
            "balance_before": standing.remaining,
            "balance_after": standing.remaining + spent,
            "balance_year": year,
        }

    async def _pending_approval(
        self, session: AsyncSession, request_id: int, *, may_act, refusal: str
    ):
        """The approval a request is waiting on, for somebody who may act on it.

        Who is asking is judged before whether the request is still waiting,
        so that somebody with no part in a request cannot learn its status by
        trying to act on it.

        Args:
            session: Active async session.
            request_id: Which request.
            may_act: Whether the caller may act on this request.
            refusal: What to tell them when they may not.

        Raises:
            ValueError: No such request.
            PermissionError: The caller has no part in it.
            ConflictError: It is not waiting on anybody: decided, withdrawn,
                or sick leave approved on submission.
        """
        request = await self.leave_request_repository.get_by_id(session, request_id)
        if request is None:
            raise ValueError(f"No leave request {request_id}.")
        if not may_act(request):
            raise PermissionError(refusal)
        approval = await self.approval_service.get_pending_for_target(
            session, LEAVE_APPROVAL, str(request_id)
        )
        if approval is None:
            raise ConflictError(
                f"Request {request_id} is already {request.status.value}."
            )
        return approval

    def _notice(self, request_type: LeaveRequestType, given: int, needed: int) -> bool:
        """Whether to mark short notice.

        Sick leave is exempt: nobody schedules illness, and a mark nobody can
        act on is noise. Paid leave and exchanges are marked and left to the
        manager, who knows whether the office can plan around them. So is
        unpaid leave.
        """
        if request_type is LeaveRequestType.SICK:
            return False
        return given < needed

    def _check_exchangeable(
        self,
        start_date: datetime.date,
        end_date: datetime.date,
        exchangeable: frozenset[datetime.date],
    ) -> None:
        """Refuses the whole request if any day cannot be exchanged.

        Not "credit the days that qualify": somebody would come in on a day
        that bought nothing and only find out afterwards.

        Raises:
            ValueError: Naming the days, so the person can fix the range.
        """
        ineligible = unexchangeable_days(start_date, end_date, exchangeable)
        if ineligible:
            raise ValueError(
                "These days are not exchangeable company holidays: "
                f"{', '.join(map(str, ineligible))}."
            )

    async def _is_overdraft(
        self,
        session: AsyncSession,
        user_id: int,
        region: LeaveRegion,
        request_type: LeaveRequestType,
        hours: Decimal,
    ) -> bool:
        """Whether the balance covers this request at the moment it is filed.

        In China a mark, never a refusal: an L1 has no annual entitlement at all, so
        refusing on the balance would leave them unable to take a single paid
        day. Hours already waiting on a decision count against it, or two
        pending requests could both be paid out of the same hours.

        Leave that does not touch the balance is never an overdraft, and in the
        United States a request beyond the allowance is refused instead.
        """
        if not _may_overdraw(region, request_type):
            return False

        balance = await self.leave_ledger_repository.balance(session, user_id)
        held = await self.leave_request_repository.sum_pending_paid_hours(
            session, user_id
        )
        return balance - held < hours

    async def _ensure_can_approve(
        self, session: AsyncSession, approver_user_id: int
    ) -> None:
        """Grants LEAVE_APPROVE to an approver who does not hold it yet.

        The nightly sync grants it to every manager it can match to an
        account; a manager who became matchable since then would otherwise
        get a request they cannot open until the next night. Flushes only --
        the filing's transaction commits it.
        """
        held = await self.user_permissions_repository.get_active_permission_names(
            session, approver_user_id
        )
        if Permission.LEAVE_APPROVE not in held:
            await self.user_permissions_repository.grant(
                session,
                approver_user_id,
                [Permission.LEAVE_APPROVE],
                AZURE_MANAGER_GRANT_SOURCE,
            )

    async def _cached_profile(self, session: AsyncSession, user_id: int) -> dict | None:
        """This account's cached employment profile, or None when they have none.

        A profile that cannot be read comes back empty: they are covered, but
        nothing about them is known.
        """
        ldap = await self._confirmed_ldap(session, user_id)
        if ldap is None:
            return None
        profiles = self.retry_utils.get_retry_on_transient(
            self.redis_client.hgetall, LEAVE_EMPLOYMENT_KEY
        )
        raw = (profiles or {}).get(ldap)
        if raw is None:
            return None
        try:
            profile = json.loads(raw)
        except ValueError:
            profile = None
        if not isinstance(profile, dict):
            self.logger.error("Leave employment profile of %s is unreadable.", ldap)
            return {}
        return profile

    async def _profile(self, session: AsyncSession, user_id: int) -> dict:
        """This account's employment profile, for something only a covered
        person may do.

        Raises:
            ValueError: They have no corporate address, or are not in the leave
                system.
        """
        await self._require_ldap(session, user_id)
        profile = await self._cached_profile(session, user_id)
        if profile is None:
            raise ValueError(
                "The leave system does not cover this account. It covers "
                "full-time employees in China and employees in the United "
                "States."
            )
        return profile

    async def _approver(self, session: AsyncSession, profile: dict) -> tuple[int, str]:
        """The account that will decide this person's requests, and its ldap.

        A snapshot taken now, not a lookup at decision time: changing manager
        later must not repoint a request somebody has already decided.

        Raises:
            ValueError: They have no manager in Azure, or their manager has no
                purrf account. Each is a data fix rather than something to
                retry, and the message says which. Refusing beats approving
                automatically: a blank manager field would otherwise become
                leave nobody approved, and it could not be undone afterwards.
        """
        manager_ldap = profile.get("manager_ldap")
        if not manager_ldap:
            raise ValueError(
                "Your Azure record has no manager, so there is nobody to "
                "approve this. Ask HR to fill it in -- this is missing data, "
                "not a fault in the system."
            )

        resolved = await self.participant_resolver.resolve(session, [manager_ldap])
        if manager_ldap not in resolved.by_ldap:
            raise ValueError(
                f"Your manager ({manager_ldap}) has no purrf account, so they "
                "cannot approve anything yet."
            )
        return resolved.by_ldap[manager_ldap], manager_ldap

    async def _confirmed_ldap(self, session: AsyncSession, user_id: int) -> str | None:
        """This account's Azure ldap, or None, from a confirmed corporate address.

        Unconfirmed addresses do not count: anyone can add one they do not own,
        and read as theirs they would act as that employee.
        """
        rows = await self.user_emails_repository.list_by_user_id(session, user_id)
        return ldap_from_email_rows(
            rows, directory_ldaps=self.ldap_service.get_directory_ldaps()
        )

    async def _require_ldap(self, session: AsyncSession, user_id: int) -> None:
        """Refuses an account whose Azure record cannot be found."""
        if await self._confirmed_ldap(session, user_id) is None:
            raise ValueError(
                "This account has no corporate address, so its Azure record "
                "cannot be found."
            )
