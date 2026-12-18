"""Service behind the account console (/admin/accounts).

Answers the account-state questions the permission page never did: who is
deactivated, who is blocked, who did it and why, and how each account can sign
in. Deliberately separate from PermissionAdminService rather than an extension
of it -- the permission page stays untouched, and the two services coexisting
is the price of the two pages coexisting.

Entry-point service: every write method commits its own transaction.
"""

from datetime import datetime, timezone

from backend.admin.block_service import BLOCK_USER, require_standing_over
from backend.common.exceptions import ConflictError
from backend.common.identity_type import IdentityType
from backend.common.name_utils import display_name_or_id
from backend.common.recruiting_enums import ApplicationStage
from backend.common.user_enums import USER_SUBJECT_TYPE, UserEvent
from backend.notification_management.event_recorder import record_event
from backend.dto.block_dto import DeactivatePreflightDto
from backend.dto.user_account_dto import (
    SignInEmailDto,
    SignInIdentityDto,
    UserAccountRowDto,
    UserSignInMethodsDto,
)

_STATUS_ACTIVE = "active"
_STATUS_DEACTIVATED = "deactivated"
_STATUS_BLOCKED = "blocked"
# One filter, not two checkboxes: "active" is the absence of both states, and
# the other two read one flag each. Deactivation and blocking are independent,
# so "deactivated" deliberately says nothing about the block flag -- a user who
# is both still belongs in the deactivated view.
_STATUS_FILTERS: dict[str, tuple[bool | None, bool | None]] = {
    _STATUS_ACTIVE: (True, False),
    _STATUS_DEACTIVATED: (False, None),
    _STATUS_BLOCKED: (None, True),
}

# Applications in these stages are settled; the rest are still in flight.
_SETTLED_STAGES = frozenset({
    ApplicationStage.HIRED,
    ApplicationStage.REJECTED,
    ApplicationStage.BLACKLISTED,
})


def _still_in_mentorship(rounds) -> str:
    """Why an account cannot be deactivated yet, naming each round."""

    def one(round_):
        details = [round_.role] if round_.role else []
        if round_.pair_count:
            noun = "pair" if round_.pair_count == 1 else "pairs"
            details.append(f"{round_.pair_count} {noun}")
        if round_.withdraw_pending:
            details.append("withdrawal awaiting approval")
        named = (
            f"{round_.round_name} ({', '.join(details)})"
            if details
            else round_.round_name
        )
        return f"{named} until {round_.ends_at:%Y-%m-%d} UTC"

    # Someone who finished their meetings needs no withdrawal -- recording
    # one marks them as having quit -- so waiting is always offered.
    if all(round_.withdraw_pending for round_ in rounds):
        advice = "Wait for the withdrawal to be decided"
    else:
        advice = "Ask the mentorship admins to withdraw them"
    return (
        f"Still in mentorship: {'; '.join(one(r) for r in rounds)}. "
        f"{advice}, or deactivate once those dates have passed."
    )


# The columns an operator can sort the list by. Newest accounts first is the
# common question, and user_id is assigned in sign-up order.
_SORTABLE = frozenset({"user_id"})


