from dataclasses import dataclass
from datetime import date

from sqlalchemy import (
    String,
    and_,
    column,
    delete,
    exists,
    func,
    insert,
    or_,
    select,
    values,
)
from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.constants import INTERNAL_GOOGLE_ACCOUNT_DOMAIN as INTERNAL_DOMAIN
from backend.entity.issue_weekly_stats_entity import (
    IssueWeeklyStatsEntity,
    issue_weekly_stats_by_user,
)
from backend.entity.user_emails_entity import UserEmailsEntity

JIRA_SOURCE = "jira"
LINEAR_SOURCE = "linear"


@dataclass(frozen=True)
class IssueWeekCounts:
    """One account's finished tasks in one project for one week."""

    account: str
    project: str
    week_start: date
    done: int = 0
    done_points: float = 0.0


@dataclass(frozen=True)
class IssueTotals:
    """Finished tasks added up over a range of weeks."""

    done: int = 0
    done_points: float = 0.0


class IssueWeeklyStatsRepository:
    """Database operations for issue_weekly_stats and its by-user view."""

    async def replace_weeks(
        self,
        session: AsyncSession,
        source: str,
        week_starts: set[date],
        rows: list[IssueWeekCounts],
    ) -> None:
        """Make the given weeks hold exactly these rows for one source.

        Every row of that source in those weeks is deleted first, so an
        account whose count for a week fell to nothing loses its row instead
        of keeping a stale one. Other sources are never touched. Rows with
        nothing done are not stored.

        Args:
            session (AsyncSession): The active async database session.
            source (str): JIRA_SOURCE or LINEAR_SOURCE.
            week_starts (set[date]): The Mondays being recomputed.
            rows (list[IssueWeekCounts]): The new rows; each must fall in one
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
            delete(IssueWeeklyStatsEntity).where(
                IssueWeeklyStatsEntity.source == source,
                IssueWeeklyStatsEntity.week_start.in_(week_starts),
            )
        )
        new_rows = [
            {
                "source": source,
                "account": row.account,
                "project": row.project,
                "week_start": row.week_start,
                "done": row.done,
                "done_points": row.done_points,
            }
            for row in rows
            if row.done
        ]
        if new_rows:
            await session.execute(insert(IssueWeeklyStatsEntity), new_rows)

    async def has_rows(self, session: AsyncSession, source: str) -> bool:
        """Whether a source has written any rows yet.

        Args:
            session (AsyncSession): The active async database session.
            source (str): JIRA_SOURCE or LINEAR_SOURCE.

        Returns:
            bool: True once any row of that source exists.
        """
        result = await session.execute(
            select(exists().where(IssueWeeklyStatsEntity.source == source))
        )
        return bool(result.scalar())

    async def linear_accounts_by_ldap(
        self, session: AsyncSession, ldaps: list[str]
    ) -> dict[str, set[str]]:
        """The Linear accounts whose tasks count towards each ldap.

        The same accounts ``totals_by_ldap`` adds up Linear rows for: every
        confirmed address, lowercase, of the user whose confirmed company
        address the ldap names, and the company address itself, which stands
        for a leaver without a Purrf account.

        Args:
            session (AsyncSession): The active async database session.
            ldaps (list[str]): Whose accounts to look up.

        Returns:
            dict[str, set[str]]: Every ldap given, to its addresses.
        """
        accounts = {ldap: {ldap.lower() + INTERNAL_DOMAIN} for ldap in ldaps}
        if not ldaps:
            return accounts
        by_address: dict[str, list[str]] = {}
        for ldap in accounts:
            by_address.setdefault(ldap.lower() + INTERNAL_DOMAIN, []).append(ldap)
        owner = UserEmailsEntity.__table__.alias("owner")
        result = await session.execute(
            select(func.lower(owner.c.email), func.lower(UserEmailsEntity.email))
            .join(UserEmailsEntity, UserEmailsEntity.user_id == owner.c.user_id)
            .where(
                owner.c.otp_confirmed.is_(True),
                func.lower(owner.c.email).in_(by_address),
                UserEmailsEntity.otp_confirmed.is_(True),
            )
        )
        for address, email in result.all():
            for ldap in by_address[address]:
                accounts[ldap].add(email)
        return accounts

    async def totals_by_ldap(
        self,
        session: AsyncSession,
        ldaps: list[str],
        first_week: date,
        last_week: date,
        projects: list[str] | None = None,
    ) -> dict[str, IssueTotals]:
        """Jira and Linear tasks added up per ldap over a range of weeks.

        An ldap stands for the user whose confirmed company address it names,
        and every row that user holds counts, whichever source and address it
        came from. A Jira row under this ldap counts too when it names no
        user, so a leaver without a Purrf account keeps their history; so does
        a Linear row under the ldap's company address.

        Args:
            session (AsyncSession): The active async database session.
            ldaps (list[str]): Whose counts to add up.
            first_week (date): Monday of the first week, inclusive.
            last_week (date): Monday of the last week, inclusive.
            projects (list[str] | None): Only these projects; None for all.

        Returns:
            dict[str, IssueTotals]: Per ldap with any counts; ldaps with none
            are absent.
        """
        # A repeated ldap would join every row twice.
        ldaps = list(dict.fromkeys(ldaps))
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
        view = issue_weekly_stats_by_user.c
        query = (
            select(owner.c.ldap, func.sum(view.done), func.sum(view.done_points))
            .select_from(owner)
            .join(
                issue_weekly_stats_by_user,
                or_(
                    view.user_id == owner.c.user_id,
                    and_(
                        view.user_id.is_(None),
                        or_(
                            and_(
                                view.source == JIRA_SOURCE,
                                func.lower(view.account) == func.lower(owner.c.ldap),
                            ),
                            and_(
                                view.source == LINEAR_SOURCE,
                                func.lower(view.account)
                                == func.lower(owner.c.ldap) + INTERNAL_DOMAIN,
                            ),
                        ),
                    ),
                ),
            )
            .where(view.week_start >= first_week, view.week_start <= last_week)
            .group_by(owner.c.ldap)
        )
        if projects is not None:
            query = query.where(view.project.in_(projects))
        result = await session.execute(query)
        return {
            ldap: IssueTotals(int(done), float(points))
            for ldap, done, points in result.all()
        }
