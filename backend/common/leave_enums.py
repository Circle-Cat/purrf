from enum import StrEnum


class LeaveRegion(StrEnum):
    """Whose weekend, company holidays and time zone apply."""

    CN = "CN"
    US = "US"


class LeavePlan(StrEnum):
    """Which set of leave rules somebody is under."""

    CN_FULL_TIME = "cn_full_time"
    US = "us"


class LeaveEntryType(StrEnum):
    """What produced a ledger row.

    Every type is a reason attached to a number, with two asymmetries. The
    accrual engine counts only ``WEEKLY_ACCRUAL`` as "already granted" when it
    works out what this week still owes, so counting a second type there would
    quietly change everyone's entitlement rather than fail. And
    ``LEVEL_CHANGE`` is the one type that carries no hours: it is read for its
    date, not its amount.
    """

    WEEKLY_ACCRUAL = "weekly_accrual"
    LEAVE_DEDUCTION = "leave_deduction"
    EXCHANGE_CREDIT = "exchange_credit"
    MANUAL_ADJUSTMENT = "manual_adjustment"
    CARRYOVER_FORFEIT = "carryover_forfeit"
    # The United States allowance, granted whole for one year.
    ANNUAL_GRANT = "annual_grant"
    # Always zero hours. It marks the day an annual entitlement changed, which
    # is where the accrual engine restarts its proportion from; carrying no
    # hours is what lets a balance stay the plain sum of every row, with no
    # type filter that a reader could forget.
    LEVEL_CHANGE = "level_change"


class LeaveRequestType(StrEnum):
    """What is being requested. Sick and unpaid leave never touch a balance."""

    PAID = "paid"
    SICK = "sick"
    EXCHANGE = "exchange"
    UNPAID = "unpaid"


class LeaveRequestStatus(StrEnum):
    """Where a request sits in its lifecycle.

    ``PENDING`` may be withdrawn by the employee alone -- nothing has reached
    the ledger yet. Approval is the end of the line: an approved request cannot
    be taken back, by either side. Somebody who does not end up taking approved
    leave has spent the hours, and putting them back is an admin adjustment
    with a note on it.

    There is deliberately no state for cancelling an approved request. Leaving
    one in the enum would read as a feature that exists.
    """

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


# The approval action a leave request runs as, and the subject its events are
# recorded against.
LEAVE_APPROVAL = "leave_approval"
LEAVE_REQUEST_SUBJECT = "leave_request"
# The subject of an event about one ledger row, such as an admin adjustment.
LEAVE_LEDGER_SUBJECT = "leave_ledger"


class LeaveEvent(StrEnum):
    """Events about one leave request, recorded by the shared approval flow."""

    REQUEST_SUBMITTED = "leave.request_submitted"
    # Required by the approval handler contract and never recorded: a leave
    # request's approver is its owner's manager, and nobody reassigns it.
    REQUEST_REASSIGNED = "leave.request_reassigned"
    REQUEST_DECIDED = "leave.request_decided"
    # Sick leave short enough to be approved on submission. It never reaches
    # the shared approval flow, so the request service records it itself.
    SICK_LEAVE_AUTO_APPROVED = "leave.sick_leave_auto_approved"
    # An admin wrote a correction to somebody's balance, an opening balance
    # included. Its subject is the ledger row.
    BALANCE_ADJUSTED = "leave.balance_adjusted"
