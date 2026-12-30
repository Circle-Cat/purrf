"""A leave request, as an approval.

The employee's manager decides it: the manager was looked up when the
request was filed and stored on it, and that is who reviews it. Nobody
chooses or changes the reviewer. The request's own status says where it is
-- the overlap check, balances and the calendar read it -- so this handler
moves it: approving writes the ledger row, rejecting and withdrawing close
it.

Approving re-checks what can stop being true while a request waits, and
refuses rather than writes a ledger row that is wrong: the leave started in a
year that has ended, a holiday entered since has changed its hours, an
exchange's days are no longer exchangeable holidays, a United States allowance
no longer covers it, or the employee is no longer active. Leave that started earlier this year can still be approved: it
was filed in time, and the employee has no way to file those days again.
"""

import datetime
from decimal import Decimal

from backend.approval.approval_handler import ApprovalHandler
from backend.common.approval_enums import ApprovalRequestStatus
from backend.common.leave_enums import (
    LEAVE_APPROVAL,
    LEAVE_REQUEST_SUBJECT,
    LeaveEvent,
    LeaveRegion,
    LeaveRequestStatus,
    LeaveRequestType,
)
from backend.common.name_utils import user_display_name
from backend.leave.leave_clock import business_today
from backend.leave.leave_request_service import (
    WITHOUT_BALANCE,
    ledger_entries_for,
    load_calendar,
    overdraft_now,
    unexchangeable_days,
)
from backend.leave.leave_workdays import format_days, hours_by_day


def _how_to_fix(leave, today: datetime.date) -> str:
    """What an approver can do about a request that cannot be approved as filed.

    Days that have passed cannot be filed again, so once the leave has started
    filing again is only part of the answer.
    """
    if leave.start_date >= today:
        return "Reject it and ask for it to be filed again."
    if leave.type in WITHOUT_BALANCE:
        return (
            "Reject it. Days that have not passed can be filed again; days that "
            f"have need no adjustment, because {leave.type.value} leave does not "
            "use the balance."
        )
    return (
        "Reject it. Days that have not passed can be filed again; for days that "
        "have, a leave administrator can adjust the balance."
    )


