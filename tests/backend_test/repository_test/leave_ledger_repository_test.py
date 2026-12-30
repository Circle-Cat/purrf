"""Ledger reads the accrual engine depends on, and what the database refuses.

Every query here has a filter that is silent when it is wrong: a sum that
counts one type too many quietly changes everyone's entitlement, and a sum that
forgets the year stops the engine dead for a whole year. The database-level
cases at the bottom pin what the ledger accepts and the jobs' lock.
"""

import datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.common.mentorship_enums import CommunicationMethod
from backend.common.leave_enums import (
    LeaveEntryType,
    LeaveRegion,
    LeaveRequestStatus,
    LeaveRequestType,
)
from backend.entity.leave_ledger_entity import LeaveLedgerEntity

# Imported for its side effect only: a ledger row's source_request_id points at
# leave_request, and SQLAlchemy cannot configure the ledger mapper until that
# table is in the registry. Production imports every entity at startup, so this
# only bites a test that names one of them.
from backend.entity.leave_request_entity import LeaveRequestEntity
from backend.entity.users_entity import UsersEntity
from backend.repository.leave_ledger_repository import LeaveLedgerRepository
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


class TestLeaveLedgerRepository(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repository = LeaveLedgerRepository()
        self.user = _make_user()
        self.other_user = _make_user()
        await self.insert_entities([self.user, self.other_user])

    def _entry(self, entry_type, hours, day, user=None, annual_hours=(0, 80)):
        # A level change has to carry both entitlements; nothing else may.
        is_level_change = entry_type == LeaveEntryType.LEVEL_CHANGE
        return LeaveLedgerEntity(
            user_id=(user or self.user).user_id,
            entry_type=entry_type,
            hours=Decimal(hours),
            effective_date=day,
            annual_hours_before=annual_hours[0] if is_level_change else None,
            annual_hours_after=annual_hours[1] if is_level_change else None,
        )

    async def test_the_engine_sum_counts_only_what_the_engine_granted(self):
        """An opening balance keyed in by hand sits alongside the accrual, not
        inside it. Counting it here would cancel out the hours it was meant to
        accompany, and nothing would report that."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
            ),
            self._entry(
                LeaveEntryType.MANUAL_ADJUSTMENT, "40.00", datetime.date(2026, 3, 2)
            ),
            self._entry(
                LeaveEntryType.EXCHANGE_CREDIT, "8.00", datetime.date(2026, 3, 3)
            ),
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-8.00", datetime.date(2026, 3, 4)
            ),
            self._entry(
                LeaveEntryType.CARRYOVER_FORFEIT, "-20.00", datetime.date(2026, 3, 6)
            ),
            self._entry(LeaveEntryType.LEVEL_CHANGE, "0.00", datetime.date(2026, 3, 7)),
        ])

        granted = await self.repository.sum_weekly_accrual(
            self.session, self.user.user_id, 2026
        )

        self.assertEqual(granted, Decimal("1.54"))

    async def test_the_engine_sum_counts_only_the_year_asked_for(self):
        """The target resets every January while the ledger keeps accumulating.
        A sum across years compares this January's target against last year's
        whole entitlement, goes negative, and pays nothing for the entire year
        without raising anything."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "80.00", datetime.date(2026, 12, 31)
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2027, 1, 8)
            ),
        ])

        granted = await self.repository.sum_weekly_accrual(
            self.session, self.user.user_id, 2027
        )

        self.assertEqual(granted, Decimal("1.54"))

    async def test_the_engine_sum_is_per_person(self):
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "80.00",
                datetime.date(2026, 3, 1),
                user=self.other_user,
            ),
        ])

        granted = await self.repository.sum_weekly_accrual(
            self.session, self.user.user_id, 2026
        )

        self.assertEqual(granted, Decimal("1.54"))

    async def test_an_empty_ledger_sums_to_zero_rather_than_none(self):
        """The arithmetic subtracts this from a target, so None would raise
        rather than pay a first week."""
        granted = await self.repository.sum_weekly_accrual(
            self.session, self.user.user_id, 2026
        )

        self.assertEqual(granted, Decimal("0.00"))

    async def test_a_balance_is_every_row_regardless_of_type(self):
        """There is no balance column and no second source of truth, so this
        sum must not filter by type at all -- which is why a level change
        carries no hours."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "80.00", datetime.date(2026, 12, 31)
            ),
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-8.00", datetime.date(2026, 5, 6)
            ),
            self._entry(
                LeaveEntryType.MANUAL_ADJUSTMENT, "40.00", datetime.date(2026, 1, 2)
            ),
            self._entry(
                LeaveEntryType.CARRYOVER_FORFEIT, "-20.00", datetime.date(2025, 12, 31)
            ),
            self._entry(LeaveEntryType.LEVEL_CHANGE, "0.00", datetime.date(2026, 7, 1)),
        ])

        balance = await self.repository.balance(self.session, self.user.user_id)

        self.assertEqual(balance, Decimal("92.00"))

    async def test_a_balance_can_be_asked_for_as_it_stood_on_a_date(self):
        """What the carryover trim cuts is the overshoot a year ended with, so
        it has to ask what the balance was on 31 December. Two rows can already
        sit between that and the balance now by the time the close runs: the
        new year's first weekly accrual, and leave approved in December for a
        January date."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "80.00", datetime.date(2026, 12, 31)
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2027, 1, 1)
            ),
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-8.00", datetime.date(2027, 1, 4)
            ),
        ])

        at_year_end = await self.repository.balance(
            self.session, self.user.user_id, on_or_before=datetime.date(2026, 12, 31)
        )
        now = await self.repository.balance(self.session, self.user.user_id)

        self.assertEqual(at_year_end, Decimal("80.00"))
        self.assertEqual(now, Decimal("73.54"))

    async def test_only_deductions_inside_the_year_count_as_taken(self):
        """An exchange credit and an opening balance are not leave taken, and a
        figure summed across years would say somebody spent this year what they
        spent over their whole employment."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-8.00", datetime.date(2026, 5, 6)
            ),
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-16.00", datetime.date(2026, 7, 1)
            ),
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-40.00", datetime.date(2025, 3, 2)
            ),
            self._entry(
                LeaveEntryType.EXCHANGE_CREDIT, "8.00", datetime.date(2026, 6, 1)
            ),
            self._entry(
                LeaveEntryType.MANUAL_ADJUSTMENT, "-8.00", datetime.date(2026, 2, 1)
            ),
        ])

        taken = await self.repository.sum_deductions_for_year(
            self.session, self.user.user_id, 2026
        )

        self.assertEqual(taken, Decimal("-24.00"))

    async def test_a_year_with_nothing_taken_is_zero_not_none(self):
        taken = await self.repository.sum_deductions_for_year(
            self.session, self.user.user_id, 2026
        )

        self.assertEqual(taken, Decimal("0.00"))

    async def test_balances_come_back_per_person_in_one_read(self):
        """An approver's queue needs a balance for everybody in it, and one
        query per row would grow with the queue."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "80.00", datetime.date(2026, 3, 1)
            ),
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-8.00", datetime.date(2026, 5, 6)
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "40.00",
                datetime.date(2026, 3, 1),
                user=self.other_user,
            ),
        ])

        balances = await self.repository.balances_by_user_ids(
            self.session, [self.user.user_id, self.other_user.user_id]
        )

        self.assertEqual(balances[self.user.user_id], Decimal("72.00"))
        self.assertEqual(balances[self.other_user.user_id], Decimal("40.00"))

    async def test_a_person_with_no_rows_is_left_out_rather_than_guessed_at(self):
        """Absent and zero are different questions, and only the caller knows
        which answer it wants."""
        balances = await self.repository.balances_by_user_ids(
            self.session, [self.user.user_id]
        )

        self.assertEqual(balances, {})

    async def test_asking_for_nobody_does_not_query(self):
        balances = await self.repository.balances_by_user_ids(self.session, [])

        self.assertEqual(balances, {})

    async def test_a_balance_may_be_negative(self):
        """An L1 has no entitlement and may still take paid leave, so sitting
        in the red is expected rather than a fault to clamp away."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.LEAVE_DEDUCTION, "-16.00", datetime.date(2026, 5, 6)
            )
        ])

        balance = await self.repository.balance(self.session, self.user.user_id)

        self.assertEqual(balance, Decimal("-16.00"))

    async def test_level_changes_come_back_oldest_first_with_their_hours(self):
        await self.insert_entities([
            self._entry(
                LeaveEntryType.LEVEL_CHANGE,
                "0.00",
                datetime.date(2026, 7, 1),
                annual_hours=(0, 80),
            ),
            self._entry(
                LeaveEntryType.LEVEL_CHANGE,
                "0.00",
                datetime.date(2026, 3, 2),
                annual_hours=(80, 0),
            ),
        ])

        changes = await self.repository.list_level_changes(
            self.session, self.user.user_id
        )

        self.assertEqual(
            [
                (c.effective_date, c.annual_hours_before, c.annual_hours_after)
                for c in changes
            ],
            [(datetime.date(2026, 3, 2), 80, 0), (datetime.date(2026, 7, 1), 0, 80)],
        )

    async def test_level_changes_include_those_after_the_year(self):
        """A settlement run late, after a 1 January promotion, has to see that
        change to know the closing year was at the lower entitlement."""
        await self.insert_entities([
            self._entry(LeaveEntryType.LEVEL_CHANGE, "0.00", datetime.date(2027, 1, 1))
        ])

        changes = await self.repository.list_level_changes(
            self.session, self.user.user_id
        )

        self.assertEqual(
            [c.effective_date for c in changes], [datetime.date(2027, 1, 1)]
        )

    async def test_level_changes_are_only_this_persons_level_change_rows(self):
        """Almost everybody has none. Another type of row, or somebody else's
        change, must not read as one."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
            ),
            self._entry(
                LeaveEntryType.LEVEL_CHANGE,
                "0.00",
                datetime.date(2026, 7, 1),
                self.other_user,
            ),
        ])

        changes = await self.repository.list_level_changes(
            self.session, self.user.user_id
        )

        self.assertEqual(changes, [])

    async def test_a_level_change_without_its_hours_is_refused(self):
        """The check constraint behind "a change can always be recomputed":
        the arithmetic has no fallback for a change of unknown size."""
        with self.assertRaises(IntegrityError):
            await self.repository.add_entries(
                self.session,
                [
                    LeaveLedgerEntity(
                        user_id=self.user.user_id,
                        entry_type=LeaveEntryType.LEVEL_CHANGE,
                        hours=Decimal("0.00"),
                        effective_date=datetime.date(2026, 7, 1),
                    )
                ],
            )

    async def test_a_row_is_read_back_by_its_id(self):
        entry = self._entry(
            LeaveEntryType.MANUAL_ADJUSTMENT, "8.00", datetime.date(2026, 3, 1)
        )
        await self.repository.add_entries(self.session, [entry])

        found = await self.repository.get_by_id(self.session, entry.leave_ledger_id)

        self.assertEqual(found.user_id, self.user.user_id)
        self.assertEqual(found.hours, Decimal("8.00"))

    async def test_an_unknown_id_reads_as_none(self):
        self.assertIsNone(await self.repository.get_by_id(self.session, 987654))

    async def test_entries_are_written_without_being_committed(self):
        """The caller owns the transaction: a job writes for many people and
        either the whole run lands or none of it does."""
        await self.repository.add_entries(
            self.session,
            [
                self._entry(
                    LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
                )
            ],
        )

        self.assertEqual(
            await self.repository.sum_weekly_accrual(
                self.session, self.user.user_id, 2026
            ),
            Decimal("1.54"),
        )

    async def test_a_second_accrual_on_one_day_is_stored(self):
        """A job run again the same day pays only what became owed since, as a
        second row. The database must take it: refusing it failed the whole
        run, and an annual close that hit it could never complete."""
        await self.repository.add_entries(
            self.session,
            [
                self._entry(
                    LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
                ),
                self._entry(
                    LeaveEntryType.WEEKLY_ACCRUAL, "0.31", datetime.date(2026, 3, 1)
                ),
            ],
        )

        self.assertEqual(
            await self.repository.sum_weekly_accrual(
                self.session, self.user.user_id, 2026
            ),
            Decimal("1.85"),
        )

    async def test_the_jobs_lock_is_held_until_the_transaction_ends(self):
        """What keeps two runs at once from both paying the same difference."""
        await self.repository.lock_jobs(self.session)

        rows = await self.session.execute(
            text(
                "SELECT classid, objid FROM pg_locks "
                "WHERE locktype = 'advisory' AND pid = pg_backend_pid() AND granted"
            )
        )
        self.assertIn((0x4C4A4F42, 0), {(int(c), int(o)) for c, o in rows.all()})

    async def test_a_level_may_change_twice_in_one_day(self):
        """A level raised and put back inside one day is two real events;
        rejecting the second would drop an event. They come back in the order they
        were written, since the later one is where the level ended up."""
        await self.repository.add_entries(
            self.session,
            [
                self._entry(
                    LeaveEntryType.LEVEL_CHANGE,
                    "0.00",
                    datetime.date(2026, 7, 1),
                    annual_hours=(0, 80),
                ),
                self._entry(
                    LeaveEntryType.LEVEL_CHANGE,
                    "0.00",
                    datetime.date(2026, 7, 1),
                    annual_hours=(80, 0),
                ),
            ],
        )

        changes = await self.repository.list_level_changes(
            self.session, self.user.user_id
        )

        self.assertEqual(
            [(c.annual_hours_before, c.annual_hours_after) for c in changes],
            [(0, 80), (80, 0)],
        )

    async def test_list_lines_returns_entries_in_reverse_chronological_order(self):
        """list_lines returns all rows for a user in reverse chronological order
        by effective_date and leave_ledger_id."""
        # Insert entries in random date order to verify sorting
        entry1 = self._entry(
            LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 1, 1)
        )
        entry2 = self._entry(
            LeaveEntryType.LEAVE_DEDUCTION, "-8.00", datetime.date(2026, 6, 1)
        )
        # Two entries on the same day to verify ID secondary ordering
        entry3_first = self._entry(
            LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
        )
        entry3_second = self._entry(
            LeaveEntryType.MANUAL_ADJUSTMENT, "40.00", datetime.date(2026, 3, 1)
        )

        await self.insert_entities([entry1, entry2, entry3_first, entry3_second])

        entries = await self.repository.list_lines(self.session, self.user.user_id)

        # Assert total count
        self.assertEqual(len(entries), 4)

        # Assert reverse chronological order by date: Jun 1 -> Mar 1 -> Mar 1 -> Jan 1
        self.assertEqual(entries[0].effective_date, datetime.date(2026, 6, 1))
        self.assertEqual(entries[1].effective_date, datetime.date(2026, 3, 1))
        self.assertEqual(entries[2].effective_date, datetime.date(2026, 3, 1))
        self.assertEqual(entries[3].effective_date, datetime.date(2026, 1, 1))

        # Assert same-day tie-breaker orders by leave_ledger_id descending (newer row first)
        self.assertGreater(entries[1].leave_ledger_id, entries[2].leave_ledger_id)
        self.assertEqual(entries[1].entry_type, LeaveEntryType.MANUAL_ADJUSTMENT)
        self.assertEqual(entries[2].entry_type, LeaveEntryType.WEEKLY_ACCRUAL)

    async def test_list_lines_filters_by_user_id(self):
        """list_lines only returns rows belonging to the specified user and returns
        an empty list for a user with no ledger entries."""
        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "80.00",
                datetime.date(2026, 3, 1),
                user=self.other_user,
            ),
        ])

        # Assert querying one user isolates their records from others
        user_entries = await self.repository.list_lines(self.session, self.user.user_id)
        self.assertEqual(len(user_entries), 1)
        self.assertEqual(user_entries[0].hours, Decimal("1.54"))

        # Assert querying a user with no ledger rows returns [] rather than None
        empty_user = _make_user()
        await self.insert_entities([empty_user])

        empty_entries = await self.repository.list_lines(
            self.session, empty_user.user_id
        )
        self.assertEqual(empty_entries, [])

    async def test_list_and_count_lines_no_rows(self):
        """No rows in DB returns [] and count 0."""
        entries = await self.repository.list_lines(self.session)
        count = await self.repository.count_lines(self.session)
        self.assertEqual(entries, [])
        self.assertEqual(count, 0)

    async def test_list_lines_unfiltered_returns_all_users_newest_first(self):
        """user_id=None returns every user's rows, newest first."""
        third_user = _make_user()
        await self.insert_entities([third_user])

        e1 = self._entry(
            LeaveEntryType.WEEKLY_ACCRUAL,
            "1.54",
            datetime.date(2026, 1, 1),
            user=self.user,
        )
        e2 = self._entry(
            LeaveEntryType.WEEKLY_ACCRUAL,
            "1.54",
            datetime.date(2026, 2, 1),
            user=self.other_user,
        )
        e3 = self._entry(
            LeaveEntryType.WEEKLY_ACCRUAL,
            "1.54",
            datetime.date(2026, 3, 1),
            user=third_user,
        )
        await self.insert_entities([e1, e2, e3])

        entries = await self.repository.list_lines(self.session, user_id=None)
        count = await self.repository.count_lines(self.session, user_id=None)

        self.assertEqual(len(entries), 3)
        self.assertEqual(count, 3)
        self.assertEqual(entries[0].user_id, third_user.user_id)
        self.assertEqual(entries[1].user_id, self.other_user.user_id)
        self.assertEqual(entries[2].user_id, self.user.user_id)

    async def test_list_and_count_lines_filtered_by_user_id(self):
        """userId specified isolates rows AND filtered count."""
        third_user = _make_user()
        await self.insert_entities([third_user])

        await self.insert_entities([
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "1.54",
                datetime.date(2026, 1, 1),
                user=self.user,
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "1.54",
                datetime.date(2026, 2, 1),
                user=self.user,
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "1.54",
                datetime.date(2026, 1, 1),
                user=self.other_user,
            ),
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL,
                "1.54",
                datetime.date(2026, 1, 1),
                user=third_user,
            ),
        ])

        entries = await self.repository.list_lines(
            self.session, user_id=self.user.user_id
        )
        count = await self.repository.count_lines(
            self.session, user_id=self.user.user_id
        )

        self.assertEqual(len(entries), 2)
        self.assertEqual(count, 2)
        self.assertTrue(all(e.user_id == self.user.user_id for e in entries))

    async def test_list_lines_stable_secondary_sort_on_same_date(self):
        """Two rows on same effective_date ordered by leave_ledger_id desc."""
        e1 = self._entry(
            LeaveEntryType.WEEKLY_ACCRUAL, "1.54", datetime.date(2026, 3, 1)
        )
        e2 = self._entry(
            LeaveEntryType.MANUAL_ADJUSTMENT, "5.00", datetime.date(2026, 3, 1)
        )
        await self.insert_entities([e1, e2])

        entries = await self.repository.list_lines(
            self.session, user_id=self.user.user_id
        )
        self.assertEqual(len(entries), 2)
        self.assertGreater(entries[0].leave_ledger_id, entries[1].leave_ledger_id)
        self.assertEqual(entries[0].entry_type, LeaveEntryType.MANUAL_ADJUSTMENT)

    async def test_list_lines_pagination_union_has_no_duplicates(self):
        """5 rows, pageSize=2 -> page 1, 2, 3 cover all 5 rows without overlaps."""
        rows = [
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.00", datetime.date(2026, 1, i)
            )
            for i in range(1, 6)
        ]
        await self.insert_entities(rows)

        page1 = await self.repository.list_lines(self.session, limit=2, offset=0)
        page2 = await self.repository.list_lines(self.session, limit=2, offset=2)
        page3 = await self.repository.list_lines(self.session, limit=2, offset=4)

        self.assertEqual(len(page1), 2)
        self.assertEqual(len(page2), 2)
        self.assertEqual(len(page3), 1)

        all_ids = [e.leave_ledger_id for e in (page1 + page2 + page3)]
        self.assertEqual(len(all_ids), 5)
        self.assertEqual(len(set(all_ids)), 5)

    async def test_list_lines_page_beyond_end_returns_empty(self):
        """Asking for page 4 of a 5-row result returns [] with real count 5."""
        rows = [
            self._entry(
                LeaveEntryType.WEEKLY_ACCRUAL, "1.00", datetime.date(2026, 1, i)
            )
            for i in range(1, 6)
        ]
        await self.insert_entities(rows)

        entries = await self.repository.list_lines(self.session, limit=2, offset=6)
        count = await self.repository.count_lines(self.session)

        self.assertEqual(entries, [])
        self.assertEqual(count, 5)


