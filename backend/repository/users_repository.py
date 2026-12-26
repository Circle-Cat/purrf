from collections.abc import Collection

from backend.entity.application_entity import ApplicationEntity
from backend.entity.users_entity import UsersEntity
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.user_permissions_entity import UserPermissionsEntity
from backend.common.identity_type import IdentityType
from sqlalchemy import ColumnElement, and_, exists, false, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

# The largest value a Postgres int4 column holds.
_INT32_MAX = 2**31 - 1


class UsersRepository:
    """
    Repository for handling database operations related to UsersEntity.
    """

    @staticmethod
    def search_text(term: str) -> str:
        """The search box text as it is matched: lowercased, with runs of spaces
        collapsed, so "Alice  Smith " finds Alice Smith."""
        return " ".join(term.split()).lower()

    @staticmethod
    def name_or_email_matches(term: str) -> ColumnElement[bool]:
        """Whether a user's name or any of their email addresses contains ``term``.

        The name may be typed whole: "Alice Smith" matches first and last name
        together, and so does the preferred name with the last name ("Ally
        Smith"). ``%`` and ``_`` in the term match themselves.

        Args:
            term (str): The search box text, not yet normalised.

        Returns:
            ColumnElement[bool]: A condition on ``UsersEntity``.
        """
        needle = UsersRepository.search_text(term)
        first = UsersEntity.first_name
        last = UsersEntity.last_name
        preferred = UsersEntity.preferred_name
        names = [
            func.lower(first),
            func.lower(last),
            func.lower(preferred),
            func.lower(func.concat_ws(" ", first, last)),
            func.lower(func.concat_ws(" ", preferred, last)),
        ]
        # lower() as well: new addresses are stored lowercased, but nothing
        # enforces it for rows written by older code or by hand.
        email = (
            select(UserEmailsEntity.email_id)
            .where(
                UserEmailsEntity.user_id == UsersEntity.user_id,
                func.lower(UserEmailsEntity.email).contains(needle, autoescape=True),
            )
            .exists()
        )
        return or_(*(name.contains(needle, autoescape=True) for name in names), email)

    @staticmethod
    def user_id_is(user_id: int | None) -> ColumnElement[bool]:
        """``UsersEntity.user_id == user_id``; None or an ID out of range matches
        nobody.

        Postgres rejects an int4 literal outside its range, so an ID no row can
        hold has to match nothing rather than reach the query.
        """
        if user_id is None or not 1 <= user_id <= _INT32_MAX:
            return false()
        return UsersEntity.user_id == user_id

    async def get_user_by_user_id(
        self, session: AsyncSession, user_id: int
    ) -> UsersEntity | None:
        """
        Retrieve a users entity by its user ID.

        This method expects an externally managed AsyncSession, typically provided
        by the service layer within a transactional context.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The ID of the user to retrieve.

        Returns:
            UsersEntity | None: The matching user entity if found; otherwise None.
        """
        result = await session.execute(
            # An ID too large for the column finds nobody instead of failing.
            select(UsersEntity).where(self.user_id_is(user_id))
        )

        return result.scalars().one_or_none()

    async def get_user_by_github_user_id(
        self, session: AsyncSession, github_user_id: int
    ) -> UsersEntity | None:
        """The user who has claimed a GitHub account, if anyone has.

        Args:
            session (AsyncSession): The active async database session.
            github_user_id (int): The numeric GitHub user id.

        Returns:
            UsersEntity | None: The user holding it, or None.
        """
        result = await session.execute(
            select(UsersEntity).where(UsersEntity.github_user_id == github_user_id)
        )
        return result.scalars().one_or_none()

    async def get_by_application_id(
        self, session: AsyncSession, application_id: int
    ) -> UsersEntity | None:
        """The person behind an application, in one read.

        For callers that hold an application id and want the applicant --
        going through the application row first would be two round trips.

        Args:
            session (AsyncSession): The active async database session.
            application_id (int): The application whose applicant is wanted.

        Returns:
            UsersEntity | None: The applicant, or None when there is no such
                application.
        """
        result = await session.execute(
            select(UsersEntity)
            .join(ApplicationEntity, ApplicationEntity.user_id == UsersEntity.user_id)
            .where(ApplicationEntity.application_id == application_id)
        )
        return result.scalars().one_or_none()

    async def get_all_by_ids(self, session: AsyncSession, user_ids: list[int]):
        """
        Retrieve multiple users entities by a list of user IDs.

        Args:
            session (AsyncSession): The active async database session.
            user_ids (list[int]): A list of user IDs to retrieve.

        Returns:
            list[UsersEntity]: A list of matching user entities.
                               Returns an empty list if no matches are found.
        """
        if not user_ids:
            return []

        result = await session.execute(
            select(UsersEntity).where(UsersEntity.user_id.in_(user_ids))
        )
        return list(result.scalars().all())

    async def get_users_and_emails_by_ids(
        self, session: AsyncSession, user_ids: list[int]
    ) -> tuple[dict[int, UsersEntity], dict[int, list[UserEmailsEntity]]]:
        """
        Retrieve users and their confirmed email addresses by a list of user IDs.

        Args:
            session (AsyncSession): The active async database session.
            user_ids (list[int]): A list of user IDs to retrieve.

        Returns:
            tuple[dict[int, UsersEntity], dict[int, list[UserEmailsEntity]]]:
                A users map and an emails map both keyed by user_id.
                Returns empty dicts if user_ids is empty.
        """
        if not user_ids:
            return {}, {}

        result = await session.execute(
            select(UsersEntity, UserEmailsEntity)
            .outerjoin(
                UserEmailsEntity,
                UserEmailsEntity.user_id == UsersEntity.user_id,
            )
            .where(UsersEntity.user_id.in_(user_ids))
        )
        users_map: dict[int, UsersEntity] = {}
        emails_map: dict[int, list[UserEmailsEntity]] = {}
        for user, email in result.all():
            if user.user_id not in users_map:
                users_map[user.user_id] = user
                emails_map[user.user_id] = []
            if email is not None:
                emails_map[user.user_id].append(email)
        return users_map, emails_map

    async def upsert_users(
        self, session: AsyncSession, entity: UsersEntity
    ) -> UsersEntity:
        """
        Inserts or updates a UsersEntity object in the database.

        This method using session.merge() handles data persistence, it will
        updates the entity if the primary key exists, or inserts it otherwise

        Args:
            session (AsyncSession): The active async database session.
            entity: The UsersEntity object containing the user data.

        Returns:
            UsersEntity: The entity object synchronized with the database, reflecting
            the latest state, generated keys, and default values.
        """
        merged_entity = await session.merge(entity)
        await session.flush()

        return merged_entity

    async def list_users(
        self,
        session: AsyncSession,
        *,
        search: str | None = None,
        user_id: int | None = None,
        limit: int = 20,
        offset: int = 0,
        sort_by: str | None = None,
        order: str = "asc",
        is_super_admin: bool | None = None,
        user_type: str | None = None,
        permission_name: str | None = None,
        is_active: bool | None = None,
        is_blocked: bool | None = None,
        search_blocked_reason: bool = False,
    ) -> tuple[list[tuple[UsersEntity, bool]], int]:
        """
        Paginated user list with optional case-insensitive substring search,
        sorting, and filtering.

        Args:
            session (AsyncSession): The active async database session.
            search (str | None): Case-insensitive substring over first_name /
                last_name / preferred_name / any user_emails address, with
                surrounding whitespace ignored; None or blank lists everyone.
            user_id (int | None): When not None, restricts results to the user
                with this exact ``user_id``. Applied in addition to ``search``.
            limit (int): Max rows to return.
            offset (int): Rows to skip (for pagination).
            sort_by (str | None): Column to sort by. Allowed values:
                ``user_id``, ``first_name``, ``last_name``, ``preferred_name``,
                ``is_active``, ``is_super_admin``, ``user_type``,
                ``blocked_at``. Anything else is ignored and the default order
                applies. The three name columns are compared case-insensitively;
                they and ``blocked_at`` put rows with no value last in both
                directions.
            order (str): ``"asc"`` (default) or ``"desc"``. Only applied when
                ``sort_by`` resolves to a whitelisted column.
            is_super_admin (bool | None): When not None, restricts results to
                users whose ``is_super_admin`` flag matches this value.
            user_type (str | None): When ``"internal"`` keeps only users whose
                ``is_internal`` flag is set; when ``"external"`` keeps only
                users whose flag is unset; otherwise no filter.
            permission_name (str | None): When set, keeps only users who hold
                that permission -- either through a grant row that has not been
                revoked, or by being a super admin, who holds every permission
                via the flag rather than through grant rows. None means no
                filter. The name is not validated here; the service owns that.
            is_active (bool | None): When not None, restricts results to users
                whose ``is_active`` flag matches this value.
            is_blocked (bool | None): When not None, restricts results to users
                whose ``is_blocked`` flag matches this value. Independent of
                ``is_active``: a user can be both deactivated and blocked, and
                this filter reads the block flag alone.
            search_blocked_reason (bool): When True, ``search`` also matches
                ``blocked_reason``. Off by default on purpose -- turning it on
                changes the result set, since a user can then be found by a
                word someone else wrote about them.

        Returns:
            tuple[list[tuple[UsersEntity, bool]], int]: (page rows where each
            element is (entity, is_internal), total number of rows matching all
            active filters across all pages).
        """
        # Name columns sort on lower(): the databases use C.UTF-8 (byte-order)
        # collation, under which every uppercase letter precedes every lowercase
        # one, so a bare ORDER BY ranks "w" above "Zhu" descending.
        # "user_type" sorts by the persisted internal/external flag; ascending
        # puts external (flag unset) before internal.
        _SORT_WHITELIST: dict[str, object] = {
            "user_id": UsersEntity.user_id,
            "first_name": func.lower(UsersEntity.first_name),
            "last_name": func.lower(UsersEntity.last_name),
            "preferred_name": func.lower(UsersEntity.preferred_name),
            "is_active": UsersEntity.is_active,
            "is_super_admin": UsersEntity.is_super_admin,
            "user_type": UsersEntity.is_internal,
            "blocked_at": UsersEntity.blocked_at,
        }
        # Sortable columns that sink rows with no value to the bottom of the
        # page in both directions rather than letting them head the descending
        # page. blocked_at is null for everyone who has never been blocked.
        _NULLS_LAST_SORTS = frozenset({
            "first_name",
            "last_name",
            "preferred_name",
            "blocked_at",
        })

        filters = []
        if search and self.search_text(search):
            search_targets = [self.name_or_email_matches(search)]
            if search_blocked_reason:
                search_targets.append(
                    func.lower(UsersEntity.blocked_reason).contains(
                        self.search_text(search), autoescape=True
                    )
                )
            filters.append(or_(*search_targets))
        if user_id is not None:
            filters.append(self.user_id_is(user_id))
        if is_super_admin is not None:
            filters.append(UsersEntity.is_super_admin == is_super_admin)
        if is_active is not None:
            filters.append(UsersEntity.is_active.is_(is_active))
        if is_blocked is not None:
            filters.append(UsersEntity.is_blocked.is_(is_blocked))
        if user_type == IdentityType.INTERNAL:
            filters.append(UsersEntity.is_internal.is_(True))
        elif user_type == IdentityType.EXTERNAL:
            filters.append(UsersEntity.is_internal.is_(False))
        if permission_name is not None:
            # A correlated EXISTS rather than a join: a user can hold several
            # grant rows for one permission, and a join would multiply them
            # into several rows, breaking both the page size and the total.
            # The same shape as get_active_users_with_permission.
            grant_exists = (
                select(UserPermissionsEntity.user_id)
                .where(
                    UserPermissionsEntity.user_id == UsersEntity.user_id,
                    UserPermissionsEntity.permission_name == str(permission_name),
                    UserPermissionsEntity.revoked_timestamp.is_(None),
                )
                .exists()
            )
            # Combined with is_super_admin=False this reduces to
            # "is_super_admin = false AND grant_exists", which is exactly the
            # real-grant-holders-only question the old holders view needed a
            # source filter to express.
            filters.append(or_(UsersEntity.is_super_admin.is_(True), grant_exists))

        is_internal_col = UsersEntity.is_internal.label("is_internal")

        # Build ORDER BY: whitelisted column (asc/desc) + user_id tiebreaker.
        sort_col = _SORT_WHITELIST.get(sort_by) if sort_by else None
        if sort_col is not None:
            primary_order = sort_col.desc() if order == "desc" else sort_col.asc()
            if sort_by in _NULLS_LAST_SORTS:
                primary_order = primary_order.nulls_last()
            order_clauses = [primary_order, UsersEntity.user_id]
        else:
            order_clauses = [UsersEntity.user_id]

        total = await session.scalar(
            select(func.count()).select_from(UsersEntity).where(*filters)
        )
        result = await session.execute(
            select(UsersEntity, is_internal_col)
            .where(*filters)
            .order_by(*order_clauses)
            .limit(limit)
            .offset(offset)
        )
        return list(result.tuples().all()), int(total or 0)

    async def is_internal(self, session: AsyncSession, user_id: int) -> bool:
        """
        Whether the user is an internal employee, read from the persisted
        ``users.is_internal`` state column (the row-less classification source).

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to check.

        Returns:
            bool: The user's ``is_internal`` flag (False if user missing).
        """
        result = await session.scalar(
            select(UsersEntity.is_internal).where(UsersEntity.user_id == user_id)
        )
        return bool(result)

    async def list_active_internal(self, session: AsyncSession) -> list[UsersEntity]:
        """
        Every internal employee who can still sign in.

        Args:
            session (AsyncSession): The active async database session.

        Returns:
            list[UsersEntity]: Active, unblocked internal users, by name.
        """
        result = await session.scalars(
            select(UsersEntity)
            .where(
                UsersEntity.is_active.is_(True),
                UsersEntity.is_internal.is_(True),
                UsersEntity.is_blocked.is_(False),
            )
            .order_by(
                UsersEntity.first_name, UsersEntity.last_name, UsersEntity.user_id
            )
        )
        return list(result.all())

    async def exists_active_internal(self, session: AsyncSession, user_id: int) -> bool:
        """
        Whether ``user_id`` is an active internal employee — the
        "still-employed staffer" guard — resolved on the users row alone
        (``is_active AND is_internal``). Replaces the former JOIN over
        user_identities now that internal state lives on the users row.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to evaluate.

        Returns:
            bool: True when active and internal; else False.
        """
        return bool(
            await session.scalar(
                select(
                    exists().where(
                        and_(
                            UsersEntity.user_id == user_id,
                            UsersEntity.is_active.is_(True),
                            UsersEntity.is_internal.is_(True),
                        )
                    )
                )
            )
        )

    async def filter_reachable_ids(
        self, session: AsyncSession, user_ids: Collection[int]
    ) -> set[int]:
        """Narrow a set of stored user ids to the accounts that can still act.

        For surfaces that read people out of stored rows rather than out of a
        picker -- a job's ``pipeline_config`` owners, an assignment row, a
        comment's mention rows -- and so keep naming somebody long after their
        account was turned off. ``AuthMiddleware`` refuses both states at the
        door, so such an account can neither act on what it is offered nor
        open the page a notification links to.

        An id with no users row is dropped the same way: a stored id can
        outlive the account it names.

        Args:
            session (AsyncSession): The active async database session.
            user_ids (Collection[int]): Candidate ids, in any order,
                duplicates ok.

        Returns:
            set[int]: Those ids whose user is active and not blocked. Empty
            for an empty input, without querying.
        """
        if not user_ids:
            return set()
        result = await session.execute(
            select(UsersEntity.user_id).where(
                UsersEntity.user_id.in_(user_ids),
                UsersEntity.is_active.is_(True),
                # Read separately because blocking deliberately leaves
                # is_active alone -- the two flags stay orthogonal (PUR-632).
                UsersEntity.is_blocked.is_(False),
            )
        )
        return set(result.scalars().all())

    async def set_super_admin(
        self, session: AsyncSession, user_id: int, is_super_admin: bool
    ) -> int:
        """
        Set a user's super-admin flag.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to update.
            is_super_admin (bool): The new flag value.

        Returns:
            int: The number of rows updated (0 if no user has ``user_id``).
        """
        result = await session.execute(
            update(UsersEntity)
            .where(UsersEntity.user_id == user_id)
            .values(is_super_admin=is_super_admin)
        )
        await session.flush()
        return result.rowcount

    async def set_internal(self, session: AsyncSession, user_id: int) -> int:
        """
        Mark a user as an internal employee — idempotent, no-op when already set.

        Writes only when ``is_internal`` is currently False, so the per-request
        corp-passwordless re-resolution (row-less logins route through
        ``absorb_internal_identity`` on every request) never issues a redundant
        UPDATE. Never clears the flag; deactivation is handled by ``is_active``.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to mark internal.

        Returns:
            int: Rows updated — 1 on the False->True flip, 0 when already
            internal or ``user_id`` is unknown.
        """
        result = await session.execute(
            update(UsersEntity)
            .where(
                UsersEntity.user_id == user_id,
                UsersEntity.is_internal.is_(False),
            )
            .values(is_internal=True)
        )
        await session.flush()
        return result.rowcount

    async def deactivate(
        self, session: AsyncSession, user_id: int, actor_id: int, reason: str | None
    ) -> None:
        """
        Mark an account deactivated and record who did it, when, and why.
        Does not commit -- the calling service owns the transaction.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to deactivate.
            actor_id (int): The user performing the deactivation.
            reason (str | None): Free-text note. Optional: deactivation is not
                a finding of fault, unlike blocking, which demands a reason.
        """
        await session.execute(
            update(UsersEntity)
            .where(UsersEntity.user_id == user_id)
            .values(
                is_active=False,
                deactivated_by=actor_id,
                deactivated_at=func.now(),
                deactivated_reason=reason,
            )
        )

    async def reactivate(self, session: AsyncSession, user_id: int) -> None:
        """
        Restore an account and clear the deactivation trio. Idempotent: a no-op
        (still succeeds) if the user is missing or already active. Does not
        commit -- the calling service owns the transaction.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to reactivate.
        """
        await session.execute(
            update(UsersEntity)
            .where(UsersEntity.user_id == user_id)
            .values(
                is_active=True,
                deactivated_by=None,
                deactivated_at=None,
                deactivated_reason=None,
            )
        )

    async def clear_block(self, session: AsyncSession, user_id: int) -> None:
        """
        Reset a user's block state. Idempotent: a no-op (still succeeds) if
        the user is missing or already unblocked.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user to unblock.
        """
        await session.execute(
            update(UsersEntity)
            .where(UsersEntity.user_id == user_id)
            .values(
                is_blocked=False,
                blocked_by=None,
                blocked_at=None,
                blocked_reason=None,
            )
        )
        await session.flush()
