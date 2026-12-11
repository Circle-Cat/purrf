from backend.internal_activity_service.activity_query_cache import (
    JIRA_ISSUES_SUMMARY_QUERY,
    JIRA_ISSUE_DETAIL_QUERY,
)
from backend.common.constants import (
    DATE_FORMAT_YMD_NOSEP,
    JIRA_BROWSE_URL,
    JIRA_ISSUE_DETAILS_KEY,
    JIRA_PROJECTS_KEY,
    TaskStatus,
    JIRA_LDAP_PROJECT_STATUS_INDEX_KEY,
)
from backend.internal_activity_service.pipeline_results import (
    checked_pipeline_results,
)
from datetime import datetime, timezone
from itertools import product
from collections import defaultdict

from backend.common.activity_window import ActivityRange, split_moments
from backend.common.linear_client import (
    NO_PROJECT,
    STARTED_STATES,
    is_linear_project,
)
from backend.repository.issue_weekly_stats_repository import IssueTotals


# How NO_PROJECT is named where projects are chosen.
NO_PROJECT_NAME = "No project (Linear)"


def _linear_task_status(detail: dict, finished: bool) -> TaskStatus:
    """A stored Linear issue's task status: finished, in progress or to do.

    An open issue's Linear state type decides: started counts as in
    progress, the rest as to do.
    """
    if finished:
        return TaskStatus.DONE
    if detail.get("state_type") in STARTED_STATES:
        return TaskStatus.IN_PROGRESS
    return TaskStatus.TODO


def _linear_issue_detail(identifier: str, detail: dict, finished: bool) -> dict:
    """A stored Linear issue, shaped like a Jira issue's details.

    Linear has no story points. ``finish_date`` is the UTC day it was
    finished, ``YYYYMMDD`` like Jira's; None while it is open.
    """
    completed_at = detail.get("completed_at")
    return {
        "issue_id": identifier,
        "issue_key": identifier,
        "issue_title": detail.get("title"),
        "project_id": detail.get("project_id"),
        "story_point": None,
        "issue_status": _linear_task_status(detail, finished).value,
        "finish_date": (
            datetime.fromisoformat(completed_at)
            .astimezone(timezone.utc)
            .strftime(DATE_FORMAT_YMD_NOSEP)
            if completed_at
            else None
        ),
        "url": detail.get("url"),
        "source": "linear",
    }


