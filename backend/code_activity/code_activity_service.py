from datetime import datetime, timedelta, timezone

from backend.code_activity.github_events import GitHubEvents
from backend.code_activity.github_sync_service import OPEN_PULLS_KEY
from backend.common.activity_window import (
    ActivityRange,
    SplitRange,
    day_end,
    split_moments,
    week_monday,
)
from backend.repository.code_weekly_stats_repository import CodeTotals


class CodeActivityService:
    """Code activity per person, Gerrit and GitHub added together.

    Weeks before the activity window (see ``backend.common.activity_window``)
    are read whole from the weekly rows; the window's days are counted to the
    day from the GitHub event sets the sync keeps, and a range across the
    window start adds the two. Gerrit stopped before the window, so it has
    nothing in the sets. When the sets cannot count the window's days (not
    built yet, or left stale by a long sync outage), those days are read as
    whole weeks from the weekly rows too.
    """

    def __init__(
        self,
        logger,
        code_weekly_stats_repository,
        redis_client,
        ldap_service,
        date_time_util,
        today=lambda: datetime.now(timezone.utc).date(),
        now=lambda: datetime.now(timezone.utc),
    ):
        """
        Args:
            logger: Logger instance.
            code_weekly_stats_repository: CodeWeeklyStatsRepository.
            redis_client: Redis client with decoded responses, for the open
                pull request counts the sync keeps.
            ldap_service: LdapService, for the default list of people.
            date_time_util: DateTimeUtil, for reading date ranges.
            today: Today's UTC date; replaceable in tests.
            now: The current moment; replaceable in tests.
        """
        self.logger = logger
        self.code_weekly_stats_repository = code_weekly_stats_repository
        self.redis_client = redis_client
        self.events = GitHubEvents(redis_client)
        self.ldap_service = ldap_service
        self.date_time_util = date_time_util
        self.today = today
        self.now = now

    def _range(
        self, start_date: str | None, end_date: str | None, zone: str | None = None
    ) -> SplitRange:
        """Which weeks code counts for a range read whole and which days to the day."""
        start, end = self.date_time_util.get_start_end_timestamps(
            start_date, end_date, zone
        )
        split = split_moments(start, end, self.today())
        recent = split.recent
        # The end of today stands in for now: a check that passes for it
        # passes for any moment today.
        if recent is None or self.events.covers(recent.start, day_end(self.today())):
            return split
        first_week = split.weeks[0] if split.weeks else recent.first_week
        last_week = week_monday(recent.last_day)
        return SplitRange(
            covered=ActivityRange(
                first_week, last_week + timedelta(days=6), exact=False
            ),
            weeks=(first_week, last_week),
            recent=None,
        )

    def covered(
        self, start_date: str | None, end_date: str | None, zone: str | None = None
    ) -> tuple[datetime, datetime]:
        """The first and last moment code counts for a range really cover.

        The range itself when it is counted to the day, in the zone. Weeks
        read whole start at 00:00 UTC on a Monday, so a range starting before
        the window starts there; it ends at the end of the day asked for, in
        the zone, unless the window's days were read as whole weeks too, when
        it ends at the end of a Sunday, UTC.

        Args:
            start_date: First day, "YYYY-MM-DD"; None for the default range.
            end_date: Last day, "YYYY-MM-DD"; None for the default range.
            zone: Time zone the days are taken in; None for UTC.

        Returns:
            tuple[datetime, datetime]: The first and last moment counted.
        """
        covered = self._range(start_date, end_date, zone).covered
        return covered.start, covered.end

    async def _totals(
        self,
        session,
        ldaps: list[str],
        split: SplitRange,
        repos: list[str] | None = None,
    ) -> dict[str, CodeTotals]:
        """Counts per ldap: the weekly rows' weeks plus the event sets' days."""
        totals: dict[str, CodeTotals] = {}
        if split.weeks is not None:
            totals = await self.code_weekly_stats_repository.totals_by_ldap(
                session, ldaps, *split.weeks, repos
            )
        if split.recent is None:
            return totals
        github_ids = await self.code_weekly_stats_repository.github_ids_by_ldap(
            session, ldaps
        )
        by_id = self.events.totals(
            github_ids.values(), split.recent.start, split.recent.end, repos
        )
        for ldap, github_id in github_ids.items():
            if github_id in by_id:
                totals[ldap] = _added(totals.get(ldap), by_id[github_id])
        return totals

    async def totals_by_ldap(
        self,
        session,
        ldaps: list[str],
        start_date: str | None,
        end_date: str | None,
        zone: str | None = None,
    ) -> dict[str, CodeTotals]:
        """Merged pull requests, merged lines, reviews and closed-unmerged per ldap.

        Args:
            session: AsyncSession, for the weekly totals.
            ldaps: Whose counts to add up.
            start_date: First day, "YYYY-MM-DD"; None for the default range.
            end_date: Last day, "YYYY-MM-DD"; None for the default range.
            zone: Time zone the days are taken in; None for UTC.

        Returns:
            dict[str, CodeTotals]: Per ldap with any counts.
        """
        return await self._totals(
            session, ldaps, self._range(start_date, end_date, zone)
        )

    async def stats(
        self,
        session,
        ldaps: list[str] | None,
        start_date: str | None,
        end_date: str | None,
        repos: list[str] | None = None,
        zone: str | None = None,
    ) -> dict[str, dict]:
        """Every column of the Code report, per ldap.

        ``under_review`` is how many pull requests the person has open right
        now. It is only meaningful for a range that ends today, so for any
        other range it is None, as Gerrit's under-review count was. Gerrit's
        open changes were not archived; this counts GitHub's alone.

        Args:
            session: AsyncSession, for the weekly totals.
            ldaps: Whose counts to show; None or empty for every active intern
                and employee.
            start_date: First day, "YYYY-MM-DD".
            end_date: Last day, "YYYY-MM-DD".
            repos: Only these repositories; None or empty for all.
            zone: Time zone the days are taken in; None for UTC.

        Returns:
            dict[str, dict]: ldap to ``merged``, ``loc_merged``, ``reviewed``,
            ``closed``, ``under_review``, ``code_covered_start`` and
            ``code_covered_end``, the first and last moment counted (see
            ``covered``), and ``code_week_start`` and ``code_week_end``, the
            days those fall on, for every requested ldap.
        """
        if not ldaps:
            ldaps = self.ldap_service.get_all_active_interns_and_employees_ldaps()
        if not ldaps:
            return {}
        _, end = self.date_time_util.get_start_end_timestamps(
            start_date, end_date, zone
        )
        split = self._range(start_date, end_date, zone)
        covered = split.covered
        repos = [r for r in (repos or []) if r] or None
        totals = await self._totals(session, ldaps, split, repos)
        # Today is the asker's, as on the date picker: the end comes back in
        # their zone.
        open_counts = (
            await self._open_counts(session, ldaps)
            if end.date() == self.now().astimezone(end.tzinfo).date()
            else None
        )
        result = {}
        for ldap in ldaps:
            counts = totals.get(ldap, CodeTotals())
            result[ldap] = {
                "merged": counts.merged,
                "loc_merged": counts.loc_merged,
                "reviewed": counts.reviewed,
                "closed": counts.closed,
                "under_review": (
                    None if open_counts is None else open_counts.get(ldap, 0)
                ),
                "code_covered_start": covered.start.isoformat(),
                "code_covered_end": covered.end.isoformat(),
                "code_week_start": covered.start.date().isoformat(),
                "code_week_end": covered.end.date().isoformat(),
            }
        return result

    async def list_repos(self, session) -> list[str]:
        """Every repository with any counts, Gerrit or GitHub."""
        return await self.code_weekly_stats_repository.list_repos(session)

    async def _open_counts(self, session, ldaps: list[str]) -> dict[str, int]:
        """Open, non-draft pull requests per ldap, from the sync's Redis hash.

        Not repository-specific: the sync counts open pull requests per person.
        """
        github_ids = await self.code_weekly_stats_repository.github_ids_by_ldap(
            session, ldaps
        )
        if not github_ids:
            return {}
        by_id = self.redis_client.hgetall(OPEN_PULLS_KEY) or {}
        return {
            ldap: int(by_id.get(str(github_id), 0))
            for ldap, github_id in github_ids.items()
        }


def _added(first: CodeTotals | None, second: CodeTotals) -> CodeTotals:
    """Two sets of counts added together."""
    if first is None:
        return second
    return CodeTotals(
        merged=first.merged + second.merged,
        loc_merged=first.loc_merged + second.loc_merged,
        reviewed=first.reviewed + second.reviewed,
        closed=first.closed + second.closed,
    )
