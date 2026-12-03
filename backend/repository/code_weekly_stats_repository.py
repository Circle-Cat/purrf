from dataclasses import dataclass
from datetime import date

from sqlalchemy import String, and_, column, delete, func, insert, or_, select, values
from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.constants import INTERNAL_GOOGLE_ACCOUNT_DOMAIN as INTERNAL_DOMAIN
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.users_entity import UsersEntity
from backend.entity.code_weekly_stats_entity import (
    CodeWeeklyStatsEntity,
    code_weekly_stats_by_user,
)

GITHUB_SOURCE = "github"
GERRIT_SOURCE = "gerrit"


@dataclass(frozen=True)
class CodeWeekCounts:
    """One account's counts in one repository for one week."""

    account: str
    repo: str
    week_start: date
    merged: int = 0
    loc_merged: int = 0
    reviewed: int = 0
    closed: int = 0


@dataclass(frozen=True)
class CodeTotals:
    """Counts added up over a date range."""

    merged: int = 0
    loc_merged: int = 0
    reviewed: int = 0
    closed: int = 0


class CodeWeeklyStatsRepository:
    """Database operations for code_weekly_stats and its by-user view."""

    async def replace_github_weeks(
        self,
        session: AsyncSession,
        week_starts: set[date],
        rows: list[CodeWeekCounts],
    ) -> None:
        """Make the given weeks hold exactly these GitHub rows.

        Every GitHub row in those weeks is deleted first, so an account whose
        count for a week fell to nothing loses its row instead of keeping a
        stale one. Gerrit rows are never touched. Rows with every count at
        zero are not stored.

        Args:
            session (AsyncSession): The active async database session.
            week_starts (set[date]): The Mondays being recomputed.
            rows (list[CodeWeekCounts]): The new rows; each must fall in one
                of ``week_starts``.

        Raises:
            ValueError: If a row's week is not among ``week_starts``, which
                would leave it next to stale rows of a week not cleared.
        """
        outside = {row.week_start for row in rows} - week_starts
        if outside:
            raise ValueError(f"Rows for weeks not being replaced: {sorted(outside)}")
        if not week_starts:
            return
        await session.execute(
            delete(CodeWeeklyStatsEntity).where(
                CodeWeeklyStatsEntity.source == GITHUB_SOURCE,
                CodeWeeklyStatsEntity.week_start.in_(week_starts),
            )
        )
        values = [
            {
                "source": GITHUB_SOURCE,
                "account": row.account,
                "repo": row.repo,
                "week_start": row.week_start,
                "merged": row.merged,
                "loc_merged": row.loc_merged,
                "reviewed": row.reviewed,
                "closed": row.closed,
            }
            for row in rows
            if row.merged or row.loc_merged or row.reviewed or row.closed
        ]
        if values:
            await session.execute(insert(CodeWeeklyStatsEntity), values)

    async def totals_by_ldap(
        self,
        session: AsyncSession,
        ldaps: list[str],
        first_week: date,
        last_week: date,
        repos: list[str] | None = None,
    ) -> dict[str, CodeTotals]:
        """Gerrit and GitHub counts added up per ldap over a range of weeks.

        An ldap stands for the user whose confirmed company address it names,
        and every row that user holds counts: GitHub rows by the account they
        claimed, Gerrit rows under any of their ldaps. A Gerrit row under this
        ldap counts too when it names no user, so a leaver without a Purrf
        account keeps their history.

        Args:
            session (AsyncSession): The active async database session.
            ldaps (list[str]): Whose counts to add up.
            first_week (date): Monday of the first week, inclusive.
            last_week (date): Monday of the last week, inclusive.
            repos (list[str] | None): Only these repositories; None for all.

        Returns:
            dict[str, CodeTotals]: Per ldap with any counts; ldaps with none
            are absent.
        """
        if not ldaps:
            return {}
        wanted = (
            values(column("ldap", String), name="wanted")
            .data([(ldap,) for ldap in ldaps])
            .alias("wanted")
        )
        owner = (
            select(wanted.c.ldap, UserEmailsEntity.user_id)
            .select_from(wanted)
            .outerjoin(
                UserEmailsEntity,
                and_(
                    UserEmailsEntity.otp_confirmed.is_(True),
                    func.lower(UserEmailsEntity.email)
                    == func.lower(wanted.c.ldap) + INTERNAL_DOMAIN,
                ),
            )
            .subquery("owner")
        )
        view = code_weekly_stats_by_user.c
        query = (
            select(
                owner.c.ldap,
                func.sum(view.merged),
                func.sum(view.loc_merged),
                func.sum(view.reviewed),
                func.sum(view.closed),
            )
            .select_from(owner)
            .join(
                code_weekly_stats_by_user,
                or_(
                    view.user_id == owner.c.user_id,
                    and_(
                        view.source == GERRIT_SOURCE,
                        view.user_id.is_(None),
                        func.lower(view.account) == func.lower(owner.c.ldap),
                    ),
                ),
            )
            .where(view.week_start >= first_week, view.week_start <= last_week)
            .group_by(owner.c.ldap)
        )
        if repos is not None:
            query = query.where(view.repo.in_(repos))
        result = await session.execute(query)
        return {
            ldap: CodeTotals(int(merged), int(loc), int(reviewed), int(closed))
            for ldap, merged, loc, reviewed, closed in result.all()
        }

    async def list_repos(self, session: AsyncSession) -> list[str]:
        """Every repository with any counts, Gerrit or GitHub, sorted."""
        result = await session.execute(
            select(CodeWeeklyStatsEntity.repo)
            .distinct()
            .order_by(CodeWeeklyStatsEntity.repo)
        )
        return list(result.scalars().all())

    async def list_unmatched_github_accounts(
        self, session: AsyncSession
    ) -> dict[str, int]:
        """GitHub accounts that count towards no user, with their merged PRs.

        Args:
            session (AsyncSession): The active async database session.

        Returns:
            dict[str, int]: Numeric GitHub id (as text) to merged pull
            requests over all time, most merges first.
        """
        view = code_weekly_stats_by_user.c
        merged = func.sum(view.merged)
        result = await session.execute(
            select(view.account, merged)
            .where(view.source == GITHUB_SOURCE, view.user_id.is_(None))
            .group_by(view.account)
            .order_by(merged.desc(), view.account)
        )
        return {account: int(total) for account, total in result.all()}

    async def github_ids_by_ldap(
        self, session: AsyncSession, ldaps: list[str]
    ) -> dict[str, int]:
        """The GitHub id each of these ldaps' users has claimed, where one has.

        An ldap stands for the user whose confirmed company address it names,
        as in ``totals_by_ldap``.

        Args:
            session (AsyncSession): The active async database session.
            ldaps (list[str]): Whose GitHub ids to look up.

        Returns:
            dict[str, int]: ldap to numeric GitHub id; ldaps with none are absent.
        """
        if not ldaps:
            return {}
        by_address = {ldap.lower() + INTERNAL_DOMAIN: ldap for ldap in ldaps}
        result = await session.execute(
            select(func.lower(UserEmailsEntity.email), UsersEntity.github_user_id)
            .join(UsersEntity, UsersEntity.user_id == UserEmailsEntity.user_id)
            .where(
                UsersEntity.github_user_id.is_not(None),
                UserEmailsEntity.otp_confirmed.is_(True),
                func.lower(UserEmailsEntity.email).in_(by_address),
            )
        )
        return {
            by_address[address]: int(github_id) for address, github_id in result.all()
        }
