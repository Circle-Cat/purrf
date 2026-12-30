"""The yearly grant and the year-end clearing, against a real database."""

import datetime
import unittest
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy import select

from backend.common.leave_enums import LeaveEntryType, LeaveRegion
from backend.common.mentorship_enums import CommunicationMethod
from backend.entity.leave_ledger_entity import LeaveLedgerEntity
from backend.entity.leave_request_entity import LeaveRequestEntity  # noqa: F401
from backend.entity.users_entity import UsersEntity
from backend.leave.annual_grant_service import AnnualGrantService
from backend.leave.leave_participants import ResolvedParticipants
from backend.repository.leave_ledger_repository import LeaveLedgerRepository
from backend.repository.leave_request_repository import LeaveRequestRepository
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)


def _user():
    now = datetime.datetime.now(datetime.timezone.utc)
    return UsersEntity(
        first_name="Uma",
        last_name=uuid.uuid4().hex[:8],
        timezone="UTC",
        timezone_updated_at=now,
        communication_channel=CommunicationMethod.EMAIL,
        is_active=True,
        is_super_admin=False,
        updated_timestamp=now,
    )


class AnnualGrantServiceTest(BaseRepositoryTestLib):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.uma, self.vic = _user(), _user()
        await self.insert_entities([self.uma, self.vic])

        @asynccontextmanager
        async def session():
            yield self.session

        self.logger = MagicMock()
        self.ledger = LeaveLedgerRepository()
        self.resolver = MagicMock()
        self.resolver.resolve = AsyncMock(
            return_value=ResolvedParticipants(
                by_ldap={"uma": self.uma.user_id}, unresolved=(), not_internal=()
            )
        )
        self.service = AnnualGrantService(
            logger=self.logger,
            database=MagicMock(session=session),
            leave_ledger_repository=self.ledger,
            leave_request_repository=LeaveRequestRepository(),
            participant_resolver=self.resolver,
        )

    async def _rows(self, user=None):
        result = await self.session.execute(
            select(
                LeaveLedgerEntity.entry_type,
                LeaveLedgerEntity.hours,
                LeaveLedgerEntity.effective_date,
            )
            .where(LeaveLedgerEntity.user_id == (user or self.uma).user_id)
            .order_by(LeaveLedgerEntity.leave_ledger_id)
        )
        return [tuple(row) for row in result.all()]

    async def test_somebody_joining_mid_year_gets_all_six_days_once(self):
        await self.service.settle(["uma"], today=datetime.date(2027, 7, 14))
        await self.service.settle(["uma"], today=datetime.date(2027, 7, 15))

        self.assertEqual(
            await self._rows(),
            [
                (
                    LeaveEntryType.ANNUAL_GRANT,
                    Decimal("48.00"),
                    datetime.date(2027, 1, 1),
                )
            ],
        )

    async def test_a_new_year_clears_what_is_left_and_grants_again(self):
        await self.service.settle(["uma"], today=datetime.date(2027, 3, 1))
        await self.insert_entities([
            LeaveLedgerEntity(
                user_id=self.uma.user_id,
                region=LeaveRegion.US,
                entry_type=LeaveEntryType.MANUAL_ADJUSTMENT,
                hours=Decimal("-16.00"),
                effective_date=datetime.date(2027, 5, 1),
                note="Two days taken",
            )
        ])

        # The first nights of January were missed.
        await self.service.settle(["uma"], today=datetime.date(2028, 1, 4))
        await self.service.settle(["uma"], today=datetime.date(2028, 1, 5))

        self.assertEqual(
            (await self._rows())[2:],
            [
                (
                    LeaveEntryType.CARRYOVER_FORFEIT,
                    Decimal("-32.00"),
                    datetime.date(2027, 12, 31),
                ),
                (
                    LeaveEntryType.ANNUAL_GRANT,
                    Decimal("48.00"),
                    datetime.date(2028, 1, 1),
                ),
            ],
        )

    async def test_one_failure_does_not_stop_the_others(self):
        self.resolver.resolve.return_value = ResolvedParticipants(
            by_ldap={"uma": self.uma.user_id, "vic": self.vic.user_id},
            unresolved=(),
            not_internal=("wes",),
        )
        real = self.ledger.allowance_year

        async def fails_for_uma(session, user_id, year):
            if user_id == self.uma.user_id:
                raise RuntimeError("boom")
            return await real(session, user_id, year)

        self.ledger.allowance_year = fails_for_uma

        await self.service.settle(
            ["uma", "vic", "wes"], today=datetime.date(2027, 1, 1)
        )

        self.assertEqual(await self._rows(), [])
        self.assertEqual(len(await self._rows(self.vic)), 1)
        self.logger.exception.assert_called_once()
        self.assertIn("wes", str(self.logger.warning.call_args))


if __name__ == "__main__":
    unittest.main()
