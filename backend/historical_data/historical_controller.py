import asyncio
from contextlib import contextmanager
from http import HTTPStatus

from fastapi import APIRouter, Query
from pydantic import BaseModel

from backend.common.fast_api_response_wrapper import api_response
from backend.common.gerrit_collection import is_gerrit_collection_enabled
from backend.common.permissions import Permission
from backend.utils.permission_decorators import authenticate
from backend.common.api_endpoints import (
    MICROSOFT_BACKFILL_LDAPS_ENDPOINT,
    MICROSOFT_BACKFILL_CHAT_MESSAGES_ENDPOINT,
    JIRA_SYNC_PROJECTS_ENDPOINT,
    JIRA_BACKFILL_ISSUES_ENDPOINT,
    JIRA_UPDATE_ISSUES_ENDPOINT,
    GOOGLE_CALENDAR_PULL_HISTORY_ENDPOINT,
    GERRIT_BACKFILL_CHANGES_ENDPOINT,
    GERRIT_BACKFILL_PROJECTS_ENDPOINT,
    GOOGLE_CHAT_SYNC_HISTORY_MESSAGES_ENDPOINT,
    CHAT_WEEKLY_RECOUNT_ENDPOINT,
)

GERRIT_COLLECTION_DISABLED_MESSAGE = (
    "Gerrit collection is disabled; nothing was backfilled."
)


class GoogleCalendarPullRequest(BaseModel):
    start_date: str | None = None
    end_date: str | None = None


class GerritBackfillRequest(BaseModel):
    statuses: list[str] | None = None


def _gerrit_collection_disabled_response():
    """Answer 200 with success=False when Gerrit collection is off;
    nothing is written and the cache is left alone.
    """
    return api_response(
        success=False,
        message=GERRIT_COLLECTION_DISABLED_MESSAGE,
        data=None,
        status_code=HTTPStatus.OK,
    )


