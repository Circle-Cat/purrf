"""Request reads the submission checks depend on.

The overlap query is the one that has to be exactly right: it is what stops the
same day being deducted twice, and by the time a duplicate is noticed both
deductions are already ledger rows that cannot be edited.
"""

import datetime
from decimal import Decimal

from backend.common.leave_enums import LeaveRequestStatus, LeaveRequestType
from backend.common.mentorship_enums import CommunicationMethod
from backend.entity.leave_request_entity import LeaveRequestEntity
from backend.entity.users_entity import UsersEntity
from backend.repository.leave_request_repository import LeaveRequestRepository
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)


def _make_user() -> UsersEntity:
    return UsersEntity(
        first_name="U",
        last_name="Ser",
        timezone="Asia/Shanghai",
        timezone_updated_at=datetime.datetime.now(datetime.timezone.utc),
        communication_channel=CommunicationMethod.EMAIL,
        is_active=True,
        updated_timestamp=datetime.datetime.now(datetime.timezone.utc),
    )


class TestLeaveRequestRepository(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repository = LeaveRequestRepository()
        self.employee = _make_user()
        self.colleague = _make_user()
        self.manager = _make_user()
        await self.insert_entities([self.employee, self.colleague, self.manager])

    def _request(
        self,
        start,
        end,
        status=LeaveRequestStatus.PENDING,
        request_type=LeaveRequestType.PAID,
        hours="8.00",
        user=None,
    ):
        return LeaveRequestEntity(
            user_id=(user or self.employee).user_id,
            type=request_type,
            start_date=start,
            end_date=end,
            hours=Decimal(hours),
            status=status,
            approver_user_id=self.manager.user_id,
        )

    async def test_a_new_request_comes_back_with_an_id(self):
        request = await self.repository.add(
            self.session,
            self._request(datetime.date(2026, 8, 13), datetime.date(2026, 8, 13)),
        )

        self.assertIsNotNone(request.leave_request_id)

    async def test_a_pending_request_on_the_same_day_is_an_overlap(self):
        await self.insert_entities([
            self._request(datetime.date(2026, 8, 13), datetime.date(2026, 8, 15))
        ])

        clashes = await self.repository.list_overlapping(
            self.session,
            self.employee.user_id,
            datetime.date(2026, 8, 15),
            datetime.date(2026, 8, 17),
        )

        self.assertEqual(len(clashes), 1)

    async def test_an_approved_request_is_an_overlap_too(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                status=LeaveRequestStatus.APPROVED,
            )
        ])

        clashes = await self.repository.list_overlapping(
            self.session,
            self.employee.user_id,
            datetime.date(2026, 8, 13),
            datetime.date(2026, 8, 13),
        )

        self.assertEqual(len(clashes), 1)

    async def test_a_request_that_went_nowhere_is_not_an_overlap(self):
        """Rejected and withdrawn requests deducted nothing, so those days are
        free again. Treating them as clashes would lock somebody out of a day
        they never took."""
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                status=LeaveRequestStatus.REJECTED,
            ),
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                status=LeaveRequestStatus.WITHDRAWN,
            ),
        ])

        clashes = await self.repository.list_overlapping(
            self.session,
            self.employee.user_id,
            datetime.date(2026, 8, 13),
            datetime.date(2026, 8, 13),
        )

        self.assertEqual(clashes, [])

    async def test_a_request_ending_the_day_before_does_not_overlap(self):
        await self.insert_entities([
            self._request(datetime.date(2026, 8, 11), datetime.date(2026, 8, 12))
        ])

        clashes = await self.repository.list_overlapping(
            self.session,
            self.employee.user_id,
            datetime.date(2026, 8, 13),
            datetime.date(2026, 8, 14),
        )

        self.assertEqual(clashes, [])

    async def test_an_exchange_blocks_leave_over_the_same_day(self):
        """An exchange says "I am at work that day" and leave says the
        opposite. Both are requests, and the day cannot be both."""
        await self.insert_entities([
            self._request(
                datetime.date(2026, 10, 1),
                datetime.date(2026, 10, 1),
                request_type=LeaveRequestType.EXCHANGE,
            )
        ])

        clashes = await self.repository.list_overlapping(
            self.session,
            self.employee.user_id,
            datetime.date(2026, 9, 30),
            datetime.date(2026, 10, 2),
        )

        self.assertEqual(len(clashes), 1)

    async def test_somebody_elses_request_is_not_an_overlap(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                user=self.colleague,
            )
        ])

        clashes = await self.repository.list_overlapping(
            self.session,
            self.employee.user_id,
            datetime.date(2026, 8, 13),
            datetime.date(2026, 8, 13),
        )

        self.assertEqual(clashes, [])

    async def test_pending_paid_hours_are_the_ones_held_back(self):
        """A pending request writes nothing to the ledger, so the balance has
        to hold its hours back separately or the same hours can be spent
        twice over."""
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13), datetime.date(2026, 8, 13), hours="8.00"
            ),
            self._request(
                datetime.date(2026, 8, 20), datetime.date(2026, 8, 20), hours="4.00"
            ),
        ])

        held = await self.repository.sum_pending_paid_hours(
            self.session, self.employee.user_id
        )

        self.assertEqual(held, Decimal("12.00"))

    async def test_sick_leave_holds_nothing_back(self):
        """It does not touch the balance at all, so reserving against it would
        take hours away from somebody who is owed them."""
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                request_type=LeaveRequestType.SICK,
                hours="8.00",
            )
        ])

        held = await self.repository.sum_pending_paid_hours(
            self.session, self.employee.user_id
        )

        self.assertEqual(held, Decimal("0.00"))

    async def test_an_approved_request_holds_nothing_back(self):
        """Once approved its hours are in the ledger. Counting them here as
        well would deduct them twice."""
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                status=LeaveRequestStatus.APPROVED,
            )
        ])

        held = await self.repository.sum_pending_paid_hours(
            self.session, self.employee.user_id
        )

        self.assertEqual(held, Decimal("0.00"))

    async def test_nothing_pending_holds_back_zero_not_none(self):
        held = await self.repository.sum_pending_paid_hours(
            self.session, self.employee.user_id
        )

        self.assertEqual(held, Decimal("0.00"))

    async def test_batch_defaults_to_zero_for_users_without_pending_paid_hours(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 14),
                hours="16.00",
                user=self.employee,
            ),
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, [self.employee.user_id, self.colleague.user_id]
        )

        self.assertEqual(
            totals,
            {
                self.employee.user_id: Decimal("16.00"),
                self.colleague.user_id: Decimal("0.00"),
            },
        )

    async def test_batch_sums_multiple_pending_paid_requests_per_person(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13), datetime.date(2026, 8, 14), hours="8.00"
            ),
            self._request(
                datetime.date(2026, 8, 20), datetime.date(2026, 8, 20), hours="4.50"
            ),
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, [self.employee.user_id]
        )

        self.assertEqual(totals, {self.employee.user_id: Decimal("12.50")})

    async def test_batch_keeps_each_persons_pending_hours_separate(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 14),
                hours="16.00",
                user=self.employee,
            ),
            self._request(
                datetime.date(2026, 8, 20),
                datetime.date(2026, 8, 20),
                hours="6.00",
                user=self.colleague,
            ),
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, [self.employee.user_id, self.colleague.user_id]
        )

        self.assertEqual(
            totals,
            {
                self.employee.user_id: Decimal("16.00"),
                self.colleague.user_id: Decimal("6.00"),
            },
        )

    async def test_batch_excludes_sick_and_exchange_requests(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                request_type=LeaveRequestType.SICK,
                hours="8.00",
            ),
            self._request(
                datetime.date(2026, 8, 14),
                datetime.date(2026, 8, 14),
                request_type=LeaveRequestType.EXCHANGE,
                hours="8.00",
            ),
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, [self.employee.user_id]
        )

        self.assertEqual(totals, {self.employee.user_id: Decimal("0.00")})

    async def test_batch_excludes_approved_rejected_and_withdrawn_requests(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                status=LeaveRequestStatus.APPROVED,
                hours="8.00",
            ),
            self._request(
                datetime.date(2026, 8, 14),
                datetime.date(2026, 8, 14),
                status=LeaveRequestStatus.REJECTED,
                hours="8.00",
            ),
            self._request(
                datetime.date(2026, 8, 15),
                datetime.date(2026, 8, 15),
                status=LeaveRequestStatus.WITHDRAWN,
                hours="8.00",
            ),
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, [self.employee.user_id]
        )

        self.assertEqual(totals, {self.employee.user_id: Decimal("0.00")})

    async def test_batch_returns_empty_dict_for_empty_user_ids(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13), datetime.date(2026, 8, 13), hours="8.00"
            )
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, []
        )

        self.assertEqual(totals, {})

    async def test_batch_only_returns_requested_user_ids(self):
        await self.insert_entities([
            self._request(
                datetime.date(2026, 8, 13),
                datetime.date(2026, 8, 13),
                hours="8.00",
                user=self.employee,
            ),
            self._request(
                datetime.date(2026, 8, 14),
                datetime.date(2026, 8, 14),
                hours="4.00",
                user=self.colleague,
            ),
        ])

        totals = await self.repository.sum_pending_paid_hours_by_user_ids(
            self.session, [self.employee.user_id]
        )

        self.assertEqual(totals, {self.employee.user_id: Decimal("8.00")})
        self.assertNotIn(self.colleague.user_id, totals)

    async def test_a_persons_own_requests_come_back_newest_first(self):
        await self.insert_entities([
            self._request(datetime.date(2026, 8, 13), datetime.date(2026, 8, 13)),
            self._request(datetime.date(2026, 9, 1), datetime.date(2026, 9, 1)),
            self._request(
                datetime.date(2026, 7, 1),
                datetime.date(2026, 7, 1),
                user=self.colleague,
            ),
        ])

        requests = await self.repository.list_for_user(
            self.session, self.employee.user_id
        )

        self.assertEqual(
            [request.start_date for request in requests],
            [datetime.date(2026, 9, 1), datetime.date(2026, 8, 13)],
        )

    async def test_an_approver_sees_only_what_is_waiting_on_them(self):
        other_manager = _make_user()
        await self.insert_entities([other_manager])
        waiting = self._request(datetime.date(2026, 8, 13), datetime.date(2026, 8, 13))
        decided = self._request(
            datetime.date(2026, 9, 1),
            datetime.date(2026, 9, 1),
            status=LeaveRequestStatus.APPROVED,
        )
        elsewhere = self._request(datetime.date(2026, 9, 2), datetime.date(2026, 9, 2))
        elsewhere.approver_user_id = other_manager.user_id
        await self.insert_entities([waiting, decided, elsewhere])

        queue = await self.repository.list_for_approver(
            self.session, self.manager.user_id, [LeaveRequestStatus.PENDING]
        )

        self.assertEqual(
            [request.leave_request_id for request in queue],
            [waiting.leave_request_id],
        )

    async def test_approvers_with_pending_names_only_those_still_waited_on(self):
        decided_manager = _make_user()
        idle_manager = _make_user()
        await self.insert_entities([decided_manager, idle_manager])
        waiting = self._request(datetime.date(2026, 8, 13), datetime.date(2026, 8, 13))
        decided = self._request(
            datetime.date(2026, 9, 1),
            datetime.date(2026, 9, 1),
            status=LeaveRequestStatus.APPROVED,
        )
        decided.approver_user_id = decided_manager.user_id
        also_waiting = self._request(
            datetime.date(2026, 9, 2), datetime.date(2026, 9, 2)
        )
        await self.insert_entities([waiting, decided, also_waiting])

        owed = await self.repository.approvers_with_pending(
            self.session,
            [self.manager.user_id, decided_manager.user_id, idle_manager.user_id],
        )

        self.assertEqual(owed, {self.manager.user_id})

    async def test_approvers_with_pending_of_nobody_is_empty(self):
        await self.insert_entities([
            self._request(datetime.date(2026, 8, 13), datetime.date(2026, 8, 13))
        ])

        self.assertEqual(
            await self.repository.approvers_with_pending(self.session, []), set()
        )


