import datetime
from collections.abc import Iterable
from decimal import Decimal

from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.leave_enums import (
    LeaveRegion,
    LeaveRequestStatus,
    LeaveRequestType,
)
from backend.entity.leave_request_entity import LeaveRequestEntity

# A day already claimed by one of these cannot be claimed again. Rejected and
# withdrawn requests deducted nothing, so their days are free.
BLOCKING_STATUSES = (LeaveRequestStatus.PENDING, LeaveRequestStatus.APPROVED)

# The first half of the advisory lock key a filing takes; the second half is the
# person. Any fixed int4 will do as long as nothing else in the database uses it.
_FILING_LOCK_NAMESPACE = 0x4C454156  # "LEAV"


class LeaveRequestRepository:
    """Leave and exchange requests.

    Nothing here commits; the service owns the transaction, because approving a
    request writes a ledger row in the same breath as changing its status.
    """

    async def add(
        self, session: AsyncSession, request: LeaveRequestEntity
    ) -> LeaveRequestEntity:
        """Stores a new request and returns it with its id assigned.

        Args:
            session: Active async session. Not committed.
            request: The request to store.

        Returns:
            The same entity, flushed, so the caller can report its id.
        """
        session.add(request)
        await session.flush()
        return request

    async def get_by_id(
        self, session: AsyncSession, request_id: int, *, for_update: bool = False
    ) -> LeaveRequestEntity | None:
        """One request, or None.

        Args:
            session: Active async session.
            request_id: Its id.
            for_update: Take a row lock, held until this transaction commits.
                Anyone else reading the same row this way waits, and reads the
                decided status rather than the pending one they would otherwise
                still see. Required of everything that decides a request; a
                plain read must not ask for it.

        Returns:
            The request, or None when there is no such row.
        """
        stmt = select(LeaveRequestEntity).where(
            LeaveRequestEntity.leave_request_id == request_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await session.execute(stmt)
        return result.scalars().one_or_none()

    async def lock_filing(self, session: AsyncSession, user_id: int) -> None:
        """Holds this person's filing lock until the transaction ends.

        The overlap check is a read, and nothing in the table forbids two
        overlapping rows, so two filings arriving together (a double click, two
        tabs) would each see the other as absent and both be stored. Taking
        this first makes the second wait until the first commits or rolls back,
        and then its overlap check sees the first. Other people never wait.

        Args:
            session: Active async session. Released by its commit or rollback.
            user_id: Whose filings to serialise.
        """
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :user_id)"),
            {"namespace": _FILING_LOCK_NAMESPACE, "user_id": user_id},
        )

    async def list_overlapping(
        self,
        session: AsyncSession,
        user_id: int,
        start_date: datetime.date,
        end_date: datetime.date,
    ) -> list[LeaveRequestEntity]:
        """This person's live requests whose days intersect ``[start, end]``.

        Deliberately blind to type. An exchange says "I am at work that day"
        and leave says the opposite; the day cannot be both, and letting the two
        coexist is also what would make an exchanged day exploitable -- taking
        leave across it would hand back the day just bought.

        Args:
            session: Active async session.
            user_id: Whose requests.
            start_date: First day of the range being asked for.
            end_date: Last day of it.

        Returns:
            Every pending or approved request that touches the range, oldest
            first, so an error message can name them in a stable order.
        """
        result = await session.execute(
            select(LeaveRequestEntity)
            .where(
                LeaveRequestEntity.user_id == user_id,
                LeaveRequestEntity.status.in_(BLOCKING_STATUSES),
                LeaveRequestEntity.start_date <= end_date,
                LeaveRequestEntity.end_date >= start_date,
            )
            .order_by(LeaveRequestEntity.leave_request_id)
        )
        return list(result.scalars().all())

    @staticmethod
    def is_approved_without_ledger_rows():
        """Approved leave that moves no balance, so the ledger never shows it."""
        return and_(
            LeaveRequestEntity.status == LeaveRequestStatus.APPROVED,
            LeaveRequestEntity.type.in_([
                LeaveRequestType.SICK,
                LeaveRequestType.UNPAID,
            ]),
        )

    async def list_pending_paid(
        self, session: AsyncSession, user_id: int, region: LeaveRegion
    ) -> list[LeaveRequestEntity]:
        """One person's paid requests still waiting under one region's rules.

        Args:
            session: Active async session.
            user_id: Whose requests.
            region: The rules they were filed under.

        Returns:
            The requests, oldest first.
        """
        result = await session.execute(
            select(LeaveRequestEntity)
            .where(
                LeaveRequestEntity.user_id == user_id,
                LeaveRequestEntity.region == region,
                LeaveRequestEntity.type == LeaveRequestType.PAID,
                LeaveRequestEntity.status == LeaveRequestStatus.PENDING,
            )
            .order_by(LeaveRequestEntity.leave_request_id)
        )
        return list(result.scalars().all())

    async def latest_region(
        self, session: AsyncSession, user_id: int
    ) -> LeaveRegion | None:
        """The region of this person's newest request, or None without one."""
        result = await session.execute(
            select(LeaveRequestEntity.region)
            .where(LeaveRequestEntity.user_id == user_id)
            .order_by(LeaveRequestEntity.leave_request_id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def sum_pending_paid_hours_by_user_ids(
        self, session: AsyncSession, user_ids: list[int]
    ) -> dict[int, Decimal]:
        """Total paid leave hours held by pending requests for each user.

        Only paid requests still awaiting a decision reserve hours; sick leave,
        holiday exchanges, and non-pending requests are excluded.

        Args:
            session: Active async session.
            user_ids: Users to look up.

        Returns:
            A mapping from each requested user_id to their pending paid hours,
            defaulting to ``Decimal("0.00")`` (never None) when none are waiting.
            Returns ``{}`` when ``user_ids`` is empty.
        """
        if not user_ids:
            return {}

        result = await session.execute(
            select(
                LeaveRequestEntity.user_id,
                func.sum(LeaveRequestEntity.hours),
            )
            .where(
                LeaveRequestEntity.user_id.in_(user_ids),
                LeaveRequestEntity.type == LeaveRequestType.PAID,
                LeaveRequestEntity.status == LeaveRequestStatus.PENDING,
            )
            .group_by(LeaveRequestEntity.user_id)
        )
        totals = dict(result.all())
        return {user_id: totals.get(user_id, Decimal("0.00")) for user_id in user_ids}

    async def sum_pending_paid_hours(
        self, session: AsyncSession, user_id: int
    ) -> Decimal:
        """Hours held back by requests that are waiting for a decision.

        A pending request writes nothing to the ledger -- the ledger records
        facts, and a request nobody has decided is not one yet -- so a balance
        has to hold its hours back separately or the same hours could be spent
        twice over.

        Only paid leave reserves anything. Sick leave never touches the
        balance, and an approved request is already in the ledger.

        Args:
            session: Active async session.
            user_id: Whose requests.

        Returns:
            The total, or ``0.00`` when nothing is waiting -- never None, since
            a balance subtracts this.
        """
        totals = await self.sum_pending_paid_hours_by_user_ids(session, [user_id])
        return totals[user_id]

    async def list_for_user(
        self, session: AsyncSession, user_id: int
    ) -> list[LeaveRequestEntity]:
        """One person's own requests, whatever their state.

        Args:
            session: Active async session.
            user_id: Whose requests.

        Returns:
            Newest first, by the day the leave starts.
        """
        result = await session.execute(
            select(LeaveRequestEntity)
            .where(LeaveRequestEntity.user_id == user_id)
            .order_by(
                LeaveRequestEntity.start_date.desc(),
                LeaveRequestEntity.leave_request_id.desc(),
            )
        )
        return list(result.scalars().all())

    async def approvers_with_pending(
        self, session: AsyncSession, approver_user_ids: Iterable[int]
    ) -> set[int]:
        """Which of these approvers still have a request waiting on them.

        Args:
            session: Active async session.
            approver_user_ids: The approvers to check.

        Returns:
            The subset with at least one pending request.
        """
        ids = list(approver_user_ids)
        if not ids:
            return set()
        result = await session.execute(
            select(LeaveRequestEntity.approver_user_id)
            .where(
                LeaveRequestEntity.approver_user_id.in_(ids),
                LeaveRequestEntity.status == LeaveRequestStatus.PENDING,
            )
            .distinct()
        )
        return set(result.scalars().all())

    async def list_for_approver(
        self,
        session: AsyncSession,
        approver_user_id: int,
        statuses: list[LeaveRequestStatus],
    ) -> list[LeaveRequestEntity]:
        """Requests pointing at one approver, in the states asked for.

        The approver is a snapshot taken when the request was submitted, so a
        change of manager leaves history pointing at whoever actually decided.

        Args:
            session: Active async session.
            approver_user_id: The approver.
            statuses: Which states to include.

        Returns:
            Oldest first: a queue is worked from the front.
        """
        result = await session.execute(
            select(LeaveRequestEntity)
            .where(
                LeaveRequestEntity.approver_user_id == approver_user_id,
                LeaveRequestEntity.status.in_(statuses),
            )
            .order_by(LeaveRequestEntity.leave_request_id)
        )
        return list(result.scalars().all())