class TestLedgerLines(BaseRepositoryTestLib):
    """A request's days are stored a row each and listed as one line."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.repository = LeaveLedgerRepository()
        self.user = _make_user()
        await self.insert_entities([self.user])

    async def _request_days(self, days, hours="-8.00"):
        """An approved request and its per-day deduction rows."""
        request = LeaveRequestEntity(
            user_id=self.user.user_id,
            type=LeaveRequestType.PAID,
            start_date=days[0],
            end_date=days[-1],
            hours=Decimal(hours).copy_abs() * len(days),
            status=LeaveRequestStatus.APPROVED,
            approver_user_id=self.user.user_id,
            is_overdraft=False,
            is_late_notice=False,
        )
        await self.insert_entities([request])
        await self.insert_entities([
            LeaveLedgerEntity(
                user_id=self.user.user_id,
                entry_type=LeaveEntryType.LEAVE_DEDUCTION,
                hours=Decimal(hours),
                effective_date=day,
                source_request_id=request.leave_request_id,
            )
            for day in days
        ])
        return request

    def _accrual(self, day):
        return LeaveLedgerEntity(
            user_id=self.user.user_id,
            entry_type=LeaveEntryType.WEEKLY_ACCRUAL,
            hours=Decimal("1.54"),
            effective_date=day,
        )

    async def test_a_requests_days_come_back_as_one_line(self):
        await self._request_days([
            datetime.date(2026, 12, 30),
            datetime.date(2026, 12, 31),
            datetime.date(2027, 1, 2),
        ])
        await self.insert_entities([self._accrual(datetime.date(2026, 12, 28))])

        lines = await self.repository.list_lines(self.session, self.user.user_id)

        self.assertEqual(len(lines), 2)
        request_line, accrual_line = lines
        self.assertEqual(request_line.entry_type, LeaveEntryType.LEAVE_DEDUCTION)
        self.assertEqual(request_line.hours, Decimal("-24.00"))
        self.assertEqual(request_line.effective_date, datetime.date(2026, 12, 30))
        self.assertEqual(request_line.end_date, datetime.date(2027, 1, 2))
        self.assertEqual(accrual_line.hours, Decimal("1.54"))
        self.assertEqual(accrual_line.end_date, accrual_line.effective_date)

    async def test_two_requests_stay_two_lines(self):
        await self._request_days([datetime.date(2026, 3, 3)])
        await self._request_days([datetime.date(2026, 3, 4)])

        lines = await self.repository.list_lines(self.session, self.user.user_id)

        self.assertEqual([line.hours for line in lines], [Decimal("-8.00")] * 2)

    async def test_a_page_never_splits_a_request_and_the_count_agrees(self):
        await self._request_days([
            datetime.date(2026, 5, 5),
            datetime.date(2026, 5, 6),
            datetime.date(2026, 5, 7),
        ])
        await self.insert_entities([
            self._accrual(datetime.date(2026, 5, 4)),
            self._accrual(datetime.date(2026, 5, 11)),
        ])

        first = await self.repository.list_lines(
            self.session, self.user.user_id, limit=2, offset=0
        )
        second = await self.repository.list_lines(
            self.session, self.user.user_id, limit=2, offset=2
        )
        count = await self.repository.count_lines(self.session, self.user.user_id)

        self.assertEqual(count, 3)
        self.assertEqual(
            [line.effective_date for line in first + second],
            [
                datetime.date(2026, 5, 11),
                datetime.date(2026, 5, 5),
                datetime.date(2026, 5, 4),
            ],
        )
        self.assertEqual(first[1].hours, Decimal("-24.00"))

    async def test_everyone_with_a_row_is_listed_once(self):
        other = _make_user()
        nobody = _make_user()
        await self.insert_entities([other, nobody])
        await self.insert_entities([
            self._accrual(datetime.date(2026, 1, 5)),
            self._accrual(datetime.date(2026, 1, 12)),
            LeaveLedgerEntity(
                user_id=other.user_id,
                entry_type=LeaveEntryType.MANUAL_ADJUSTMENT,
                hours=Decimal("8.00"),
                effective_date=datetime.date(2025, 12, 31),
            ),
        ])

        user_ids = await self.repository.list_user_ids(self.session)

        self.assertEqual(user_ids, sorted([self.user.user_id, other.user_id]))

    async def _unposted(self, status, leave_type, day):
        await self.insert_entities([
            LeaveRequestEntity(
                user_id=self.user.user_id,
                region=LeaveRegion.US,
                type=leave_type,
                start_date=day,
                end_date=day,
                hours=Decimal("8.00"),
                status=status,
                approver_user_id=self.user.user_id,
                is_overdraft=False,
                is_late_notice=False,
            )
        ])

    async def test_only_approved_leave_without_ledger_rows_is_added(self):
        day = datetime.date(2026, 9, 1)
        for status in LeaveRequestStatus:
            await self._unposted(status, LeaveRequestType.UNPAID, day)
        await self._unposted(LeaveRequestStatus.APPROVED, LeaveRequestType.SICK, day)
        await self.insert_entities([self._accrual(day)])

        lines = await self.repository.list_lines(
            self.session, self.user.user_id, include_unposted=True
        )

        self.assertEqual(
            [(line.entry_type, line.region) for line in lines],
            [("weekly_accrual", "CN"), ("sick", "US"), ("unpaid", "US")],
        )
        self.assertIsNone(lines[0].request_hours)
        self.assertIsNone(lines[1].leave_ledger_id)
        self.assertEqual(lines[1].hours, Decimal("0.00"))
        self.assertEqual(lines[1].request_hours, Decimal("8.00"))
        self.assertEqual(
            await self.repository.count_lines(
                self.session, self.user.user_id, include_unposted=True
            ),
            3,
        )
        self.assertEqual(
            len(await self.repository.list_lines(self.session, self.user.user_id)), 1
        )
        self.assertEqual(
            await self.repository.count_lines(self.session, self.user.user_id), 1
        )

    async def test_a_region_lists_only_its_own_lines_and_people(self):
        day = datetime.date(2026, 9, 1)
        china_only = _make_user()
        await self.insert_entities([china_only])
        await self._unposted(LeaveRequestStatus.APPROVED, LeaveRequestType.UNPAID, day)
        await self.insert_entities([
            self._accrual(day),
            LeaveLedgerEntity(
                user_id=self.user.user_id,
                region=LeaveRegion.US,
                entry_type=LeaveEntryType.MANUAL_ADJUSTMENT,
                hours=Decimal("8.00"),
                effective_date=day,
            ),
            LeaveLedgerEntity(
                user_id=china_only.user_id,
                entry_type=LeaveEntryType.MANUAL_ADJUSTMENT,
                hours=Decimal("4.00"),
                effective_date=day,
            ),
        ])
        expected = {
            LeaveRegion.CN: (
                ["manual_adjustment", "weekly_accrual"],
                [self.user.user_id, china_only.user_id],
            ),
            LeaveRegion.US: (["manual_adjustment", "unpaid"], [self.user.user_id]),
        }

        for region, (entry_types, user_ids) in expected.items():
            with self.subTest(region=region):
                lines = await self.repository.list_lines(
                    self.session, include_unposted=True, region=region
                )
                count = await self.repository.count_lines(
                    self.session, include_unposted=True, region=region
                )

                self.assertEqual([line.entry_type for line in lines], entry_types)
                self.assertEqual({line.region for line in lines}, {region.value})
                self.assertEqual(count, len(entry_types))
                self.assertEqual(
                    await self.repository.list_user_ids(self.session, region=region),
                    sorted(user_ids),
                )

    async def test_somebody_with_only_unpaid_leave_is_offered_in_the_filter(self):
        await self._unposted(
            LeaveRequestStatus.APPROVED,
            LeaveRequestType.UNPAID,
            datetime.date(2026, 9, 1),
        )

        self.assertIn(
            self.user.user_id, await self.repository.list_user_ids(self.session)
        )

    async def test_an_allowance_year_leaves_the_china_balance_out(self):
        """Somebody who moved keeps the hours China granted them on the ledger;
        none of that may be spent as United States leave."""

        def entry(entry_type, hours, day, **extra):
            return LeaveLedgerEntity(
                user_id=self.user.user_id,
                entry_type=entry_type,
                hours=Decimal(hours),
                effective_date=day,
                **extra,
            )

        us = {"region": LeaveRegion.US}
        grant, adjustment = (
            LeaveEntryType.ANNUAL_GRANT,
            LeaveEntryType.MANUAL_ADJUSTMENT,
        )
        await self._request_days([datetime.date(2027, 2, 2)])
        await self.insert_entities([
            entry(LeaveEntryType.WEEKLY_ACCRUAL, "3.00", datetime.date(2027, 1, 5)),
            entry(adjustment, "5.00", datetime.date(2027, 3, 3)),
            entry(grant, "48.00", datetime.date(2027, 1, 1), **us),
            entry(adjustment, "16.00", datetime.date(2027, 3, 2), **us),
            entry(grant, "48.00", datetime.date(2028, 1, 1), **us),
        ])

        year = await self.repository.allowance_year(
            self.session, self.user.user_id, 2027
        )

        self.assertEqual(year.granted, Decimal("48.00"))
        self.assertEqual(year.other, Decimal("16.00"))
        self.assertEqual(year.used, Decimal("0.00"))

        # 3 accrued, 5 adjusted, one 8-hour day taken.
        user_id = self.user.user_id
        self.assertEqual(
            await self.repository.balance(self.session, user_id), Decimal("0.00")
        )
        self.assertEqual(
            await self.repository.balances_by_user_ids(self.session, [user_id]),
            {user_id: Decimal("0.00")},
        )
        self.assertEqual(
            await self.repository.latest_region(self.session, user_id), LeaveRegion.US
        )

    async def test_an_adjustment_is_listed_under_its_own_region(self):
        await self.insert_entities([
            LeaveLedgerEntity(
                user_id=self.user.user_id,
                entry_type=LeaveEntryType.MANUAL_ADJUSTMENT,
                hours=Decimal("-16.00"),
                effective_date=datetime.date(2027, 3, 2),
                region=LeaveRegion.US,
            )
        ])

        lines = await self.repository.list_lines(self.session, self.user.user_id)

        self.assertEqual([line.region for line in lines], ["US"])

    async def test_leave_across_new_year_counts_in_each_year(self):
        await self._request_days([
            datetime.date(2026, 12, 30),
            datetime.date(2026, 12, 31),
            datetime.date(2027, 1, 2),
        ])

        used_2026 = await self.repository.sum_deductions_for_year(
            self.session, self.user.user_id, 2026
        )
        used_2027 = await self.repository.sum_deductions_for_year(
            self.session, self.user.user_id, 2027
        )

        self.assertEqual(used_2026, Decimal("-16.00"))
        self.assertEqual(used_2027, Decimal("-8.00"))


if __name__ == "__main__":
    import unittest

    unittest.main()
