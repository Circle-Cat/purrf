from datetime import datetime, timezone
from collections.abc import Iterable

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entity.user_permissions_entity import UserPermissionsEntity
from backend.entity.users_entity import UsersEntity


class UserPermissionsRepository:
    """
    Repository for user_permissions grant rows. Grants are append-only
    and soft-deleted (revoked_timestamp), so the table is also the audit log.
    """

    async def get_active_permission_names(
        self, session: AsyncSession, user_id: int
    ) -> set[str]:
        """The user's currently-active permission names (revoked rows excluded)."""
        result = await session.execute(
            select(UserPermissionsEntity.permission_name).where(
                UserPermissionsEntity.user_id == user_id,
                UserPermissionsEntity.revoked_timestamp.is_(None),
            )
        )
        return set(result.scalars().all())

    async def grant(
        self,
        session: AsyncSession,
        user_id: int,
        permission_names: Iterable[str],
        granted_source: str,
        granted_by: int | None = None,
    ) -> None:
        """Insert a grant row per permission (no dedup; revoked rows are history)."""
        for name in permission_names:
            session.add(
                UserPermissionsEntity(
                    user_id=user_id,
                    permission_name=str(name),
                    granted_source=granted_source,
                    granted_by=granted_by,
                )
            )
        await session.flush()

    async def revoke(
        self,
        session: AsyncSession,
        user_id: int,
        permission_names: Iterable[str],
        revoked_by: int | None = None,
    ) -> None:
        """Soft-delete the user's active rows for the given permissions."""
        await session.execute(
            update(UserPermissionsEntity)
            .where(
                UserPermissionsEntity.user_id == user_id,
                UserPermissionsEntity.permission_name.in_([
                    str(n) for n in permission_names
                ]),
                UserPermissionsEntity.revoked_timestamp.is_(None),
            )
            .values(revoked_by=revoked_by, revoked_timestamp=datetime.now(timezone.utc))
        )
        await session.flush()

    async def get_active_sources_by_user(
        self, session: AsyncSession, permission_name: str
    ) -> dict[int, set[str]]:
        """
        Who holds a permission through an active row, and from which sources.

        Super-admins hold every permission without rows and are not listed.

        Args:
            session (AsyncSession): The active async database session.
            permission_name (str): The permission to look up.

        Returns:
            dict[int, set[str]]: user_id to the granted_source of each of their
            active rows for the permission.
        """
        result = await session.execute(
            select(
                UserPermissionsEntity.user_id, UserPermissionsEntity.granted_source
            ).where(
                UserPermissionsEntity.permission_name == str(permission_name),
                UserPermissionsEntity.revoked_timestamp.is_(None),
            )
        )
        sources: dict[int, set[str]] = {}
        for user_id, granted_source in result.all():
            sources.setdefault(user_id, set()).add(granted_source)
        return sources

    async def revoke_from_source(
        self,
        session: AsyncSession,
        user_ids: Iterable[int],
        permission_name: str,
        granted_source: str,
    ) -> None:
        """
        Soft-delete one permission's active rows from one source, for several
        users. Rows from any other source stay active.

        Args:
            session (AsyncSession): The active async database session.
            user_ids (Iterable[int]): Whose rows to revoke.
            permission_name (str): The permission to revoke.
            granted_source (str): Only rows carrying this source are revoked.
        """
        ids = list(user_ids)
        if not ids:
            return
        await session.execute(
            update(UserPermissionsEntity)
            .where(
                UserPermissionsEntity.user_id.in_(ids),
                UserPermissionsEntity.permission_name == str(permission_name),
                UserPermissionsEntity.granted_source == granted_source,
                UserPermissionsEntity.revoked_timestamp.is_(None),
            )
            .values(revoked_timestamp=datetime.now(timezone.utc))
        )
        await session.flush()

    async def get_grants_for_user(
        self, session: AsyncSession, user_id: int, *, include_revoked: bool = True
    ) -> list[UserPermissionsEntity]:
        """
        Fetch a user's grant rows, newest first.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int): The user whose grants to fetch.
            include_revoked (bool): When True, return the full history (active
                plus soft-deleted rows); when False, only currently-active rows.

        Returns:
            list[UserPermissionsEntity]: Matching rows ordered by
            ``granted_timestamp`` descending.
        """
        stmt = select(UserPermissionsEntity).where(
            UserPermissionsEntity.user_id == user_id
        )
        if not include_revoked:
            stmt = stmt.where(UserPermissionsEntity.revoked_timestamp.is_(None))
        stmt = stmt.order_by(UserPermissionsEntity.granted_timestamp.desc())
        return list((await session.execute(stmt)).scalars().all())

    async def get_active_users_with_permission(
        self, session: AsyncSession, permission_name: str
    ) -> list[UsersEntity]:
        """
        Active users who currently hold the given permission, deduped.

        Returns active users who EITHER have at least one non-revoked explicit
        grant of ``permission_name`` OR are super-admins (who implicitly hold
        every permission regardless of grant rows). A user with multiple grant
        rows appears only once. Blocked users are excluded regardless of
        either condition.

        Args:
            session (AsyncSession): The active async database session.
            permission_name (str): The permission to find holders of.

        Returns:
            list[UsersEntity]: Distinct active, unblocked holders, including
            super-admins.
        """
        return await self.get_active_users_with_any_permission(
            session, [permission_name]
        )

    async def get_active_users_with_any_permission(
        self, session: AsyncSession, permission_names: Iterable[str]
    ) -> list[UsersEntity]:
        """
        Active users who hold at least one of the given permissions, deduped.

        The same rules as ``get_active_users_with_permission``: super-admins
        are included, revoked grants and blocked users are not.

        Args:
            session (AsyncSession): The active async database session.
            permission_names (Iterable[str]): The permissions to find holders of.

        Returns:
            list[UsersEntity]: Distinct active, unblocked holders, including
            super-admins.
        """
        grant_exists = (
            select(UserPermissionsEntity.user_id)
            .where(
                UserPermissionsEntity.user_id == UsersEntity.user_id,
                UserPermissionsEntity.permission_name.in_([
                    str(name) for name in permission_names
                ]),
                UserPermissionsEntity.revoked_timestamp.is_(None),
            )
            .exists()
        )
        stmt = select(UsersEntity).where(
            UsersEntity.is_active.is_(True),
            # A blocked account cannot sign in (auth_middleware rejects it), so
            # offering it as a pick or passing it through a validator creates a
            # dead letter. is_active alone does not cover this: blocking
            # deliberately does not touch is_active -- the two flags stay
            # orthogonal (see PUR-632).
            UsersEntity.is_blocked.is_(False),
            or_(UsersEntity.is_super_admin.is_(True), grant_exists),
        )
        return list((await session.execute(stmt)).scalars().all())

    async def list_audit(
        self,
        session: AsyncSession,
        *,
        user_id: int | None = None,
        permission_name: str | None = None,
        action: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[UserPermissionsEntity], int]:
        """
        Global audit feed over the soft-delete grant rows, newest first.

        Args:
            session (AsyncSession): The active async database session.
            user_id (int | None): When set, restrict to one user's rows.
            permission_name (str | None): When set, restrict to one permission.
            action (str | None): ``'granted'`` keeps currently-active rows,
                ``'revoked'`` keeps soft-deleted rows, ``None`` keeps both.
            limit (int): Max rows to return on this page.
            offset (int): Rows to skip (for pagination).

        Returns:
            tuple[list[UserPermissionsEntity], int]: (page rows ordered by
            ``granted_timestamp`` descending, total rows matching the filters
            across all pages).
        """
        filters = []
        if user_id is not None:
            filters.append(UserPermissionsEntity.user_id == user_id)
        if permission_name is not None:
            filters.append(
                UserPermissionsEntity.permission_name == str(permission_name)
            )
        if action == "revoked":
            filters.append(UserPermissionsEntity.revoked_timestamp.is_not(None))
        elif action == "granted":
            filters.append(UserPermissionsEntity.revoked_timestamp.is_(None))

        total = await session.scalar(
            select(func.count()).select_from(UserPermissionsEntity).where(*filters)
        )
        stmt = (
            select(UserPermissionsEntity)
            .where(*filters)
            .order_by(UserPermissionsEntity.granted_timestamp.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = list((await session.execute(stmt)).scalars().all())
        return rows, int(total or 0)

    async def revoke_by_source(
        self,
        session: AsyncSession,
        user_id: int,
        granted_source: str,
        revoked_by: int | None = None,
    ) -> None:
        """
        Soft-delete all active rows for a user from one source — used when HR
        removes an internal identity to drop the system_internal grants.
        """
        await session.execute(
            update(UserPermissionsEntity)
            .where(
                UserPermissionsEntity.user_id == user_id,
                UserPermissionsEntity.granted_source == granted_source,
                UserPermissionsEntity.revoked_timestamp.is_(None),
            )
            .values(revoked_by=revoked_by, revoked_timestamp=datetime.now(timezone.utc))
        )
        await session.flush()