class TestFilingLock(BaseRepositoryTestLib):
    """The lock that makes two filings by one person wait for each other.

    Two sessions racing cannot be staged inside this test's single outer
    transaction, so what is asserted is that the lock is really held, on this
    person, until the transaction ends.
    """

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repository = LeaveRequestRepository()

    async def _held_advisory_locks(self):
        from sqlalchemy import text

        rows = await self.session.execute(
            text(
                "SELECT classid, objid FROM pg_locks "
                "WHERE locktype = 'advisory' AND pid = pg_backend_pid() AND granted"
            )
        )
        return {(int(classid), int(objid)) for classid, objid in rows.all()}

    async def test_the_lock_is_held_on_this_person(self):
        await self.repository.lock_filing(self.session, 4242)

        self.assertIn((0x4C454156, 4242), await self._held_advisory_locks())

    async def test_only_this_person_is_locked(self):
        await self.repository.lock_filing(self.session, 4242)

        held = await self._held_advisory_locks()
        self.assertIn((0x4C454156, 4242), held)
        self.assertNotIn((0x4C454156, 4243), held)


class TestGetByIdLocking(BaseRepositoryTestLib):
    """Whether the read that precedes a decision holds the row.

    The lock is what stops one request being settled twice, and a missing one
    is invisible: every test that runs a decision on its own still passes. So
    the SQL actually sent is what is asserted here, rather than the outcome.
    """

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repository = LeaveRequestRepository()
        self.employee = _make_user()
        self.manager = _make_user()
        await self.insert_entities([self.employee, self.manager])
        self.request = LeaveRequestEntity(
            user_id=self.employee.user_id,
            type=LeaveRequestType.PAID,
            start_date=datetime.date(2026, 8, 13),
            end_date=datetime.date(2026, 8, 13),
            hours=Decimal("8.00"),
            status=LeaveRequestStatus.PENDING,
            approver_user_id=self.manager.user_id,
            is_overdraft=False,
            is_late_notice=False,
        )
        await self.insert_entities([self.request])

    async def _sql_of_get_by_id(self, **kwargs) -> list[str]:
        """Every statement the call sends, compiled for Postgres."""
        from sqlalchemy import event
        from sqlalchemy.dialects import postgresql

        captured = []

        def capture(conn, clauseelement, multiparams, params, execution_options):
            captured.append(clauseelement)

        event.listen(self.connection.sync_connection, "before_execute", capture)
        try:
            await self.repository.get_by_id(
                self.session, self.request.leave_request_id, **kwargs
            )
        finally:
            event.remove(self.connection.sync_connection, "before_execute", capture)

        return [
            str(statement.compile(dialect=postgresql.dialect()))
            for statement in captured
        ]

    async def test_the_read_a_decision_makes_locks_the_row(self):
        """Without FOR UPDATE a second decider reads the same pending row and
        passes the same check, and an approval writes a second deduction onto
        an append-only ledger."""
        sqls = await self._sql_of_get_by_id(for_update=True)

        self.assertTrue(
            any("FOR UPDATE" in sql for sql in sqls),
            f"Expected FOR UPDATE when for_update=True. Got: {sqls}",
        )

    async def test_a_plain_read_takes_no_lock(self):
        """Locking by default would make every reader of a request wait behind
        whoever is deciding it."""
        sqls = await self._sql_of_get_by_id()

        self.assertFalse(
            any("FOR UPDATE" in sql for sql in sqls),
            f"Expected no FOR UPDATE by default. Got: {sqls}",
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