class TaskAnalyticsService:
    def __init__(
        self,
        logger,
        redis_client,
        date_time_util,
        ldap_service,
        retry_utils,
        activity_query_cache,
        issue_weekly_stats_repository,
        linear_issues,
        today=lambda: datetime.now(timezone.utc).date(),
    ):
        """
        Initializes the TaskAnalyticsService.

        Args:
            logger: The logger instance for logging messages.
            redis_client: The Redis client instance.
            date_time_util: A DateTimeUtil instance for handling date and time operations.
            ldap_service: A LdapService instance for performing LDAP lookups.
            retry_utils: A RetryUtils for handling retries on transient errors.
            activity_query_cache: ActivityQueryCache shared by the activity read paths.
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

    def get_task_projects(self) -> dict[str, str]:
        """Every Jira and Linear project, by id, to choose tasks from.

        Once Linear has synced, NO_PROJECT stands for its issues in no
        project, as NO_PROJECT_NAME. The ids never clash: Jira's are numbers,
        Linear's UUIDs.

        Returns:
            dict[str, str]: Project id to name.
        """
        projects = dict(self.get_all_jira_projects() or {})
        linear = self.linear_issues.project_names()
        if linear:
            projects.update(linear)
            projects[NO_PROJECT] = NO_PROJECT_NAME
        return projects

    async def get_issues_summary(
        self,
        session,
        status_list: list[TaskStatus] | None,
        ldaps: list[str] | None,
        project_ids: list[str] | None,
        start_date: str | None,
        end_date: str | None,
        zone: str | None = None,
    ) -> dict[str, any]:
        """
        Retrieve a summary of Jira issues grouped by status for given users (ldaps) and projects
        within a specified date range. Optionally calculates the total story points for DONE issues.

        Finished issues follow the activity window (see
        ``backend.common.activity_window``). Weeks before it are read whole
        from the weekly totals, counts and story points only; the window's
        days are counted and listed to the day from Redis; a range across the
        window start adds the two. The issue list therefore holds only the
        window's days. In-progress and to-do issues are always the current
        ones, whatever the range.

        Linear issues are listed and counted with Jira's, by their
        identifiers. Projects asked for may be Jira's or Linear's (NO_PROJECT
        for Linear issues in none), and each source lists only its own. The
        weekly totals hold both. An ldap's Linear issues are those assigned
        to any confirmed address of its user, or to its company address.

        Args:
            session : AsyncSession
                For the weekly totals and the Linear accounts.
            status_list : list[TaskStatus] | None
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
            zone : str | None
                Time zone the days are taken in, such as "Asia/Shanghai";
                None for UTC. Jira keeps the day an issue was finished, UTC,
                which counts as 00:00 UTC that day.

        Returns:
            dict[str, any]
                Dictionary containing:
                - "time_range": the days finished issues were counted over,
                  'start_dt' and 'end_dt' in ISO format, and 'whole_weeks',
                  True when weeks before the window were read whole, so the
                  start moved back to a Monday.
                - For each ldap:
                    - A list of issue IDs for each requested status: Jira's
                      ids, then Linear's identifiers.
                    - "done_count": int, how many issues were finished.
                    - "in_progress_count" and "todo_count": int, how many
                      issues are in progress and still to do right now,
                      the lengths of their lists; 0 for a status not asked
                      for.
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
            start_date, end_date, zone
        )
        split = split_moments(start_dt, end_dt, self.today())
        covered, recent = split.covered, split.recent
        status_list = status_list or [
            TaskStatus.DONE,
            TaskStatus.IN_PROGRESS,
            TaskStatus.TODO,
        ]
        ldaps = ldaps or self.ldap_service.get_all_active_interns_and_employees_ldaps()
        # The weekly totals keep projects since removed from Jira's list, so
        # with no projects asked for they are read unfiltered.
        weekly_projects = list(project_ids) if project_ids else None
        if weekly_projects is None:
            linear_projects = None
            project_ids = list(self.get_all_jira_projects())
        else:
            linear_projects = [p for p in weekly_projects if is_linear_project(p)]
            project_ids = [p for p in weekly_projects if not is_linear_project(p)]

        done = TaskStatus.DONE in status_list
        # Redis lists finished issues for the window's days only.
        redis_statuses = [
            status
            for status in status_list
            if status != TaskStatus.DONE or recent is not None
        ]
        redis_days = recent or covered
        cache = self.activity_query_cache
        summary = cache.get_or_compute(
            JIRA_ISSUES_SUMMARY_QUERY,
            (
                cache.unordered([status.value for status in redis_statuses]),
                cache.unordered(ldaps),
                # Issues are listed project by project, so order shows.
                cache.ordered(project_ids),
                redis_days.start.isoformat(),
                redis_days.end.isoformat(),
            ),
            redis_days.end,
            lambda: self._get_issues_summary(
                redis_statuses, ldaps, project_ids, redis_days
            ),
        )
        summary["time_range"] = {
            "start_dt": covered.start.isoformat(),
            "end_dt": covered.end.isoformat(),
            "whole_weeks": not covered.exact,
        }

        read_weekly = done and split.weeks is not None
        counts_linear = linear_projects is None or bool(linear_projects)
        linear_done = done and counts_linear
        linear_open = counts_linear and (
            TaskStatus.IN_PROGRESS in status_list or TaskStatus.TODO in status_list
        )
        weekly = None
        linear_accounts = {}
        if read_weekly:
            weekly = await self.issue_weekly_stats_repository.totals_by_ldap(
                session, ldaps, *split.weeks, weekly_projects
            )
        if linear_done or linear_open:
            linear_accounts = (
                await self.issue_weekly_stats_repository.linear_accounts_by_ldap(
                    session, ldaps
                )
            )
        emails = {email for accounts in linear_accounts.values() for email in accounts}
        linear_lists = {}
        if linear_done and recent is not None:
            linear_lists[TaskStatus.DONE] = self.linear_issues.done_issues(
                emails, recent.start, recent.end, linear_projects
            )
        if linear_open:
            in_progress, todo = self.linear_issues.open_issues(emails, linear_projects)
            # Both come back together; a status not asked for lists nothing.
            if TaskStatus.IN_PROGRESS in status_list:
                linear_lists[TaskStatus.IN_PROGRESS] = in_progress
            if TaskStatus.TODO in status_list:
                linear_lists[TaskStatus.TODO] = todo

        for ldap in ldaps:
            row = summary[ldap]
            for status, by_email in linear_lists.items():
                for email in sorted(linear_accounts.get(ldap, ())):
                    row[status.value].extend(by_email.get(email, ()))
            row["done_count"] = len(row[TaskStatus.DONE.value])
            if weekly is not None:
                totals = weekly.get(ldap, IssueTotals())
                row["done_count"] += totals.done
                row["done_story_points_total"] += totals.done_points
            row["in_progress_count"] = len(row[TaskStatus.IN_PROGRESS.value])
            row["todo_count"] = len(row[TaskStatus.TODO.value])
        return summary

    def _get_issues_summary(
        self,
        status_list: list[TaskStatus],
        ldaps: list[str],
        project_ids: list[str],
        days: ActivityRange,
    ) -> dict[str, any]:
        """Uncached Redis read for get_issues_summary, over resolved arguments.

        Finished issues are kept by the UTC day they were finished, so they
        are read for the range's days.
        """
        start_dt, end_dt = days.start, days.end
        start_score = self.date_time_util.format_datetime_to_int(days.first_day)
        end_score = self.date_time_util.format_datetime_to_int(days.last_day)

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
                TaskStatus.DONE,
                TaskStatus.IN_PROGRESS,
                TaskStatus.TODO,
            ]:
                final_result[ldap][status.value] = []

        first_pipeline = self.redis_client.pipeline()
        request_keys_and_info = []
        should_calculate_story_points = TaskStatus.DONE in status_list

        for ldap, status, project_id in product(ldaps, status_list, project_ids):
            redis_key = JIRA_LDAP_PROJECT_STATUS_INDEX_KEY.format(
                ldap=ldap, project_id=project_id, status=status.value
            )
            if TaskStatus.DONE == status:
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

                if TaskStatus.DONE != status:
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
        Missing fields are filled with None. A Jira issue's ``url`` links to
        it on Jira, None when its key is not stored. Linear issues, asked for
        by their identifiers, come back in the same shape (see
        _linear_issue_detail) with their ``url`` and ``source`` "linear".

        Args:
            issue_ids (list[str]): Jira issue IDs and Linear identifiers, in
                the order to return them.

        Returns:
            list[dict]: A list of dictionaries where each dictionary represents one
                        Jira or Linear issue with its metadata. Example:
                        [
                            {"issue_id": "issue-1", "field1": "value1", "field2": "value2"},
                            {"issue_id": "issue-2", "field1": "value1", "field2": "value2"},
                            {"issue_id": "issue-3", "field1": None, "field2": None}
                        ]

        """
        if not issue_ids:
            raise ValueError("issue_ids cannot be empty")

        finished, still_open = self.linear_issues.issue_details(issue_ids)
        jira_ids = [i for i in issue_ids if i not in finished and i not in still_open]
        jira = (
            self.activity_query_cache.get_or_compute(
                JIRA_ISSUE_DETAIL_QUERY,
                self.activity_query_cache.ordered(jira_ids),
                None,
                lambda: self._get_issue_detail_batch(jira_ids),
            )
            if jira_ids
            else []
        )
        by_id = {detail["issue_id"]: detail for detail in jira}
        for identifier, detail in finished.items():
            by_id[identifier] = _linear_issue_detail(identifier, detail, True)
        for identifier, detail in still_open.items():
            by_id[identifier] = _linear_issue_detail(identifier, detail, False)
        return [by_id[i] for i in issue_ids]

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
                "url": (
                    JIRA_BROWSE_URL.format(issue_key=redis_value["issue_key"])
                    if redis_value and redis_value.get("issue_key")
                    else None
                ),
            }
            for issue_id, redis_value in zip(issue_ids, pipeline_results)
        ]

        return result_list
