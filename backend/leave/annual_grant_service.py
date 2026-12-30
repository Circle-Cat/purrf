"""Grants the United States allowance and clears what a finished year has left.

Runs every night after the employment sync, for whoever that sync put under the
United States rules. Each person is brought up to date from what their ledger
already holds, so a night that was missed is made up by the next one and a
second run writes nothing.
"""

import datetime
from decimal import Decimal

from backend.common.leave_enums import LeaveEntryType, LeaveRegion
from backend.entity.leave_ledger_entity import LeaveLedgerEntity
from backend.leave.annual_allowance import ANNUAL_GRANT_HOURS
from backend.leave.leave_clock import business_today

NO_HOURS = Decimal("0.00")


class AnnualGrantService:
    """Writes the yearly grant and the year-end clearing."""

    def __init__(
        self,
        logger,
        database,
        leave_ledger_repository,
        leave_request_repository,
        participant_resolver,
    ):
        """
        Args:
            logger: Structured logger.
            database: Async session provider.
            leave_ledger_repository (LeaveLedgerRepository): The ledger.
            leave_request_repository (LeaveRequestRepository): Holds the lock
                filing and approving take.
            participant_resolver (LeaveParticipantResolver): ldap to account.
        """
        self.logger = logger
        self.database = database
        self.leave_ledger_repository = leave_ledger_repository
        self.leave_request_repository = leave_request_repository
        self.participant_resolver = participant_resolver

    async def settle(
        self, ldaps: list[str], today: datetime.date | None = None
    ) -> None:
        """Brings each person's allowance up to date.

        One transaction per person: a failure is logged and leaves the others
        settled, and the next night tries again.

        Args:
            ldaps: Who is under the United States rules and still here.
            today: The Pacific date to settle for. Defaults to today.
        """
        if not ldaps:
            return
        on = today or business_today(LeaveRegion.US)
        async with self.database.session() as session:
            resolved = await self.participant_resolver.resolve(session, sorted(ldaps))
        missing = sorted(resolved.unresolved + resolved.not_internal)
        if missing:
            self.logger.warning(
                "No yearly leave granted to %s: no internal purrf account.",
                ", ".join(missing),
            )
        for ldap, user_id in sorted(resolved.by_ldap.items()):
            try:
                await self._settle_one(ldap, user_id, on)
            except Exception:
                self.logger.exception("Yearly leave of %s was not settled.", ldap)

    async def _settle_one(self, ldap: str, user_id: int, on: datetime.date) -> None:
        async with self.database.session() as session:
            await self.leave_request_repository.lock_filing(session, user_id)
            entries = []

            last_year = await self.leave_ledger_repository.allowance_year(
                session, user_id, on.year - 1
            )
            if last_year.granted is not None:
                unused = last_year.granted + last_year.other
                if unused > NO_HOURS:
                    entries.append(
                        LeaveLedgerEntity(
                            user_id=user_id,
                            region=LeaveRegion.US,
                            entry_type=LeaveEntryType.CARRYOVER_FORFEIT,
                            hours=-unused,
                            effective_date=datetime.date(on.year - 1, 12, 31),
                        )
                    )

            this_year = await self.leave_ledger_repository.allowance_year(
                session, user_id, on.year
            )
            if this_year.granted is None:
                entries.append(
                    LeaveLedgerEntity(
                        user_id=user_id,
                        region=LeaveRegion.US,
                        entry_type=LeaveEntryType.ANNUAL_GRANT,
                        hours=ANNUAL_GRANT_HOURS,
                        effective_date=datetime.date(on.year, 1, 1),
                    )
                )

            if not entries:
                return
            await self.leave_ledger_repository.add_entries(session, entries)
            await session.commit()
        self.logger.info(
            "Yearly leave of %s: %s.",
            ldap,
            ", ".join(f"{entry.entry_type.value} {entry.hours}" for entry in entries),
        )
