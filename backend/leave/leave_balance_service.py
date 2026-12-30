from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.leave_enums import LeaveRegion
from backend.dto.leave_balance_dto import (
    LeaveBalanceDto,
    LeaveLedgerEntryDto,
    LeaveLedgerPageDto,
    LeaveLedgerPersonDto,
    LeaveLedgerRowDto,
)

from backend.leave.leave_participants import (
    resolve_names_and_ldaps,
)


class LeaveBalanceService:
    """Service for querying employee leave balances and ledger histories."""

    def __init__(
        self,
        logger,
        leave_ledger_repository,
        users_repository,
        user_emails_repository,
        ldap_service,
        leave_request_service,
    ):
        """
        Args:
            logger: Structured logger.
            leave_ledger_repository (LeaveLedgerRepository): Append-only leave ledger.
            users_repository (UsersRepository): Internal employee profiles and names.
            user_emails_repository (UserEmailsRepository): Email addresses to resolve Azure ldaps.
            ldap_service (LdapService): The Azure directory, which tells an
                account's ldap from another company address it holds.
            leave_request_service (LeaveRequestService): What somebody holds
                under the rules they are on.
        """
        self.logger = logger
        self.leave_ledger_repository = leave_ledger_repository
        self.users_repository = users_repository
        self.user_emails_repository = user_emails_repository
        self.ldap_service = ldap_service
        self.leave_request_service = leave_request_service

    async def get_leave_balance(
        self, session: AsyncSession, user_id: int
    ) -> LeaveBalanceDto:
        """Retrieves what a user holds now and their complete ledger history.

        Args:
            session: Active async session.
            user_id: Whose leave balance and ledger to read.

        Returns:
            Formatted total balance hours and individual ledger entry DTOs.
        """
        if user_id is None or user_id <= 0:
            raise ValueError(f"Invalid user_id: {user_id}. Must be a positive integer.")

        _, raw_balance = await self.leave_request_service.held(session, user_id)
        balance_hours_str = f"{raw_balance:.2f}"

        lines = await self.leave_ledger_repository.list_lines(session, user_id)

        entry_dtos = [
            LeaveLedgerEntryDto(
                effectiveDate=str(line.effective_date),
                endDate=str(line.end_date),
                entryType=line.entry_type,
                region=line.region,
                hours=f"{line.hours:.2f}",
                note=line.note,
            )
            for line in lines
        ]

        return LeaveBalanceDto(balanceHours=balance_hours_str, entries=entry_dtos)

    async def list_ledger(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        region: LeaveRegion | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> LeaveLedgerPageDto:
        """Retrieves a paginated list of ledger entries across all users or a specific user.

        Approved sick and unpaid leave is listed too, though it has no ledger row.

        Args:
            session: Active async session.
            user_id: Optional user filter. None retrieves entries for all users.
            region: Only entries, and people with entries, in this region. None
                retrieves every region.
            page: 1-based page index.
            page_size: Number of entries per page.

        Returns:
            Paginated DTO containing detailed ledger rows with resolved user names and ldaps.
        """
        offset = (page - 1) * page_size

        lines = await self.leave_ledger_repository.list_lines(
            session,
            user_id,
            include_unposted=True,
            region=region,
            limit=page_size,
            offset=offset,
        )
        total_entries = await self.leave_ledger_repository.count_lines(
            session, user_id, include_unposted=True, region=region
        )
        # Note: total_entries is queried separately from the page entries.
        # A concurrent write committed between these two queries (e.g., weekly
        # accruals or manual adjustments) may cause total_entries to slightly
        # disagree with the returned page rows. This is acceptable for an admin view.

        # The filter needs everyone with history, which covers this page too.
        ledger_user_ids = await self.leave_ledger_repository.list_user_ids(
            session, region=region
        )

        name_by_id, ldap_by_id = await resolve_names_and_ldaps(
            session,
            ledger_user_ids,
            self.users_repository,
            self.user_emails_repository,
            directory_ldaps=self.ldap_service.get_directory_ldaps(),
        )
        people = sorted(
            (
                LeaveLedgerPersonDto(
                    user_id=user_id,
                    name=name_by_id.get(user_id),
                    ldap=ldap_by_id.get(user_id),
                )
                for user_id in ledger_user_ids
            ),
            key=lambda person: (
                (person.name or "").casefold(),
                person.ldap or "",
                person.user_id,
            ),
        )

        entry_dtos = [
            LeaveLedgerRowDto(
                leave_ledger_id=line.leave_ledger_id,
                leave_request_id=line.leave_request_id,
                region=line.region,
                effective_date=str(line.effective_date),
                end_date=str(line.end_date),
                user_id=line.user_id,
                name=name_by_id.get(line.user_id),
                ldap=ldap_by_id.get(line.user_id),
                entry_type=line.entry_type,
                hours=f"{line.hours:.2f}",
                request_hours=(
                    None if line.request_hours is None else f"{line.request_hours:.2f}"
                ),
                note=line.note,
            )
            for line in lines
        ]

        return LeaveLedgerPageDto(
            entries=entry_dtos,
            people=people,
            page=page,
            page_size=page_size,
            total_entries=total_entries,
        )
