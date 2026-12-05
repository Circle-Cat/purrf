from backend.internal_activity_service.activity_query_cache import (
    JIRA_ISSUES_SUMMARY_QUERY,
    JIRA_ISSUE_DETAIL_QUERY,
)
from backend.common.constants import (
    JIRA_ISSUE_DETAILS_KEY,
    JIRA_PROJECTS_KEY,
    JiraIssueStatus,
    JIRA_LDAP_PROJECT_STATUS_INDEX_KEY,
)
from backend.internal_activity_service.pipeline_results import (
    checked_pipeline_results,
)
from datetime import datetime, timezone
from itertools import product
from collections import defaultdict

from backend.common.activity_window import resolve_range
from backend.common.linear_client import NO_PROJECT
from backend.repository.issue_weekly_stats_repository import IssueTotals


class JiraAnalyticsService:
    def __init__(
        self,
        logger,
        redis_client,
        date_time_util,
        ldap_service,
        retry_utils,
        activity_query_cache,
        database,
        issue_weekly_stats_repository,
        linear_issues,
        today=lambda: datetime.now(timezone.utc).date(),
    ):
        """
        Initializes the JiraAnalyticsService.

        Args:
            logger: The logger instance for logging messages.
            redis_client: The Redis client instance.
            date_time_util: A DateTimeUtil instance for handling date and time operations.
            ldap_service: A LdapService instance for performing LDAP lookups.
            retry_utils: A RetryUtils for handling retries on transient errors.
            activity_query_cache: ActivityQueryCache shared by the activity read paths.
            database: Database, for read-only sessions.
            issue_weekly_stats_repository: IssueWeeklyStatsRepository, for
                finished issues before the activity window.
            linear_issues: LinearIssues, for Linear issues inside the window
                and open right now.
            today: Today's UTC date; replaceable in tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.date_time_util = date_time_util
        self.ldap_service = ldap_service
        self.retry_utils = retry_utils
        self.activity_query_cache = activity_query_cache
        self.database = database
        self.issue_weekly_stats_repository = issue_weekly_stats_repository
        self.linear_issues = linear_issues
        self.today = today

        if not self.logger:
            raise ValueError("Logger not provided.")
        if not self.redis_client:
            raise ValueError("Redis client not created.")
        if not self.retry_utils:
            raise ValueError("Retry utils not provided.")
        if not self.date_time_util:
            raise ValueError("Date time util not provided.")
        if not self.ldap_service:
            raise ValueError("Ldap service not provided.")

    def get_all_jira_projects(self) -> dict[str, str]:
        """
        Retrieve all Jira project names stored in Redis hash 'jira:project'.

        Returns:
            dict[str, str]: Mapping of project_id (as str) to project_name
        """
        project_data = self.retry_utils.get_retry_on_transient(
            self.redis_client.hgetall, JIRA_PROJECTS_KEY
        )
        return project_data

    async def get_issues_summary(
        self,
        status_list: list[JiraIssueStatus] | None,
        ldaps: list[str] | None,
        project_ids: list[str] | None,
        start_date: str | None,
        end_date: str | None,
    ) -> dict[str, any]:
        """
        Retrieve a summary of Jira issues grouped by status for given users (ldaps) and projects
        within a specified date range. Optionally calculates the total story points for DONE issues.

        Finished issues follow the activity window (see
        ``backend.common.activity_window``). A range starting inside it is
        counted to the day. Any other range covers every whole week it
        touches, and its count and story points come from the weekly totals;
        its issue list is whatever Redis still holds for those weeks, so it can
        be shorter than the count. In-progress and to-do issues are always the
        current ones, whatever the range.

        Linear issues add to the counts, never to the lists. Projects asked
        for may be Jira's or Linear's (NO_PROJECT for Linear issues in none),
        and each source counts only its own. Inside the window Linear's
        finished issues are counted from Redis; whole weeks already hold both
        in the weekly totals. An ldap's Linear issues are those assigned to
        any confirmed address of its user, or to its company address.

        Args:
            status_list : list[JiraIssueStatus] | None
                List of Jira issue statuses to include (e.g., DONE, IN_PROGRESS, TODO).
                If None, defaults to all three.
            ldaps : list[str] | None
                List of user LDAPs to include in the summary. If None, uses all active interns and employees.
            project_ids : list[str] | None
                Jira and Linear project IDs to include. If None, every project
                of both.
            start_date : str | None
                Start date of the range (ISO format or other accepted by date_time_util).
                If None, a default range is used.
            end_date : str | None
                End date of the range. If None, a default range is used.

        Returns:
            dict[str, any]
                Dictionary containing:
                - "time_range": the days finished issues were counted over,
                  'start_dt' and 'end_dt' in ISO format, and 'whole_weeks',
                  True when the range was widened to whole weeks.
                - For each ldap:
                    - A list of issue IDs for each requested status.
                    - "done_count": int, how many issues were finished.
                    - "in_progress_count" and "todo_count": int, how many
                      issues are in progress and still to do right now; 0
                      for a status not asked for.
                    - "done_story_points_total": float, sum of story points for DONE issues (0.0 if none or not requested).

        Example structure:
        {
            "time_range": {
                "start_dt": "2023-01-01T00:00:00+00:00",
                "end_dt": "2023-01-31T23:59:59.999999+00:00",
                "whole_weeks": False
            },
            "user1": {
                "done": ["done-issue-1", "done-issue-2"],
                "in_progress": ["inprogress-issue-1"],
                "todo": [],
                "done_count": 2,
                "in_progress_count": 1,
                "todo_count": 0,
                "done_story_points_total": 8.0
            }
        }
        """
        start_dt, end_dt = self.date_time_util.get_start_end_timestamps(
            start_date, end_date
        )
        covered = resolve_range(start_dt.date(), end_dt.date(), self.today())
        status_list = status_list or [
            JiraIssueStatus.DONE,
            JiraIssueStatus.IN_PROGRESS,
            JiraIssueStatus.TODO,
        ]
        ldaps = ldaps or self.ldap_service.get_all_active_interns_and_employees_ldaps()
        # The weekly totals keep projects since removed from Jira's list, so
        # with no projects asked for they are read unfiltered.
        weekly_projects = list(project_ids) if project_ids else None
        if weekly_projects is None:
            linear_projects = None
            project_ids = list(self.get_all_jira_projects())
        else:
            linear_ids = self.linear_issues.project_names().keys() | {NO_PROJECT}
            linear_projects = [p for p in weekly_projects if p in linear_ids]
            project_ids = [p for p in weekly_projects if p not in linear_ids]

        cache = self.activity_query_cache
        summary = cache.get_or_compute(
            JIRA_ISSUES_SUMMARY_QUERY,
            (
                cache.unordered([status.value for status in status_list]),
                cache.unordered(ldaps),
                # Issues are listed project by project, so order shows.
                cache.ordered(project_ids),
                covered.start.isoformat(),
                covered.end.isoformat(),
            ),
            covered.end,
            lambda: self._get_issues_summary(
                status_list, ldaps, project_ids, covered.start, covered.end
            ),
        )
        summary["time_range"]["whole_weeks"] = not covered.exact

        done = JiraIssueStatus.DONE in status_list
        read_weekly = done and not covered.exact
        counts_linear = linear_projects is None or bool(linear_projects)
        linear_done = done and covered.exact and counts_linear
        linear_open = counts_linear and (
            JiraIssueStatus.IN_PROGRESS in status_list
            or JiraIssueStatus.TODO in status_list
        )
        weekly = None
        linear_accounts = {}
        if read_weekly or linear_done or linear_open:
            async with self.database.session() as session:
                if read_weekly:
                    weekly = await self.issue_weekly_stats_repository.totals_by_ldap(
                        session,
                        ldaps,
                        covered.first_week,
                        covered.last_week,
                        weekly_projects,
                    )
                if linear_done or linear_open:
                    linear_accounts = await self.issue_weekly_stats_repository.linear_accounts_by_ldap(
                        session, ldaps
                    )
        emails = {email for accounts in linear_accounts.values() for email in accounts}
        done_by_email = (
            self.linear_issues.done_counts(
                emails, covered.start, covered.end, linear_projects
            )
            if linear_done
            else {}
        )
        in_progress_by_email, todo_by_email = (
            self.linear_issues.current_open_counts(emails, linear_projects)
            if linear_open
            else ({}, {})
        )
        # Both come back together; a status not asked for counts nothing.
        if JiraIssueStatus.IN_PROGRESS not in status_list:
            in_progress_by_email = {}
        if JiraIssueStatus.TODO not in status_list:
            todo_by_email = {}

        def linear(counts, ldap):
            return sum(counts.get(email, 0) for email in linear_accounts.get(ldap, ()))

        for ldap in ldaps:
            row = summary[ldap]
            if weekly is None:
                row["done_count"] = len(row[JiraIssueStatus.DONE.value]) + linear(
                    done_by_email, ldap
                )
            else:
                totals = weekly.get(ldap, IssueTotals())
                row["done_count"] = totals.done
                row["done_story_points_total"] = totals.done_points
            row["in_progress_count"] = len(
                row[JiraIssueStatus.IN_PROGRESS.value]
            ) + linear(in_progress_by_email, ldap)
            row["todo_count"] = len(row[JiraIssueStatus.TODO.value]) + linear(
                todo_by_email, ldap
            )
        return summary

    def _get_issues_summary(
        self,
        status_list: list[JiraIssueStatus],
        ldaps: list[str],
        project_ids: list[str],
        start_dt: datetime,
        end_dt: datetime,
    ) -> dict[str, any]:
        """Uncached Redis read for get_issues_summary, over resolved arguments."""
        start_score = self.date_time_util.format_datetime_to_int(start_dt)
        end_score = self.date_time_util.format_datetime_to_int(end_dt)

        self.logger.info(
            "Get jira issues summary with status_list=%s, ldaps=%s, project_ids=%s, start_dt=%s, end_dt=%s",
            status_list,
            ldaps,
            project_ids,
            start_dt,
            end_dt,
        )

        final_result: dict[str, dict[str, list[str] | float]] = defaultdict(
            lambda: defaultdict(list)
        )
        final_result["time_range"] = {
            "start_dt": start_dt.isoformat(),
            "end_dt": end_dt.isoformat(),
        }
        for ldap in ldaps:
            final_result[ldap]["done_story_points_total"] = 0.0
            for status in [
                JiraIssueStatus.DONE,
                JiraIssueStatus.IN_PROGRESS,
                JiraIssueStatus.TODO,
            ]:
                final_result[ldap][status.value] = []

        first_pipeline = self.redis_client.pipeline()
        request_keys_and_info = []
        should_calculate_story_points = JiraIssueStatus.DONE in status_list

        for ldap, status, project_id in product(ldaps, status_list, project_ids):
            redis_key = JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
                ldap=ldap, project_id=project_id, status=status.value
            )
            if JiraIssueStatus.DONE == status:
                first_pipeline.zrange(redis_key, start_score, end_score, byscore=True)
            else:
                first_pipeline.smembers(redis_key)
            request_keys_and_info.append((ldap, status))

        first_results = checked_pipeline_results(
            self.retry_utils.execute_pipeline(first_pipeline),
            len(request_keys_and_info),
        )

        if not should_calculate_story_points:
            for (ldap, status), result in zip(request_keys_and_info, first_results):
                if result:
                    final_result[ldap][status.value].extend(list(result))
                    self.logger.debug(
                        "Redis result for ldap=%s, status=%s: %s", ldap, status, result
                    )

            return final_result
        else:
            story_point_pipeline = self.redis_client.pipeline()

            issue_info_for_story_point_retrieval = []
            for (ldap, status), result in zip(request_keys_and_info, first_results):
                self.logger.debug(
                    "Redis result for ldap=%s, status=%s: %s", ldap, status, result
                )

                if JiraIssueStatus.DONE != status:
                    final_result[ldap][status.value].extend(list(result))
                else:
                    final_result[ldap][status.value].extend(result)

                    for issue_id in result:
                        story_point_pipeline.hget(
                            JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id),
                            "story_point",
                        )
                        issue_info_for_story_point_retrieval.append((issue_id, ldap))

            story_point_results = checked_pipeline_results(
                self.retry_utils.execute_pipeline(story_point_pipeline),
                len(issue_info_for_story_point_retrieval),
            )

            for story_point_data, (issue_id, ldap) in zip(
                story_point_results, issue_info_for_story_point_retrieval
            ):
                if story_point_data:
                    story_point = float(story_point_data)
                    final_result[ldap]["done_story_points_total"] += story_point

                    self.logger.debug(
                        "Added story_point=%s to ldap=%s, total now=%s",
                        story_point,
                        ldap,
                        final_result[ldap]["done_story_points_total"],
                    )

            return dict(final_result)

    def process_get_issue_detail_batch(self, issue_ids: list[str]) -> list[dict]:
        """
        Fetch issue details from Redis and return as a list of dicts.

        Each dict contains 'issue_id' and all fields from the Redis hash.
        Missing fields are filled with None.

        Args:
            issue_ids (list[str]): A list of Jira issue IDs to fetch from Redis.

        Returns:
            list[dict]: A list of dictionaries where each dictionary represents one
                        Jira issue with its metadata. Example:
                        [
                            {"issue_id": "issue-1", "field1": "value1", "field2": "value2"},
                            {"issue_id": "issue-2", "field1": "value1", "field2": "value2"},
                            {"issue_id": "issue-3", "field1": None, "field2": None}
                        ]

        """
        if not issue_ids:
            raise ValueError("issue_ids cannot be empty")

        return self.activity_query_cache.get_or_compute(
            JIRA_ISSUE_DETAIL_QUERY,
            self.activity_query_cache.ordered(issue_ids),
            None,
            lambda: self._get_issue_detail_batch(issue_ids),
        )

    def _get_issue_detail_batch(self, issue_ids: list[str]) -> list[dict]:
        """Uncached body of process_get_issue_detail_batch."""
        pipeline = self.redis_client.pipeline()
        for issue_id in issue_ids:
            redis_key = JIRA_ISSUE_DETAILS_KEY.format(issue_id=issue_id)
            pipeline.hgetall(redis_key)

        pipeline_results = checked_pipeline_results(
            self.retry_utils.execute_pipeline(pipeline),
            len(issue_ids),
        )

        all_fields = {
            field
            for redis_value in pipeline_results
            if redis_value
            for field in redis_value.keys()
        }
        result_list = [
            {
                "issue_id": issue_id,
                **{
                    field: redis_value.get(field) if redis_value else None
                    for field in all_fields
                },
            }
            for issue_id, redis_value in zip(issue_ids, pipeline_results)
        ]

        return result_list
