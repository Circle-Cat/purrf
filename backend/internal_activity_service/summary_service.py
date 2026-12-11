from backend.internal_activity_service.activity_query_cache import (
    SUMMARY_QUERY,
)
from backend.common.constants import MicrosoftAccountStatus, MicrosoftGroups
from backend.common.constants import TaskStatus, ldap_from_email_rows
from backend.dto.user_context_dto import UserContextDto
from backend.dto.internal_activity_summary_response_dto import ActivitySummaryDto


class SummaryService:
    def __init__(
        self,
        ldap_service,
        microsoft_chat_analytics_service,
        google_calendar_analytics_service,
        google_chat_analytics_service,
        task_analytics_service,
        code_activity_service,
        date_time_util,
        user_emails_repository,
        activity_query_cache,
    ):
        """
        Initialize the SummaryService with required dependencies.

        Args:
            ldap_service: LdapService instance.
            microsoft_chat_analytics_service: MicrosoftChatAnalyticsService instance.
            google_calendar_analytics_service: GoogleCalendarAnalyticsService instance.
            google_chat_analytics_service: GoogleChatAnalyticsService instance.
            date_time_util: DateTimeUtil instance.
            code_activity_service: CodeActivityService, for merged pull requests
                and lines, Gerrit and GitHub together.
            date_time_util: DateTimeUtil instance.
            user_emails_repository: UserEmailsRepository instance.
            activity_query_cache: ActivityQueryCache shared by the activity read paths.
        """
        self.ldap_service = ldap_service
        self.microsoft_chat_analytics_service = microsoft_chat_analytics_service
        self.google_calendar_analytics_service = google_calendar_analytics_service
        self.google_chat_analytics_service = google_chat_analytics_service
        self.task_analytics_service = task_analytics_service
        self.code_activity_service = code_activity_service
        self.date_time_util = date_time_util
        self.user_emails_repository = user_emails_repository
        self.activity_query_cache = activity_query_cache

    async def _search_summary_data(
        self, session, ldaps: list[str], start_date, end_date, zone=None
    ) -> list:
        """Private method to fetch summary data for given LDAPs.

        Code, finished task, meeting and chat counts can come from Postgres,
        which is read asynchronously, so they are read before the cached
        computation rather than inside it. Each row also carries the days the code counts
        cover, ``code_week_start`` and ``code_week_end``: see
        CodeActivityService.covered_days.
        """
        if not ldaps:
            return []

        start_dt, end_dt = self.date_time_util.get_start_end_timestamps(
            start_date, end_date, zone
        )
        code_totals = await self.code_activity_service.totals_by_ldap(
            session, ldaps, start_date, end_date, zone
        )
        week_start, week_end = self.code_activity_service.covered_days(
            start_date, end_date, zone
        )
        task_summary = await self.task_analytics_service.get_issues_summary(
            session,
            status_list=[TaskStatus.DONE],
            ldaps=ldaps,
            project_ids=None,
            start_date=start_date,
            end_date=end_date,
            zone=zone,
        )
        meeting_hours = (
            await self.google_calendar_analytics_service.meeting_hours_by_ldap(
                session, ldaps, start_dt, end_dt
            )
        )
        ms_chat_data = (
            await self.microsoft_chat_analytics_service.count_microsoft_chat_messages_in_date_range(
                session,
                ldap_list=ldaps,
                start_date=start_date,
                end_date=end_date,
                zone=zone,
            )
        ).get("result", {})
        google_chat_data = (
            await self.google_chat_analytics_service.count_messages(
                session,
                sender_ldaps=ldaps,
                start_date=start_date,
                end_date=end_date,
                zone=zone,
            )
        ).get("result", {})
        rows = self.activity_query_cache.get_or_compute(
            SUMMARY_QUERY,
            # One row per ldap, in the order given.
            (
                self.activity_query_cache.ordered(ldaps),
                start_dt.isoformat(),
                end_dt.isoformat(),
            ),
            end_dt,
            lambda: self._compute_summary_data(
                ldaps,
                code_totals,
                task_summary,
                meeting_hours,
                ms_chat_data,
                google_chat_data,
            ),
        )
        return [
            {
                **row,
                "code_week_start": week_start.isoformat(),
                "code_week_end": week_end.isoformat(),
            }
            for row in rows
        ]

    def _compute_summary_data(
        self,
        ldaps: list[str],
        code_totals,
        task_summary,
        meeting_hours_data,
        ms_chat_data,
        google_chat_data,
    ) -> list:
        """Uncached body of _search_summary_data."""

        summary_data = []
        for ldap_user in ldaps:
            ms_chat_count = ms_chat_data.get(ldap_user, 0)

            google_chat_spaces = google_chat_data.get(ldap_user, {})
            google_chat_count = (
                sum(google_chat_spaces.values())
                if isinstance(google_chat_spaces, dict)
                else 0
            )

            chat_count = ms_chat_count + google_chat_count

            meeting_hours = (
                meeting_hours_data.get(ldap_user, 0)
                if isinstance(meeting_hours_data, dict)
                else 0
            )

            # Gerrit changes and GitHub pull requests, added together.
            code = code_totals.get(ldap_user)
            cl_merged = code.merged if code else 0
            loc_merged = code.loc_merged if code else 0

            task_done_count = task_summary.get(ldap_user, {}).get("done_count", 0)

            summary_data.append({
                "ldap": ldap_user,
                "chat_count": chat_count,
                "meeting_hours": meeting_hours,
                "cl_merged": cl_merged,
                "loc_merged": loc_merged,
                "task_done": task_done_count,
            })

        return summary_data

    def _summary_mapper(self, summary_dict: dict) -> ActivitySummaryDto:
        """
        Map raw summary data (dict) to ActivitySummaryDto.

        This mapper is intentionally kept separate from _search_summary_data
        to avoid changing the existing summary API response format.
        """
        return ActivitySummaryDto(
            ldap=summary_dict.get("ldap", ""),
            chat_count=summary_dict.get("chat_count", 0),
            meeting_hours=summary_dict.get("meeting_hours", 0.0),
            cl_merged=summary_dict.get("cl_merged", 0),
            loc_merged=summary_dict.get("loc_merged", 0),
            task_done=summary_dict.get("task_done", 0),
            code_week_start=summary_dict.get("code_week_start"),
            code_week_end=summary_dict.get("code_week_end"),
        )

    async def get_summary(
        self, session, start_date, end_date, groups_list, include_terminated, zone=None
    ):
        """
        Get summary data for a list of groups, optionally including terminated users.
        Delegates actual data aggregation to _search_summary_data.

        Args:
            session (AsyncSession): The active async database session.
        """
        status = (
            MicrosoftAccountStatus.ALL
            if include_terminated
            else MicrosoftAccountStatus.ACTIVE
        )

        ldap_mapping = self.ldap_service.get_ldaps_by_status_and_group(
            status=status,
            groups=[MicrosoftGroups(g) for g in groups_list],
        )

        user_ldaps = []
        for group_data in ldap_mapping.values():
            for status_data in group_data.values():
                user_ldaps.extend(status_data.keys())

        # Call private method to aggregate summary data
        return await self._search_summary_data(
            session, user_ldaps, start_date, end_date, zone
        )

    async def get_my_summary(
        self,
        session,
        user: UserContextDto,
        start_date=None,
        end_date=None,
        zone=None,
    ) -> ActivitySummaryDto:
        """
        Get summary data for the current user.

        The ldap comes from a confirmed company address on the user's account,
        whichever address they signed in with. The address they signed in with
        is not read as one: an outside address's local part could equal an
        employee's ldap and show that employee's activity.

        Args:
            session (AsyncSession): The active async database session.
            user (UserContextDto): The current user's context.
            start_date (str | None): Optional start date.
            end_date (str | None): Optional end date.
            zone (str | None): Time zone the days are taken in; None for UTC.

        Returns:
            ActivitySummaryDto: Activity summary for the current user. Metrics default to zero when no activity data is found.

        Raises:
            PermissionError: The account holds no confirmed company address.
        """
        rows = (
            await self.user_emails_repository.list_by_user_id(session, user.user_id)
            if user.user_id is not None
            else []
        )
        ldap = ldap_from_email_rows(
            rows, directory_ldaps=self.ldap_service.get_directory_ldaps()
        )
        if ldap is None:
            raise PermissionError(
                "The activity summary needs a confirmed CircleCat address on the account."
            )

        data = await self._search_summary_data(
            session, [ldap], start_date, end_date, zone
        )

        if not data:
            return ActivitySummaryDto(ldap=ldap)

        return self._summary_mapper(data[0])
