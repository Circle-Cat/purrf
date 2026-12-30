"""What a leave request checks and does, as an approval."""

import datetime
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from backend.common.approval_enums import ApprovalRequestStatus
from backend.common.leave_enums import (
    LeaveEntryType,
    LeaveEvent,
    LeaveRegion,
    LeaveRequestStatus,
    LeaveRequestType,
)
from backend.entity.approval_request_entity import ApprovalRequestEntity
from backend.leave.leave_request_handler import LeaveRequestHandler
from backend.leave.leave_workdays import request_hours

LEAVE_ID = 77
EMPLOYEE = 12
MANAGER = 40
# Pinned, so the check on when it started does not depend on the day the test
# runs; the leave below is three working days after it (the weekend is Sunday
# and Monday).
TODAY = datetime.date(2026, 10, 7)
START = datetime.date(2026, 11, 3)
END = datetime.date(2026, 11, 5)
# The day an exchange below is filed for, and an unrelated exchangeable
# holiday, so a check that looked at the wrong day would not pass by luck.
EXCHANGE_DAY = datetime.date(2026, 11, 26)
OTHER_EXCHANGEABLE_DAY = datetime.date(2026, 12, 24)


def _holiday(day, exchangeable=False):
    return SimpleNamespace(date=day, is_exchangeable=exchangeable)


def _leave(
    *,
    leave_type=LeaveRequestType.PAID,
    start=START,
    end=END,
    hours=None,
    region=LeaveRegion.CN,
):
    return SimpleNamespace(
        leave_request_id=LEAVE_ID,
        user_id=EMPLOYEE,
        region=region,
        type=leave_type,
        start_date=start,
        end_date=end,
        start_time=None,
        end_time=None,
        hours=(
            hours
            if hours is not None
            else request_hours(leave_type, start, end, None, None, frozenset(), region)
        ),
        status=LeaveRequestStatus.PENDING,
        approver_user_id=MANAGER,
        is_overdraft=False,
    )


def _request():
    return ApprovalRequestEntity(
        action="leave_approval",
        target_type="leave_request",
        target_id=str(LEAVE_ID),
        payload={},
        raised_by=EMPLOYEE,
        reviewer_id=MANAGER,
    )


class LeaveRequestHandlerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.leave = _leave()
        self.requests = MagicMock()
        self.requests.get_by_id = AsyncMock(side_effect=lambda *a, **k: self.leave)
        self.requests.sum_pending_paid_hours = AsyncMock(return_value=Decimal("0"))
        self.ledger = MagicMock()
        self.ledger.balance = AsyncMock(return_value=Decimal("100"))
        self.ledger.add_entries = AsyncMock()
        self.holidays = MagicMock()
        # A calendar is entered for the year, with no holiday in the leave.
        self.holidays.list_by_year = AsyncMock(
            return_value=[_holiday(datetime.date(2026, 10, 1))]
        )
        self.users = MagicMock()
        self.employee = SimpleNamespace(
            user_id=EMPLOYEE,
            is_active=True,
            first_name="Lin",
            last_name="Wei",
            preferred_name=None,
        )
        self.users.get_user_by_user_id = AsyncMock(
            side_effect=lambda session, user_id: self.employee
        )
        self.handler = LeaveRequestHandler(
            self.requests,
            self.ledger,
            self.holidays,
            self.users,
            annual_allowance=MagicMock(),
        )
        patcher = patch(
            "backend.leave.leave_request_handler.business_today", return_value=TODAY
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_declares_an_assigned_reviewer_that_cannot_be_changed(self):
        self.assertEqual(self.handler.action, "leave_approval")
        self.assertEqual(self.handler.target_type, "leave_request")
        self.assertEqual(self.handler.subject_type, "leave_request")
        self.assertIsNone(self.handler.review_permission)
        self.assertFalse(self.handler.raiser_may_reassign)
        self.assertEqual(self.handler.raised_event, LeaveEvent.REQUEST_SUBMITTED)
        self.assertEqual(self.handler.decided_event, LeaveEvent.REQUEST_DECIDED)
        self.assertEqual(self.handler.subject_id(_request()), LEAVE_ID)

    async def test_the_reviewer_is_the_manager_stored_on_the_request(self):
        reviewer = await self.handler.assign_reviewer(
            self.session, raised_by=EMPLOYEE, target_id=str(LEAVE_ID), payload={}
        )
        self.assertEqual(reviewer, MANAGER)

    async def test_only_the_owner_raises_it_and_only_while_pending(self):
        await self.handler.check_raise(
            self.session, raised_by=EMPLOYEE, target_id=str(LEAVE_ID), payload={}
        )
        with self.assertRaises(PermissionError):
            await self.handler.check_raise(
                self.session, raised_by=MANAGER, target_id=str(LEAVE_ID), payload={}
            )
        self.leave.status = LeaveRequestStatus.APPROVED
        with self.assertRaises(ValueError):
            await self.handler.check_raise(
                self.session, raised_by=EMPLOYEE, target_id=str(LEAVE_ID), payload={}
            )

    async def test_an_unknown_request_is_refused(self):
        self.leave = None
        with self.assertRaises(ValueError):
            await self.handler.assign_reviewer(
                self.session, raised_by=EMPLOYEE, target_id=str(LEAVE_ID), payload={}
            )

    async def test_events_carry_what_the_request_was_for(self):
        details = await self.handler.event_details(self.session, _request())
        self.assertEqual(details["employeeName"], "Lin Wei")
        self.assertEqual(details["leaveType"], "paid")
        self.assertEqual(details["startDate"], "2026-11-03")
        self.assertEqual(details["endDate"], "2026-11-05")
        self.assertEqual(details["hours"], f"{self.leave.hours:.2f}")

    async def test_nothing_stands_in_the_way_of_approving_it_as_filed(self):
        self.assertEqual(
            await self.handler.problems_at_approval(self.session, _request()), []
        )

    async def test_leave_that_started_this_year_can_still_be_approved(self):
        for start, end in [
            (TODAY - datetime.timedelta(days=1), TODAY + datetime.timedelta(days=1)),
            (datetime.date(2026, 1, 1), datetime.date(2026, 1, 2)),
        ]:
            for leave_type in LeaveRequestType:
                with self.subTest(start=start, leave_type=leave_type):
                    is_exchange = leave_type is LeaveRequestType.EXCHANGE
                    self.holidays.list_by_year.return_value = [
                        _holiday(start + datetime.timedelta(days=n), exchangeable=True)
                        for n in range((end - start).days + 1)
                        if is_exchange
                    ] or [_holiday(OTHER_EXCHANGEABLE_DAY)]
                    self.leave = _leave(
                        leave_type=leave_type,
                        start=start,
                        end=end,
                        hours=Decimal(8 * ((end - start).days + 1))
                        if is_exchange
                        else None,
                    )
                    self.assertEqual(
                        await self.handler.problems_at_approval(
                            self.session, _request()
                        ),
                        [],
                    )

    async def test_leave_that_started_last_year_cannot_be_approved(self):
        # Even when it runs into this year.
        self.leave = _leave(
            start=datetime.date(2025, 12, 31), end=TODAY + datetime.timedelta(days=1)
        )
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("the leave year 2025 is over", problems[0])
        self.assertIn("a leave administrator can adjust the balance", problems[0])

    async def test_sick_leave_from_last_year_is_not_sent_for_an_adjustment(self):
        # Sick leave never touches the balance, so adjusting it would take
        # paid hours away.
        self.leave = _leave(
            leave_type=LeaveRequestType.SICK,
            start=datetime.date(2025, 12, 31),
            end=TODAY,
        )
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("days that have need no adjustment", problems[0])
        self.assertNotIn("administrator", problems[0])

    async def test_leave_that_has_started_is_still_checked_against_the_calendar(self):
        yesterday = TODAY - datetime.timedelta(days=1)
        self.leave = _leave(start=yesterday, end=TODAY)
        self.holidays.list_by_year.return_value = [_holiday(yesterday)]
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("company holidays entered since", problems[0])
        # Yesterday cannot be filed again, so that is not the advice.
        self.assertNotIn("ask for it to be filed again", problems[0])
        self.assertIn("a leave administrator can adjust the balance", problems[0])

    async def test_a_started_exchange_that_lost_its_holiday_is_not_filed_again(self):
        yesterday = TODAY - datetime.timedelta(days=1)
        self.leave = _leave(
            leave_type=LeaveRequestType.EXCHANGE, start=yesterday, end=yesterday
        )
        self.holidays.list_by_year.return_value = [_holiday(yesterday)]
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("no longer exchangeable company holidays", problems[0])
        self.assertNotIn("ask for it to be filed again", problems[0])

    async def test_leave_starting_today_can_still_be_approved(self):
        # Filing for today is allowed, so approving it must be too.
        self.leave = _leave(start=TODAY, end=TODAY)
        self.assertEqual(
            await self.handler.problems_at_approval(self.session, _request()), []
        )

    async def test_a_holiday_entered_since_filing_stops_the_approval(self):
        self.holidays.list_by_year.return_value = [_holiday(START)]
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("company holidays entered since", problems[0])

    async def test_an_exchange_still_on_an_exchangeable_holiday_is_approved(self):
        self.leave = _leave(
            leave_type=LeaveRequestType.EXCHANGE, start=EXCHANGE_DAY, end=EXCHANGE_DAY
        )
        self.holidays.list_by_year.return_value = [
            _holiday(EXCHANGE_DAY, exchangeable=True)
        ]
        self.assertEqual(
            await self.handler.problems_at_approval(self.session, _request()), []
        )

    async def test_an_exchange_whose_day_is_no_longer_exchangeable_is_stopped(self):
        self.leave = _leave(
            leave_type=LeaveRequestType.EXCHANGE, start=EXCHANGE_DAY, end=EXCHANGE_DAY
        )
        self.holidays.list_by_year.return_value = [
            _holiday(EXCHANGE_DAY, exchangeable=False),
            _holiday(OTHER_EXCHANGEABLE_DAY, exchangeable=True),
        ]
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(
            problems,
            [
                "These days are no longer exchangeable company holidays: "
                "2026-11-26. Reject it and ask for it to be filed again."
            ],
        )

    async def test_an_exchange_whose_day_is_no_longer_a_holiday_is_stopped(self):
        self.leave = _leave(
            leave_type=LeaveRequestType.EXCHANGE, start=EXCHANGE_DAY, end=EXCHANGE_DAY
        )
        self.holidays.list_by_year.return_value = [
            _holiday(OTHER_EXCHANGEABLE_DAY, exchangeable=True)
        ]
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn(
            "no longer exchangeable company holidays: 2026-11-26.", problems[0]
        )
        self.assertNotIn(str(OTHER_EXCHANGEABLE_DAY), problems[0])

    async def test_a_year_with_no_holidays_entered_stops_the_approval(self):
        self.holidays.list_by_year.return_value = []
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("have not been entered", problems[0])

    async def test_an_inactive_employee_stops_the_approval(self):
        self.employee.is_active = False
        problems = await self.handler.problems_at_approval(self.session, _request())
        self.assertEqual(len(problems), 1)
        self.assertIn("no longer active", problems[0])

    async def test_approving_writes_the_deduction_and_the_current_overdraft(self):
        # The balance was enough when filed and no longer is.
        self.ledger.balance.return_value = Decimal("10")
        self.requests.sum_pending_paid_hours.return_value = self.leave.hours

        await self.handler.execute(self.session, _request(), actor_id=MANAGER)

        self.assertIs(self.leave.status, LeaveRequestStatus.APPROVED)
        self.assertTrue(self.leave.is_overdraft)
        entries = self.ledger.add_entries.await_args.args[1]
        # A row per working day, each on its own date, all pointing back.
        self.assertEqual(
            [(entry.effective_date, entry.hours) for entry in entries],
            [
                (START, Decimal("-8.00")),
                (START + datetime.timedelta(days=1), Decimal("-8.00")),
                (END, Decimal("-8.00")),
            ],
        )
        for entry in entries:
            self.assertEqual(entry.entry_type, LeaveEntryType.LEAVE_DEDUCTION)
            self.assertEqual(entry.created_by, MANAGER)
            self.assertEqual(entry.source_request_id, LEAVE_ID)

    async def test_a_holiday_inside_the_leave_gets_no_row(self):
        holiday = START + datetime.timedelta(days=1)
        self.holidays.list_by_year.return_value = [_holiday(holiday)]
        self.leave = _leave(hours=Decimal("16.00"))

        await self.handler.execute(self.session, _request(), actor_id=MANAGER)

        entries = self.ledger.add_entries.await_args.args[1]
        self.assertEqual([entry.effective_date for entry in entries], [START, END])
        self.assertEqual(sum(entry.hours for entry in entries), Decimal("-16.00"))

    async def test_days_that_do_not_add_up_to_the_request_write_nothing(self):
        """The check before approval compares the same totals, so this only
        fires if the calendar moved between them; writing days that disagree
        with the request would leave the ledger and the request apart."""
        self.leave = _leave(hours=Decimal("16.00"))

        with self.assertRaises(ValueError):
            await self.handler.execute(self.session, _request(), actor_id=MANAGER)

        self.ledger.add_entries.assert_not_awaited()

    async def test_approving_sick_leave_writes_no_ledger_row(self):
        self.leave = _leave(leave_type=LeaveRequestType.SICK)

        await self.handler.execute(self.session, _request(), actor_id=MANAGER)

        self.assertIs(self.leave.status, LeaveRequestStatus.APPROVED)
        self.assertFalse(self.leave.is_overdraft)
        self.ledger.add_entries.assert_not_awaited()

    async def test_rejecting_and_withdrawing_close_it_as_such(self):
        await self.handler.revert(
            self.session, _request(), ApprovalRequestStatus.REJECTED
        )
        self.assertIs(self.leave.status, LeaveRequestStatus.REJECTED)

        self.leave = _leave()
        await self.handler.revert(
            self.session, _request(), ApprovalRequestStatus.WITHDRAWN
        )
        self.assertIs(self.leave.status, LeaveRequestStatus.WITHDRAWN)


if __name__ == "__main__":
    unittest.main()
