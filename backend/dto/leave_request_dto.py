import datetime
from decimal import Decimal

from backend.common.leave_enums import LeaveRequestStatus, LeaveRequestType
from backend.dto.base_dto import BaseDto


def _hours(value: Decimal | None) -> str | None:
    """Two decimals as text, or nothing.

    Never a number: the encoder turns a Decimal into a float and 78.46 comes
    back as 78.45999999999999. A balance is a money-shaped figure and must not
    be touched by floating point on the way out.
    """
    return None if value is None else f"{Decimal(value):.2f}"


class LeaveRequestSubmitDto(BaseDto):
    """One request as it is filed.

    ``start_time`` and ``end_time`` only mean anything for a single day of
    leave: a range is always whole days, and an exchange is always whole days.
    Sending them anywhere else is refused rather than ignored.
    """

    type: LeaveRequestType
    start_date: datetime.date
    end_date: datetime.date
    start_time: datetime.time | None = None
    end_time: datetime.time | None = None
    reason: str | None = None


class LeaveDecisionDto(BaseDto):
    """A manager's answer to one request. The comment is required to reject:
    the employee is told why."""

    approve: bool
    comment: str | None = None


class LeaveDayNotCountedDto(BaseDto):
    """One day inside a request's range that it takes no hours for.

    ``holiday_name`` names the company holiday; None means the day is a
    weekend day.
    """

    date: datetime.date
    holiday_name: str | None


class LeaveRequestPreviewDto(BaseDto):
    """What a request would come to, before it is filed.

    The dated figures a filed request carries, worked out with the same rules,
    so what the form shows is what the list will show once it is filed.
    ``is_late_notice`` and ``required_notice_workdays`` mean what they mean on
    a filed request, judged as if it were filed today.
    """

    hours: str
    workdays: int
    days_not_counted: list[LeaveDayNotCountedDto]
    is_late_notice: bool
    required_notice_workdays: int | None


class LeaveRequestDto(BaseDto):
    """A request as it is read back.

    Hours are strings fixed to two decimals rather than numbers: FastAPI's
    encoder turns a Decimal into a float, and 78.46 comes back as
    78.45999999999999.

    ``employee_name`` and ``employee_ldap`` are filled in only where somebody
    is looking at another person's request -- a manager's queue. They are None
    on your own list, where they would be your own. Either can be None on its
    own: a name comes from the account and an ldap from its corporate address,
    and one can be missing while the other is not.

    ``decided_by``, ``decided_at`` and ``decision_comment`` come from the
    approval behind the request. ``decided_by`` empty on an approved request
    means nobody decided it: that is sick leave of three days or less,
    approved on submission, which has no approval and was decided when it was
    filed. ``is_auto_approved`` says the same thing outright, so a reader does
    not have to know that convention.

    ``required_notice_workdays`` is the notice the rule asked of this request,
    in working days. The late-notice flag says only that it fell short; the
    number is what a reader needs, and it is sent rather than derived on screen
    so the notice rule lives in one place. None for sick leave, which owes no
    notice at all.

    ``balance_before`` and ``balance_after`` are the pair an approver decides
    on: where this person's balance stands and where approving would leave it.
    They are filled in only while a request is still waiting. Once it has been
    decided the ledger has already moved, so "where would this land" has no
    answer, and a number there would be read as the balance today.
    ``balance_year`` names the year they belong to in the United States, where
    each year has its own allowance; None in China.

    ``region`` is whose weekend, holidays and time zone the request was filed
    under.

    ``workdays`` and ``days_not_counted`` explain the hours: how many days the
    request takes hours from, and the weekend days and company holidays inside
    its range that it skips. Both are worked out from today's calendar, and are
    None when that calendar no longer adds up to the stored hours -- a
    breakdown that contradicts the hours next to it is worse than none.
    """

    request_id: int
    user_id: int
    employee_name: str | None
    employee_ldap: str | None
    region: str
    type: str
    status: str
    start_date: datetime.date
    end_date: datetime.date
    start_time: datetime.time | None
    end_time: datetime.time | None
    hours: str
    is_overdraft: bool
    is_late_notice: bool
    reason: str | None
    approver_user_id: int
    decided_by: int | None
    decided_at: datetime.datetime | None
    decision_comment: str | None
    is_auto_approved: bool
    workdays: int | None
    days_not_counted: list[LeaveDayNotCountedDto] | None
    required_notice_workdays: int | None
    balance_before: str | None
    balance_after: str | None
    balance_year: int | None

    @classmethod
    def of(
        cls,
        request,
        approval=None,
        employee_name: str | None = None,
        employee_ldap: str | None = None,
        required_notice_workdays: int | None = None,
        balance_before: Decimal | None = None,
        balance_after: Decimal | None = None,
        balance_year: int | None = None,
        is_overdraft: bool | None = None,
        workdays: int | None = None,
        days_not_counted: list[LeaveDayNotCountedDto] | None = None,
    ) -> "LeaveRequestDto":
        """Builds one from a stored request.

        Args:
            request (LeaveRequestEntity): The stored row.
            approval (ApprovalRequestEntity | None): The approval behind it,
                or None for sick leave approved on submission.
            employee_name: Whose request it is, when the reader is somebody
                else.
            employee_ldap: That person's Azure ldap, when known.
            required_notice_workdays: Working days of notice the rule asked
                of it, or None where none was owed.
            balance_before: Their balance now, for a request still waiting.
            balance_after: Where approving it would leave that balance.
            balance_year: The allowance year those two are from, or None.
            is_overdraft: The overdraft mark to show, when it has been worked
                out again; the stored one otherwise.
            workdays: Days the request takes hours from, or None.
            days_not_counted: Days off inside its range, or None.

        Returns:
            The read model.
        """
        decided = approval is not None and approval.decided_at is not None
        auto_approved = (
            approval is None
            and request.status is LeaveRequestStatus.APPROVED
            and request.type is LeaveRequestType.SICK
        )
        return cls(
            request_id=request.leave_request_id,
            user_id=request.user_id,
            employee_name=employee_name,
            employee_ldap=employee_ldap,
            region=request.region.value,
            type=request.type.value,
            status=request.status.value,
            start_date=request.start_date,
            end_date=request.end_date,
            start_time=request.start_time,
            end_time=request.end_time,
            hours=f"{Decimal(request.hours):.2f}",
            is_overdraft=(
                request.is_overdraft if is_overdraft is None else is_overdraft
            ),
            is_late_notice=request.is_late_notice,
            reason=request.reason,
            approver_user_id=request.approver_user_id,
            decided_by=approval.decided_by if decided else None,
            decided_at=(
                approval.decided_at
                if decided
                else (request.created_timestamp if auto_approved else None)
            ),
            decision_comment=approval.decision_comment if decided else None,
            is_auto_approved=auto_approved,
            workdays=workdays,
            days_not_counted=days_not_counted,
            required_notice_workdays=required_notice_workdays,
            balance_before=_hours(balance_before),
            balance_after=_hours(balance_after),
            balance_year=balance_year,
        )