class LeaveRequestHandler(ApprovalHandler):
    action = LEAVE_APPROVAL
    target_type = LEAVE_REQUEST_SUBJECT
    subject_type = LEAVE_REQUEST_SUBJECT
    raised_event = LeaveEvent.REQUEST_SUBMITTED
    reassigned_event = LeaveEvent.REQUEST_REASSIGNED
    decided_event = LeaveEvent.REQUEST_DECIDED
    review_permission = None
    raiser_may_reassign = False

    def __init__(
        self,
        leave_request_repository,
        leave_ledger_repository,
        leave_holiday_repository,
        users_repository,
        annual_allowance,
    ):
        """
        Args:
            leave_request_repository (LeaveRequestRepository): The requests.
            leave_ledger_repository (LeaveLedgerRepository): Where an approval
                writes, and the balance the overdraft is judged against.
            leave_holiday_repository (LeaveHolidayRepository): The calendar the
                hours are re-counted against.
            users_repository (UsersRepository): Whether the employee is still
                active, and their name for the events.
            annual_allowance (AnnualAllowance): What a United States request is
                judged against.
        """
        self._requests = leave_request_repository
        self._ledger = leave_ledger_repository
        self._holidays = leave_holiday_repository
        self._users = users_repository
        self._allowance = annual_allowance

    def subject_id(self, request) -> int:
        return int(request.target_id)

    async def event_details(self, session, request) -> dict:
        leave = await self._leave(session, request)
        employee = await self._users.get_user_by_user_id(session, leave.user_id)
        return {
            "employeeName": (
                user_display_name(
                    first_name=employee.first_name,
                    last_name=employee.last_name,
                    preferred_name=employee.preferred_name,
                )
                if employee is not None
                else ""
            ),
            "leaveType": leave.type.value,
            "startDate": leave.start_date.isoformat(),
            "endDate": leave.end_date.isoformat(),
            "hours": f"{leave.hours:.2f}",
            "region": leave.region.value,
        }

    async def assign_reviewer(
        self, session, *, raised_by: int, target_id: str, payload: dict
    ) -> int:
        # The manager looked up when the request was filed.
        return (await self._leave_by_id(session, int(target_id))).approver_user_id

    async def check_raise(
        self, session, *, raised_by: int, target_id: str, payload: dict
    ) -> None:
        leave = await self._leave_by_id(session, int(target_id))
        if leave.user_id != raised_by:
            raise PermissionError(f"Request {target_id} belongs to somebody else.")
        if leave.status is not LeaveRequestStatus.PENDING:
            raise ValueError(f"Request {target_id} is already {leave.status.value}.")

    async def problems_at_approval(self, session, request) -> list[str]:
        leave = await self._leave(session, request, for_update=True)
        today = business_today(leave.region)
        problems = []
        if leave.start_date.year < today.year:
            # The annual close settles the year before this one, so a row
            # dated there would change a balance it has already carried over.
            problems.append(
                f"This leave started on {leave.start_date}, and the leave year "
                f"{leave.start_date.year} is over, so it can no longer be "
                f"approved. {_how_to_fix(leave, today)}"
            )
        else:
            try:
                holidays, exchangeable = await load_calendar(
                    session,
                    self._holidays,
                    leave.region,
                    today,
                    leave.start_date,
                    leave.end_date,
                )
            except ValueError as exc:
                problems.append(str(exc))
            else:
                days = hours_by_day(
                    leave.type,
                    leave.start_date,
                    leave.end_date,
                    leave.start_time,
                    leave.end_time,
                    holidays,
                    leave.region,
                )
                hours = sum((worth for _, worth in days), Decimal("0.00"))
                if hours != leave.hours:
                    filed, now = (
                        (format_days(leave.hours), format_days(hours))
                        if leave.region is LeaveRegion.US
                        else (f"{leave.hours:.2f} hours", f"{hours:.2f}")
                    )
                    problems.append(
                        f"This request is for {filed}, but with the company "
                        f"holidays entered since it comes to {now}. "
                        f"{_how_to_fix(leave, today)}"
                    )
                elif (
                    leave.region is LeaveRegion.US
                    and leave.type is LeaveRequestType.PAID
                ):
                    # Two approvals at once would otherwise each see the days
                    # the other is about to spend.
                    await self._requests.lock_filing(session, leave.user_id)
                    shortfall = await self._allowance.shortfall(
                        session, leave.user_id, days, count_pending=False
                    )
                    if shortfall:
                        problems.append(
                            f"{shortfall} Reject it and ask for unpaid leave instead."
                        )
                if leave.type is LeaveRequestType.EXCHANGE:
                    # Filing checked this too, but the calendar can be
                    # re-saved while the request waits.
                    ineligible = unexchangeable_days(
                        leave.start_date, leave.end_date, exchangeable
                    )
                    if ineligible:
                        problems.append(
                            "These days are no longer exchangeable company "
                            f"holidays: {', '.join(map(str, ineligible))}. "
                            f"{_how_to_fix(leave, today)}"
                        )
        employee = await self._users.get_user_by_user_id(session, leave.user_id)
        if employee is None or not employee.is_active:
            problems.append(
                "This person's account is no longer active, so their leave "
                "cannot be approved."
            )
        return problems

    async def execute(self, session, request, *, actor_id: int) -> None:
        leave = await self._leave(session, request, for_update=True)
        # The mark the approver is shown is worked out against the balance as
        # it stands now, and the one in force when they approved is kept.
        leave.is_overdraft = await overdraft_now(
            session, self._ledger, self._requests, leave
        )
        leave.status = LeaveRequestStatus.APPROVED
        # The same calendar the check above read, in the same transaction.
        holidays, _ = await load_calendar(
            session,
            self._holidays,
            leave.region,
            business_today(leave.region),
            leave.start_date,
            leave.end_date,
        )
        entries = ledger_entries_for(leave, holidays, created_by=actor_id)
        if entries:
            await self._ledger.add_entries(session, entries)

    async def revert(self, session, request, outcome) -> None:
        leave = await self._leave(session, request, for_update=True)
        leave.status = (
            LeaveRequestStatus.WITHDRAWN
            if outcome is ApprovalRequestStatus.WITHDRAWN
            else LeaveRequestStatus.REJECTED
        )

    async def _leave(self, session, request, *, for_update: bool = False):
        return await self._leave_by_id(
            session, int(request.target_id), for_update=for_update
        )

    async def _leave_by_id(self, session, leave_request_id: int, *, for_update=False):
        leave = await self._requests.get_by_id(
            session, leave_request_id, for_update=for_update
        )
        if leave is None:
            raise ValueError(f"No leave request {leave_request_id}.")
        return leave