class HistoricalController:
    def __init__(
        self,
        logger,
        microsoft_member_sync_service,
        microsoft_chat_history_sync_service,
        jira_history_sync_service,
        google_calendar_sync_service,
        date_time_utils,
        gerrit_sync_service,
        google_chat_history_sync_service,
        employment_sync_service,
        activity_query_cache,
        jira_weekly_counter,
        meeting_weekly_counter,
        chat_weekly_counter,
        database,
    ):
        """
        Initialize the HistoricalController with required dependencies.

        Args:
            logger: Logger instance.
            microsoft_member_sync_service: MicrosoftMemberSyncService instance.
            microsoft_chat_history_sync_service: MicrosoftChatHistorySyncService instance.
            jira_history_sync_service: JiraHistorySyncService instance
            google_calendar_sync_service: GoogleCalendarSyncService instance.
            date_time_utils: DateTimeUtil instance.
            gerrit_sync_service: GerritSyncService instance.
            google_chat_history_sync_service: GoogleChatHistorySyncService instance
            employment_sync_service: EmploymentSyncService instance.
            activity_query_cache: ActivityQueryCache, cleared after each sync so
                activity queries show the new data straight away -- also when
                the sync fails, since it may have written part of its data.
            jira_weekly_counter: JiraWeeklyCounter, run after each Jira issue
                sync to rewrite the weekly totals.
            meeting_weekly_counter: MeetingWeeklyCounter, run after each
                calendar pull to rewrite the weekly meeting totals.
            chat_weekly_counter: ChatWeeklyCounter, run by the weekly chat
                recount to write the weekly chat totals.
            database: Database, for the session the weekly totals are
                written in.
        """
        self.logger = logger
        self.microsoft_member_sync_service = microsoft_member_sync_service
        self.microsoft_chat_history_sync_service = microsoft_chat_history_sync_service
        self.jira_history_sync_service = jira_history_sync_service
        self.google_calendar_sync_service = google_calendar_sync_service
        self.date_time_utils = date_time_utils
        self.gerrit_sync_service = gerrit_sync_service
        self.google_chat_history_sync_service = google_chat_history_sync_service
        self.employment_sync_service = employment_sync_service
        self.activity_query_cache = activity_query_cache
        self.jira_weekly_counter = jira_weekly_counter
        self.meeting_weekly_counter = meeting_weekly_counter
        self.chat_weekly_counter = chat_weekly_counter
        self.database = database

        self.router = APIRouter(tags=["history"])

        self.router.add_api_route(
            MICROSOFT_BACKFILL_LDAPS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL_SCHEDULED])(
                self.backfill_microsoft_ldaps
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            MICROSOFT_BACKFILL_CHAT_MESSAGES_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL])(
                self.backfill_microsoft_chat_messages
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            JIRA_SYNC_PROJECTS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL_SCHEDULED])(
                self.sync_jira_projects
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            JIRA_BACKFILL_ISSUES_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL])(
                self.backfill_jira_issues
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            JIRA_UPDATE_ISSUES_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_SYNC])(
                self.update_jira_issues
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            GOOGLE_CALENDAR_PULL_HISTORY_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_SYNC])(
                self.pull_calendar_history_api
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            GERRIT_BACKFILL_CHANGES_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL])(
                self.backfill_gerrit_changes
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            GERRIT_BACKFILL_PROJECTS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL])(
                self.backfill_gerrit_projects
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            GOOGLE_CHAT_SYNC_HISTORY_MESSAGES_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_BACKFILL])(
                self.sync_google_chat_history_messages
            ),
            methods=["POST"],
        )
        self.router.add_api_route(
            CHAT_WEEKLY_RECOUNT_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_SYNC])(
                self.recount_chat_weeks
            ),
            methods=["POST"],
        )

    @contextmanager
    def _clearing_activity_cache(self):
        """Clear the activity query cache once the block ends, even by raising."""
        try:
            yield
        finally:
            self.activity_query_cache.clear()

    async def _recount_jira_weeks(self) -> dict:
        """Rewrite the Jira weekly totals from what the sync just stored."""
        async with self.database.session() as session:
            return await self.jira_weekly_counter.recount(session)

    async def _recount_meeting_weeks(self) -> dict:
        """Rewrite the weekly meeting totals from what the pull just stored."""
        async with self.database.session() as session:
            return await self.meeting_weekly_counter.recount(session)

    async def recount_chat_weeks(self):
        """Write the weekly totals of Google Chat and Teams messages.

        The only writer of those totals: chat syncs and backfills store
        messages in Redis and leave the totals to this weekly run.
        """
        with self._clearing_activity_cache():
            async with self.database.session() as session:
                weekly = await self.chat_weekly_counter.recount(session)
        return api_response(
            success=True,
            message="Chat weekly counts rewritten.",
            data={"weekly_counts": weekly},
            status_code=HTTPStatus.OK,
        )

    async def sync_google_chat_history_messages(self):
        """API endpoint to trigger the fetching of messages for all SPACE type Google chat spaces."""
        with self._clearing_activity_cache():
            result = await asyncio.to_thread(
                self.google_chat_history_sync_service.sync_history_messages
            )
        return api_response(
            success=True,
            message="Google Chat messages saved successfully.",
            data=result,
            status_code=HTTPStatus.OK,
        )

    async def update_jira_issues(self, hours: int = Query(None)):
        """
        Incrementally update Jira issues in Redis.

        Query parameter: hours (int), how far back to read. Without it, as the
        daily CronJob calls it, the update reads back to where the last such
        update began, with an overlap, and records when this one began once
        the update and recount succeed. An update with hours records nothing.
        """
        if hours is not None and hours <= 0:
            return api_response(
                success=False,
                message="Invalid 'hours' query parameter.",
                data={},
                status_code=HTTPStatus.BAD_REQUEST,
            )

        scheduled = hours is None
        if scheduled:
            started = self.jira_history_sync_service.now()
            hours = self.jira_history_sync_service.hours_to_update()

        with self._clearing_activity_cache():
            result = await asyncio.to_thread(
                self.jira_history_sync_service.process_update_jira_issues, hours
            )
            weekly = await self._recount_jira_weeks()
        if scheduled:
            self.jira_history_sync_service.record_update(started)
        return api_response(
            success=True,
            message=f"Incremental Jira issues updated successfully for for the past {hours} hour(s).",
            data={"updated_issues": result, "weekly_counts": weekly},
            status_code=HTTPStatus.OK,
        )

    async def backfill_jira_issues(self):
        """Backfill all Jira issues into Redis."""
        with self._clearing_activity_cache():
            result = await asyncio.to_thread(
                self.jira_history_sync_service.backfill_all_jira_issues
            )
            await self._recount_jira_weeks()
        return api_response(
            success=True,
            message="Full Jira issues backfill completed successfully.",
            data=result,
            status_code=HTTPStatus.OK,
        )

    async def backfill_microsoft_ldaps(self):
        """API endpoint to backfill Microsoft 365 user LDAP information into Redis.

        Also refreshes the leave system's employment profiles, which must run
        second: they read the group membership the sync above writes.

        A failing employment refresh is logged and swallowed. The ldap cache is
        read by recruiting and notifications and must not be taken down by the
        leave module; a day-stale leave cache is the cheaper loss. A failing ldap
        sync still fails the request.
        """
        with self._clearing_activity_cache():
            await self.microsoft_member_sync_service.sync_microsoft_members_to_redis()

            try:
                await self.employment_sync_service.sync_employment_profiles_to_redis()
            except Exception:
                self.logger.exception(
                    "Employment profile refresh failed; leave data is stale but the "
                    "LDAP sync above succeeded."
                )

        return api_response(
            success=True,
            message="Microsoft 365 user LDAP information backfilled successfully.",
            data=None,
            status_code=HTTPStatus.OK,
        )

    async def backfill_microsoft_chat_messages(self, chatId: str):
        """API endpoint to backfill Microsoft Teams chat messages: their counts and text."""
        with self._clearing_activity_cache():
            await self.microsoft_chat_history_sync_service.sync_microsoft_chat_messages_by_chat_id(
                chatId
            )
        return api_response(
            success=True,
            message=f"Microsoft Teams chat messages for chat ID {chatId} backfilled successfully.",
            data=None,
            status_code=HTTPStatus.OK,
        )

    async def sync_jira_projects(self):
        """Import all Jira project IDs and their display names into Redis."""
        with self._clearing_activity_cache():
            result = await asyncio.to_thread(
                self.jira_history_sync_service.sync_jira_projects_id_and_name_mapping
            )
        return api_response(
            success=True,
            message="Jira projects imported successfully.",
            data={"imported_projects": result},
            status_code=HTTPStatus.OK,
        )

    async def pull_calendar_history_api(self, request_body: GoogleCalendarPullRequest):
        """
        Endpoint to trigger fetching and caching Google Calendar history.

        With no dates, as the daily CronJob calls it, it pulls from the day
        after the last such pull up to today, so a missed day is caught up,
        and records how far it got once the pull and recount succeed. A pull
        with dates pulls those and records nothing.

        Note:
            Due to Google Admin Reports API limitations, this endpoint only
            supports synchronizing data within the last 180 days.

            Run a pull that reaches back before the activity window away from
            the daily pull (10:50 UTC). Each pull ends by trimming meetings
            before the window from Redis, so the daily one can delete what a
            backfill has just stored before the backfill counts it; what the
            backfill would have added to those weeks is then lost.
        """
        daily = not (request_body.start_date or request_body.end_date)
        if daily:
            time_min, time_max = self.google_calendar_sync_service.daily_range()
        else:
            time_min, time_max = self.date_time_utils.resolve_start_end_timestamps(
                request_body.start_date, request_body.end_date
            )

        with self._clearing_activity_cache():
            await asyncio.to_thread(
                self.google_calendar_sync_service.pull_calendar_history,
                time_min,
                time_max,
            )
            weekly = await self._recount_meeting_weeks()
        if daily:
            self.google_calendar_sync_service.record_daily_pull(time_max)

        return api_response(
            success=True,
            message=f"Google Calendar history pulled and cached from {time_min} to {time_max}.",
            data={"weekly_counts": weekly},
            status_code=HTTPStatus.OK,
        )

    async def backfill_gerrit_changes(self, request_body: GerritBackfillRequest):
        """API endpoint to backfill Gerrit changes into Redis.

        Returns 200 with ``success: false`` without touching the Gerrit service
        while collection is disabled; see GERRIT_COLLECTION_ENABLED.
        """
        if not is_gerrit_collection_enabled():
            return _gerrit_collection_disabled_response()

        with self._clearing_activity_cache():
            await asyncio.to_thread(
                self.gerrit_sync_service.fetch_and_store_changes,
                statuses=request_body.statuses,
            )

        return api_response(
            success=True,
            message="Gerrit changes backfilled successfully.",
            data="",
            status_code=HTTPStatus.OK,
        )

    async def backfill_gerrit_projects(self):
        """API endpoint to backfill Gerrit changes into Redis.

        Returns 200 with ``success: false`` without touching the Gerrit service
        while collection is disabled; see GERRIT_COLLECTION_ENABLED.
        """
        if not is_gerrit_collection_enabled():
            return _gerrit_collection_disabled_response()

        with self._clearing_activity_cache():
            count = await asyncio.to_thread(
                self.gerrit_sync_service.sync_gerrit_projects
            )

        return api_response(
            success=True,
            message="Gerrit projects backfilled successfully.",
            data={"project_count": count},
            status_code=HTTPStatus.OK,
        )