class UserAccountService:
    def __init__(
        self,
        users_repository,
        user_emails_repository,
        user_identities_repository,
        user_permissions_repository,
        approval_service,
        application_repository,
        application_interview_repository,
        open_participation_service,
        logger,
    ):
        """
        Args:
            users_repository (UsersRepository): Account rows -- the list, single
                lookups, and the deactivation/block state writes.
            user_emails_repository (UserEmailsRepository): Contact-email
                resolution for the list, and the sign-in email rows.
            user_identities_repository (UserIdentitiesRepository): The federated
                identities on the sign-in methods view.
            user_permissions_repository (UserPermissionsRepository): Tells
                whether the operator and target are permission admins.
            approval_service (ApprovalService): Reads the caller's pending
                block requests to flag rows in the list.
            application_repository (ApplicationRepository): The person's
                applications, for the deactivate pre-flight.
            application_interview_repository (ApplicationInterviewRepository):
                Their interviews, for the deactivate pre-flight.
            open_participation_service (OpenParticipationService): The
                mentorship rounds still holding the person, which stop a
                deactivation.
            logger (Logger): Injected logger.
        """
        self._users = users_repository
        self._user_emails = user_emails_repository
        self._user_identities = user_identities_repository
        self._permissions = user_permissions_repository
        self._approvals = approval_service
        self._applications = application_repository
        self._interviews = application_interview_repository
        self._mentorship = open_participation_service
        self._logger = logger

    async def list_accounts(
        self,
        session,
        *,
        caller_id: int,
        search: str | None = None,
        user_id: int | None = None,
        status: str | None = None,
        user_type: str | None = None,
        search_blocked_reason: bool = False,
        sort_by: str | None = None,
        order: str = "asc",
        limit: int,
        offset: int,
    ) -> tuple[list[UserAccountRowDto], int]:
        """
        A page of accounts with their state, the people behind that state, and
        whether the caller has a block request waiting on each one.

        Args:
            session (AsyncSession): The active async database session.
            caller_id (int): The operator viewing the page. Scopes
                ``has_pending_block_request``: a request is visible only to the
                reviewer it names.
            search (str | None): Case-insensitive substring over name/email.
            user_id (int | None): Restrict to one exact user.
            status (str | None): ``"active"`` / ``"deactivated"`` /
                ``"blocked"``, or None for no filter.
            user_type (str | None): ``"internal"`` / ``"external"`` / None.
            search_blocked_reason (bool): Also match ``search`` against the
                block reason. Off by default.
            sort_by (str | None): ``"user_id"``, the one column this list
                sorts by; anything else keeps the default order.
            order (str): ``"asc"`` or ``"desc"``, applied with ``sort_by``.
            limit (int): Max rows per page.
            offset (int): Rows to skip.

        Returns:
            tuple[list[UserAccountRowDto], int]: The page and the total match
            count across all pages.

        Raises:
            ValueError: If ``status`` is not a known value (surfaces as 400).
        """
        is_active = None
        is_blocked = None
        if status is not None:
            if status not in _STATUS_FILTERS:
                raise ValueError("Unknown status")
            is_active, is_blocked = _STATUS_FILTERS[status]

        # Filtering to blocked accounts is the question "who did we block, and
        # when" -- the job the retired blacklist page did, and it ordered by
        # the block date. Every other view defaults to ascending user_id.
        if sort_by not in _SORTABLE:
            sort_by, order = (
                ("blocked_at", "desc") if status == "blocked" else (None, "asc")
            )

        rows, total = await self._users.list_users(
            session,
            search=search,
            user_id=user_id,
            limit=limit,
            offset=offset,
            user_type=user_type,
            is_active=is_active,
            is_blocked=is_blocked,
            search_blocked_reason=search_blocked_reason,
            sort_by=sort_by,
            order=order,
        )

        contact_by_user_id = await self._user_emails.get_contact_emails_by_user_ids(
            session, [u.user_id for u, _ in rows]
        )
        name_by_id = await self._resolve_actor_names(session, rows)
        pending_targets = await self._pending_targets_for(session, caller_id)

        return [
            UserAccountRowDto(
                user_id=user.user_id,
                primary_email=contact_by_user_id.get(user.user_id, ""),
                first_name=user.first_name,
                last_name=user.last_name,
                preferred_name=user.preferred_name,
                user_type=(
                    IdentityType.INTERNAL if is_internal else IdentityType.EXTERNAL
                ),
                is_super_admin=user.is_super_admin,
                is_active=user.is_active,
                deactivated_at=user.deactivated_at,
                deactivated_by=user.deactivated_by,
                deactivated_by_name=name_by_id.get(user.deactivated_by),
                deactivated_reason=user.deactivated_reason,
                is_blocked=user.is_blocked,
                blocked_at=user.blocked_at,
                blocked_by=user.blocked_by,
                blocked_by_name=name_by_id.get(user.blocked_by),
                blocked_reason=user.blocked_reason,
                has_pending_block_request=user.user_id in pending_targets,
            )
            for user, is_internal in rows
        ], total

    async def get_sign_in_methods(self, session, user_id: int) -> UserSignInMethodsDto:
        """
        Every way into one account: the addresses that can receive a sign-in
        code, and the federated identities linked to it.

        Both lists can legitimately be empty, and the page says so rather than
        rendering a blank block -- a user who has only ever used email codes has
        no identity row at all.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The account to inspect.

        Returns:
            UserSignInMethodsDto: The account's emails and identities.

        Raises:
            ValueError: If no user exists with ``user_id`` (surfaces as 400).
        """
        await self._require_user(session, user_id)
        emails = await self._user_emails.list_by_user_id(session, user_id)
        identities = await self._user_identities.list_by_user_id(session, user_id)
        return UserSignInMethodsDto(
            emails=[
                SignInEmailDto(
                    email=e.email,
                    otp_confirmed=e.otp_confirmed,
                    is_primary=e.is_primary,
                    last_login_at=e.last_login_at,
                )
                for e in emails
            ],
            identities=[
                SignInIdentityDto(
                    subject_identifier=i.subject_identifier,
                    email_claim=i.email_claim,
                    linked_at=i.linked_at,
                    last_login_at=i.last_login_at,
                )
                for i in identities
            ],
        )

    async def deactivate(
        self, session, *, actor_id: int, user_id: int, note: str | None
    ) -> None:
        """
        Turn an account off at the user's own request. Commits.

        Only the account is touched. A person still in a mentorship round
        under way cannot be deactivated: the mentorship admins withdraw them
        first, through the usual approval, so no partner is left paired with
        someone who has gone. Recruiting does not stand in the way -- open
        applications are the recruiter's to close, and the recruiting pages
        show the account as deactivated.

        Args:
            session (AsyncSession): The active async database session.
            actor_id (int): The operator performing it.
            user_id (int): The account to deactivate.
            note (str | None): Optional free-text note. Deactivation is not a
                finding of fault, so no reason is demanded.

        Raises:
            ValueError: If no user exists with ``user_id`` (surfaces as 400).
            PermissionError: If the operator is deactivating themselves, or
                is deactivating a permission admin without being one (surfaces
                as 403).
            ConflictError: The account is already deactivated (code
                ``already_deactivated``), or the person is still in a
                mentorship round under way (code ``mentorship_open``); both
                surface as 409, and the second message names each round.
        """
        target = await self._require_user(session, user_id)
        if user_id == actor_id:
            # Deactivating yourself takes away the door you would need to undo
            # it.
            self._logger.warning("Refused self-deactivation for user_id=%s", actor_id)
            raise PermissionError("You cannot deactivate your own account")
        await require_standing_over(
            session,
            actor_id=actor_id,
            target=target,
            verb="deactivate",
            users_repository=self._users,
            user_permissions_repository=self._permissions,
        )
        if not target.is_active:
            # Typically a page opened before someone else deactivated them.
            # Writing again would replace who did it, when and why.
            raise ConflictError(
                "This account is already deactivated.", code="already_deactivated"
            )
        still_in = await self._mentorship.list_open(session, user_id)
        if still_in:
            raise ConflictError(_still_in_mentorship(still_in), code="mentorship_open")
        await self._users.deactivate(session, user_id, actor_id, note)
        await record_event(
            session,
            subject_type=USER_SUBJECT_TYPE,
            subject_id=user_id,
            actor_id=actor_id,
            event_type=UserEvent.DEACTIVATED,
            details={"note": note},
        )
        await session.commit()

    async def reactivate(self, session, *, actor_id: int, user_id: int) -> None:
        """
        Turn an account back on and clear the deactivation trio. Commits.
        Not guarded against acting on yourself: reactivation cannot lock anyone
        out.

        Args:
            session (AsyncSession): The active async database session.
            actor_id (int): The operator performing it, for the log.
            user_id (int): The account to reactivate.

        Raises:
            ValueError: If no user exists with ``user_id`` (surfaces as 400).
        """
        await self._require_user(session, user_id)
        await self._users.reactivate(session, user_id)
        await record_event(
            session,
            subject_type=USER_SUBJECT_TYPE,
            subject_id=user_id,
            actor_id=actor_id,
            event_type=UserEvent.REACTIVATED,
            details={},
        )
        await session.commit()

    async def deactivate_preflight(
        self, session, user_id: int
    ) -> DeactivatePreflightDto:
        """
        What stands in the way of deactivating this account, and what it
        leaves alone. Reads only.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The account about to be deactivated.

        Returns:
            DeactivatePreflightDto: The mentorship rounds still holding them,
            and recruiting still in flight.

        Raises:
            ValueError: If no user exists with ``user_id`` (surfaces as 400).
        """
        await self._require_user(session, user_id)
        rows = await self._applications.list_by_user(session, user_id)
        open_ids = [
            application.application_id
            for application, _job in rows
            if application.stage not in _SETTLED_STAGES
        ]
        interviews = await self._interviews.list_by_application_ids(session, open_ids)
        now = datetime.now(timezone.utc)
        return DeactivatePreflightDto(
            mentorship_rounds=await self._mentorship.list_open(session, user_id),
            open_application_count=len(open_ids),
            interview_times=sorted(
                interview.start_at
                for interview in interviews
                if interview.start_at > now
            ),
        )

    async def unblock(self, session, *, actor_id: int, user_id: int) -> None:
        """
        Lift a block. Idempotent: unblocking someone who is not blocked
        succeeds and changes nothing. Commits.

        Args:
            session (AsyncSession): The active async database session.
            actor_id (int): The operator lifting it.
            user_id (int): The account to unblock.

        Raises:
            ValueError: If no user exists with ``user_id`` (surfaces as 400).
        """
        await self._require_user(session, user_id)
        await self._users.clear_block(session, user_id)
        await record_event(
            session,
            subject_type=USER_SUBJECT_TYPE,
            subject_id=user_id,
            actor_id=actor_id,
            event_type=UserEvent.UNBLOCKED,
            details={},
        )
        await session.commit()

    async def _require_user(self, session, user_id: int):
        """
        Load a user or reject the request.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The account to load.

        Returns:
            UsersEntity: The user row.

        Raises:
            ValueError: If no user exists with ``user_id``.
        """
        user = await self._users.get_user_by_user_id(session, user_id)
        if user is None:
            raise ValueError("User not found")
        return user

    async def _resolve_actor_names(self, session, rows) -> dict[int, str]:
        """
        Name every operator behind the state on this page, in one lookup.

        Rendering these as bare integers is the defect the account console
        exists to stop repeating, so the ids are collected across the whole page
        and resolved together; per row would be a query per id. An id with no
        users row is simply absent from the result, leaving its name None -- an
        audit trail can outlive the account it names.

        Args:
            session (AsyncSession): The active async database session.
            rows (list[tuple[UsersEntity, bool]]): The page from the repository.

        Returns:
            dict[int, str]: Display name by user id, for the ids that resolved.
        """
        ids = {
            actor_id
            for user, _ in rows
            for actor_id in (user.blocked_by, user.deactivated_by)
            if actor_id is not None
        }
        if not ids:
            return {}
        actors = await self._users.get_all_by_ids(session, sorted(ids))
        # Colleagues acting, not candidates: PUR-609 puts them on preferred_name.
        return {actor.user_id: display_name_or_id(actor) for actor in actors}

    async def _pending_targets_for(self, session, caller_id: int) -> set[int]:
        """
        The users this caller has a block request waiting on.

        Scoped to the caller on purpose: a request is addressed to the one
        reviewer it names, and nobody else may learn it exists. One query for
        the page, not one per row.

        Args:
            session (AsyncSession): The active async database session.
            caller_id (int): The operator viewing the page.

        Returns:
            set[int]: target_user_id of the caller's pending requests.
        """
        pending = await self._approvals.list_pending_for_reviewer(
            session, caller_id, [BLOCK_USER]
        )
        return {int(row.target_id) for row in pending}
