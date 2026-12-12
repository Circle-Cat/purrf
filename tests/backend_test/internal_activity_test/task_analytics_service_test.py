from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import AsyncMock, Mock, MagicMock, patch, ANY, call
from backend.common.exceptions import ActivityDataUnavailableError
from backend.common.linear_client import NO_PROJECT
from backend.common.constants import (
    JIRA_PROJECTS_KEY,
    TaskStatus,
    JIRA_ISSUE_DETAILS_KEY,
)
from backend.internal_activity_service.activity_query_cache import (
    ActivityQueryCache,
)
from backend.internal_activity_service.task_analytics_service import (
    TaskAnalyticsService,
)
from datetime import date, datetime, timedelta, timezone

from backend.repository.issue_weekly_stats_repository import IssueTotals


class TestTaskAnalyticsService(IsolatedAsyncioTestCase):
    def setUp(self):
        self.mock_logger = Mock()
        self.mock_redis = Mock()
        self.mock_date_time_util = Mock()
        self.mock_ldap_service = Mock()
        self.mock_retry_utils = Mock()
        self.mock_session = Mock()
        self.mock_weekly_repo = Mock()
        self.mock_weekly_repo.totals_by_ldap = AsyncMock(return_value={})
        self.mock_weekly_repo.linear_accounts_by_ldap = AsyncMock(return_value={})
        self.mock_linear = Mock()
        self.mock_linear.done_issues.return_value = {}
        self.mock_linear.open_issues.return_value = ({}, {})
        self.mock_linear.issue_details.return_value = ({}, {})

        # Make retry util execute the function directly
        self.mock_retry_utils.get_retry_on_transient.side_effect = (
            lambda func, *args, **kwargs: func(*args, **kwargs)
        )
        self.mock_retry_utils.execute_pipeline.side_effect = (
            lambda pipeline: pipeline.execute()
        )

        self.jira_service = TaskAnalyticsService(
            logger=self.mock_logger,
            redis_client=self.mock_redis,
            date_time_util=self.mock_date_time_util,
            ldap_service=self.mock_ldap_service,
            retry_utils=self.mock_retry_utils,
            activity_query_cache=ActivityQueryCache(logger=Mock()),
            issue_weekly_stats_repository=self.mock_weekly_repo,
            linear_issues=self.mock_linear,
            # The window then starts on Monday 2022-11-14, so January 2023
            # is counted to the day.
            today=lambda: date(2023, 2, 1),
        )

        # Common mock data for date/time
        self.start_dt = datetime(2023, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.end_dt = datetime(2023, 1, 31, 23, 59, 59, tzinfo=timezone.utc)
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            self.start_dt,
            self.end_dt,
        )
        self.mock_date_time_util.format_datetime_to_int.side_effect = [
            1672531200,
            1675209599,
        ]

    def test_get_all_jira_projects_success(self):
        mock_project_data = {"10503": "Intern Practice", "24998": "Purrf"}
        self.mock_redis.hgetall.return_value = mock_project_data

        result = self.jira_service.get_all_jira_projects()

        self.assertEqual(result, mock_project_data)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hgetall, JIRA_PROJECTS_KEY
        )

    def test_get_all_jira_projects_empty(self):
        mock_project_data = {}
        self.mock_redis.hgetall.return_value = mock_project_data

        result = self.jira_service.get_all_jira_projects()

        self.assertEqual(result, mock_project_data)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hgetall, JIRA_PROJECTS_KEY
        )

    def test_get_all_jira_projects_connection_error(self):
        self.mock_retry_utils.get_retry_on_transient.side_effect = ConnectionError(
            "Redis unavailable"
        )

        with self.assertRaises(ConnectionError):
            self.jira_service.get_all_jira_projects()

        self.assertEqual(self.mock_retry_utils.get_retry_on_transient.call_count, 1)

    async def test_get_issues_summary_without_done_status(self):
        """Test summary generation for statuses other than DONE."""
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [
            {"issue-101", "issue-102"},  # user1, in_progress, proj1
            {"issue-103"},  # user1, todo, proj1
        ]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS, TaskStatus.TODO],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(mock_pipeline.smembers.call_count, 2)
        mock_pipeline.zrange.assert_not_called()
        self.mock_retry_utils.execute_pipeline.assert_called_once_with(mock_pipeline)

        self.assertIn("user1", result)
        self.assertIn("in_progress", result["user1"])
        self.assertIn("todo", result["user1"])
        self.assertCountEqual(
            result["user1"]["in_progress"], ["issue-101", "issue-102"]
        )
        self.assertCountEqual(result["user1"]["todo"], ["issue-103"])
        self.assertEqual(result["user1"]["done_story_points_total"], 0.0)

    async def test_get_issues_summary_with_done_status_and_story_points(self):
        """Test summary generation including DONE status and story point calculation."""
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]

        first_pipeline.execute.return_value = [
            ["done-issue-1", "done-issue-2"],  # user1, done, proj1
            {"inprogress-issue-1"},  # user1, in_progress, proj1
        ]
        story_point_pipeline.execute.return_value = [
            "5.0",  # story point for done-issue-1
            "3.0",  # story point for done-issue-2
        ]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE, TaskStatus.IN_PROGRESS],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(self.mock_redis.pipeline.call_count, 2)
        first_pipeline.zrange.assert_called_once()
        first_pipeline.smembers.assert_called_once()
        self.mock_retry_utils.execute_pipeline.assert_any_call(first_pipeline)

        self.assertEqual(story_point_pipeline.hget.call_count, 2)
        self.mock_retry_utils.execute_pipeline.assert_any_call(story_point_pipeline)

        self.assertIn("user1", result)
        self.assertCountEqual(result["user1"]["done"], ["done-issue-1", "done-issue-2"])
        self.assertCountEqual(result["user1"]["in_progress"], ["inprogress-issue-1"])
        self.assertEqual(result["user1"]["done_story_points_total"], 8.0)

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_get_issues_summary_with_defaults(self, mock_get_projects):
        """Test that the method correctly uses defaults for ldaps and project_ids."""
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "intern1",
            "employee1",
        ]
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline

        mock_pipeline.smembers.return_value = {"issue-1", "issue-2"}
        # 2 ldaps x 2 statuses x 1 project, then an empty story point pipeline.
        mock_pipeline.execute.side_effect = [[set(), [], set(), []], []]

        mock_get_projects.return_value = ["test_project-1"]

        await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS, TaskStatus.DONE],
            ldaps=None,
            project_ids=None,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()
        mock_get_projects.assert_called_once()

        expected_keys = [
            "jira:ldap:intern1:project:test_project-1:status:done",
            "jira:ldap:employee1:project:test_project-1:status:in_progress",
        ]

        for key in expected_keys:
            if "in_progress" in key:
                mock_pipeline.smembers.assert_any_call(key)
            else:
                mock_pipeline.zrange.assert_any_call(key, ANY, ANY, byscore=True)

    async def test_get_issues_summary_with_no_results(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [set(), set()]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS, TaskStatus.TODO],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["in_progress"], [])
        self.assertEqual(result["user1"]["todo"], [])
        self.assertEqual(result["user1"]["done_story_points_total"], 0.0)

    async def test_get_issues_summary_done_with_missing_story_points(self):
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]

        first_pipeline.execute.return_value = [
            ["done-1", "done-2"],  # both DONE
        ]
        story_point_pipeline.execute.return_value = [
            "4.0",  # valid
            None,  # missing
        ]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["done_story_points_total"], 4.0)
        self.assertCountEqual(result["user1"]["done"], ["done-1", "done-2"])

    def test_task_projects_add_linear_and_its_no_project(self):
        self.mock_redis.hgetall.return_value = {"10000": "Purrf"}
        self.mock_linear.project_names.return_value = {
            self.LINEAR_PROJECT: "Chat Service"
        }

        self.assertEqual(
            self.jira_service.get_task_projects(),
            {
                "10000": "Purrf",
                self.LINEAR_PROJECT: "Chat Service",
                NO_PROJECT: "No project (Linear)",
            },
        )

    def test_task_projects_before_linear_syncs_are_jira_alone(self):
        self.mock_redis.hgetall.return_value = {"10000": "Purrf"}
        self.mock_linear.project_names.return_value = {}

        self.assertEqual(self.jira_service.get_task_projects(), {"10000": "Purrf"})

    def test_process_get_issue_detail_batch_success(self):
        """Test fetching issue details in batch successfully."""
        issue_ids = ["issue-1", "issue-2"]
        pipeline_results = [
            {"summary": "First issue", "status": "Done"},
            {"summary": "Second issue", "status": "In Progress"},
        ]
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = pipeline_results

        result = self.jira_service.process_get_issue_detail_batch(issue_ids)

        self.assertEqual(len(result), 2)
        self.assertCountEqual(
            result,
            [
                {
                    "issue_id": "issue-1",
                    "summary": "First issue",
                    "status": "Done",
                    "url": None,
                },
                {
                    "issue_id": "issue-2",
                    "summary": "Second issue",
                    "status": "In Progress",
                    "url": None,
                },
            ],
        )
        self.assertEqual(mock_pipeline.hgetall.call_count, 2)
        mock_pipeline.hgetall.assert_any_call(
            JIRA_ISSUE_DETAILS_KEY.format(issue_id="issue-1")
        )
        mock_pipeline.hgetall.assert_any_call(
            JIRA_ISSUE_DETAILS_KEY.format(issue_id="issue-2")
        )

    def test_process_get_issue_detail_batch_serves_linear_issues_in_order(self):
        self.mock_linear.issue_details.return_value = (
            {
                "CIR-7": {
                    "title": "Linear done",
                    "url": "https://linear.example/CIR-7",
                    "project_id": "p1",
                    "completed_at": "2026-11-29T23:30:00-05:00",
                }
            },
            {
                "CIR-9": {
                    "title": "Linear open",
                    "url": "https://linear.example/CIR-9",
                    "project_id": "p1",
                    "assignee_email": "a@example.org",
                    "state_type": "started",
                }
            },
        )
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"issue_key": "PUR-1"}]

        result = self.jira_service.process_get_issue_detail_batch([
            "CIR-9",
            "10001",
            "CIR-7",
        ])

        self.assertEqual([r["issue_id"] for r in result], ["CIR-9", "10001", "CIR-7"])
        mock_pipeline.hgetall.assert_called_once_with(
            JIRA_ISSUE_DETAILS_KEY.format(issue_id="10001")
        )
        self.assertEqual(
            result[2],
            {
                "issue_id": "CIR-7",
                "issue_key": "CIR-7",
                "issue_title": "Linear done",
                "project_id": "p1",
                "story_point": None,
                "issue_status": "done",
                # 23:30 in New York is the next day in UTC.
                "finish_date": "20261130",
                "url": "https://linear.example/CIR-7",
                "source": "linear",
            },
        )
        self.assertEqual(result[0]["issue_status"], "in_progress")
        self.assertEqual(result[2]["issue_status"], "done")
        self.assertIsNone(result[0]["finish_date"])

    def test_linear_open_issues_map_their_state_type_to_a_task_status(self):
        self.mock_linear.issue_details.return_value = (
            {},
            {
                "CIR-1": {"state_type": "started"},
                "CIR-2": {"state_type": "unstarted"},
                "CIR-3": {"state_type": "backlog"},
            },
        )

        result = self.jira_service.process_get_issue_detail_batch([
            "CIR-1",
            "CIR-2",
            "CIR-3",
        ])

        self.assertEqual(
            [r["issue_status"] for r in result], ["in_progress", "todo", "todo"]
        )

    def test_a_finished_issue_from_an_older_sync_is_still_done(self):
        # Written before finished details carried completed_at.
        self.mock_linear.issue_details.return_value = (
            {"CIR-4": {"title": "Old", "url": "https://x", "project_id": "p"}},
            {},
        )

        [result] = self.jira_service.process_get_issue_detail_batch(["CIR-4"])

        self.assertEqual(result["issue_status"], "done")
        self.assertIsNone(result["finish_date"])

    def test_process_get_issue_detail_batch_of_linear_issues_alone_reads_no_jira(
        self,
    ):
        self.mock_linear.issue_details.return_value = ({"CIR-1": {"title": "t"}}, {})

        result = self.jira_service.process_get_issue_detail_batch(["CIR-1"])

        self.mock_redis.pipeline.assert_not_called()
        self.assertEqual(result[0]["issue_key"], "CIR-1")

    def test_process_get_issue_detail_batch_links_jira_issues_by_key(self):
        """A Jira issue links to its page on Jira by its key, not its numeric id."""
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [
            {"issue_key": "PUR-12", "issue_title": "Wire the sync"},
            {"issue_key": "OPS-345", "issue_title": "Rotate the keys"},
        ]

        result = self.jira_service.process_get_issue_detail_batch(["20012", "30345"])

        self.assertEqual(
            [r["url"] for r in result],
            [
                "https://jira.circlecat.org/browse/PUR-12",
                "https://jira.circlecat.org/browse/OPS-345",
            ],
        )

    def test_process_get_issue_detail_batch_with_missing_details(self):
        """Test batch fetch where some issue details are missing."""
        issue_ids = ["issue-1", "issue-2", "issue-3"]
        pipeline_results = [
            {"summary": "First issue", "story_point": "5"},
            None,
            {"summary": "Third issue", "status": "To Do"},
        ]
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = pipeline_results

        result = self.jira_service.process_get_issue_detail_batch(issue_ids)

        self.assertEqual(len(result), 3)
        self.assertCountEqual(
            result,
            [
                {
                    "issue_id": "issue-1",
                    "summary": "First issue",
                    "story_point": "5",
                    "status": None,
                    "url": None,
                },
                {
                    "issue_id": "issue-2",
                    "summary": None,
                    "story_point": None,
                    "status": None,
                    "url": None,
                },
                {
                    "issue_id": "issue-3",
                    "summary": "Third issue",
                    "story_point": None,
                    "status": "To Do",
                    "url": None,
                },
            ],
        )

    def test_process_get_issue_detail_batch_empty_input(self):
        """Test batch fetch with an empty list of issue IDs."""
        with self.assertRaises(ValueError):
            self.jira_service.process_get_issue_detail_batch([])

        self.mock_redis.pipeline.assert_not_called()
        self.mock_redis.pipeline.return_value.hgetall.assert_not_called()
        self.mock_redis.pipeline.return_value.execute.assert_not_called()

    async def test_get_issues_summary_repeated_query_reads_redis_once(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"issue-1"}, {"issue-2"}]

        first = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS],
            ldaps=["user1", "user2"],
            project_ids=["p1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )
        second = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS],
            ldaps=["user2", "user1"],
            project_ids=["p1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(first, second)
        self.assertEqual(second["user1"]["in_progress"], ["issue-1"])
        mock_pipeline.execute.assert_called_once()

    async def test_get_issues_summary_project_order_is_part_of_the_key(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.side_effect = [[{"a"}, {"b"}], [{"b"}, {"a"}]]
        self.mock_date_time_util.format_datetime_to_int.side_effect = None
        self.mock_date_time_util.format_datetime_to_int.return_value = 1

        first = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.TODO],
            ldaps=["user1"],
            project_ids=["p1", "p2"],
            start_date=None,
            end_date=None,
        )
        second = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.TODO],
            ldaps=["user1"],
            project_ids=["p2", "p1"],
            start_date=None,
            end_date=None,
        )

        self.assertEqual(first["user1"]["todo"], ["a", "b"])
        self.assertEqual(second["user1"]["todo"], ["b", "a"])

    async def test_get_issues_summary_short_first_pipeline_raises(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [set()]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.jira_service.get_issues_summary(
                self.mock_session,
                status_list=[TaskStatus.TODO],
                ldaps=["user1", "user2"],
                project_ids=["p1"],
                start_date=None,
                end_date=None,
            )

    async def test_get_issues_summary_short_story_point_pipeline_raises(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.side_effect = [[["done-1", "done-2"]], ["3"]]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.jira_service.get_issues_summary(
                self.mock_session,
                status_list=[TaskStatus.DONE],
                ldaps=["user1"],
                project_ids=["p1"],
                start_date=None,
                end_date=None,
            )

    async def test_get_issues_summary_error_in_pipeline_results_raises(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.side_effect = [
            [["done-1"]],
            [Exception("WRONGTYPE")],
        ]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.jira_service.get_issues_summary(
                self.mock_session,
                status_list=[TaskStatus.DONE],
                ldaps=["user1"],
                project_ids=["p1"],
                start_date=None,
                end_date=None,
            )

    def test_process_get_issue_detail_batch_repeated_query_reads_redis_once(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"title": "A"}, {"title": "B"}]

        first = self.jira_service.process_get_issue_detail_batch(["1", "2"])
        first[0]["title"] = "changed by caller"
        second = self.jira_service.process_get_issue_detail_batch(["1", "2"])

        self.assertEqual(
            second,
            [
                {"issue_id": "1", "title": "A", "url": None},
                {"issue_id": "2", "title": "B", "url": None},
            ],
        )
        mock_pipeline.execute.assert_called_once()

    def test_process_get_issue_detail_batch_order_is_part_of_the_key(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.side_effect = [
            [{"title": "A"}, {"title": "B"}],
            [{"title": "B"}, {"title": "A"}],
        ]

        self.jira_service.process_get_issue_detail_batch(["1", "2"])
        second = self.jira_service.process_get_issue_detail_batch(["2", "1"])

        self.assertEqual([row["issue_id"] for row in second], ["2", "1"])
        self.assertEqual(mock_pipeline.execute.call_count, 2)

    def test_process_get_issue_detail_batch_short_result_raises(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"title": "A"}]

        with self.assertRaises(ActivityDataUnavailableError):
            self.jira_service.process_get_issue_detail_batch(["1", "2"])

    def test_process_get_issue_detail_batch_error_in_results_raises(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"title": "A"}, Exception("OOM")]

        with self.assertRaises(ActivityDataUnavailableError):
            self.jira_service.process_get_issue_detail_batch(["1", "2"])

    async def test_range_inside_the_window_counts_the_listed_issues(self):
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]
        first_pipeline.execute.return_value = [["done-1", "done-2", "done-3"]]
        story_point_pipeline.execute.return_value = ["2", "3", "5"]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["done_count"], 3)
        self.assertEqual(result["user1"]["done_story_points_total"], 10.0)
        self.assertFalse(result["time_range"]["whole_weeks"])
        self.assertEqual(result["time_range"]["start_dt"], "2023-01-01T00:00:00+00:00")
        self.mock_weekly_repo.totals_by_ldap.assert_not_awaited()

    async def test_range_across_the_window_adds_the_totals_and_the_windows_days(
        self,
    ):
        # Wednesday 2022-10-05 is before the window (from Monday 2022-11-14);
        # Tuesday 2023-01-31 ends it.
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2023, 1, 31, 23, 59, 59, tzinfo=timezone.utc),
        )
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]
        # Redis lists the window's days; the totals the weeks before.
        first_pipeline.execute.return_value = [["done-1"], ["done-9"]]
        story_point_pipeline.execute.return_value = ["2", "8"]
        self.mock_weekly_repo.totals_by_ldap.return_value = {
            "user1": IssueTotals(done=7, done_points=13.5)
        }

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1", "user2"],
            project_ids=["proj1"],
            start_date="2022-10-05",
            end_date="2023-01-31",
        )

        self.mock_weekly_repo.totals_by_ldap.assert_awaited_once_with(
            self.mock_session,
            ["user1", "user2"],
            date(2022, 10, 3),
            date(2022, 11, 7),
            ["proj1"],
        )
        self.assertEqual(result["user1"]["done"], ["done-1"])
        self.assertEqual(result["user1"]["done_count"], 8)
        self.assertEqual(result["user1"]["done_story_points_total"], 15.5)
        self.assertEqual(result["user2"]["done"], ["done-9"])
        self.assertEqual(result["user2"]["done_count"], 1)
        self.assertEqual(result["user2"]["done_story_points_total"], 8.0)
        self.assertTrue(result["time_range"]["whole_weeks"])
        self.assertEqual(result["time_range"]["start_dt"], "2022-10-03T00:00:00+00:00")
        self.assertTrue(
            result["time_range"]["end_dt"].startswith("2023-01-31T23:59:59")
        )
        self.mock_date_time_util.format_datetime_to_int.assert_any_call(
            date(2022, 11, 14)
        )

    async def test_range_before_the_window_lists_no_finished_issues(self):
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2022, 10, 20, 23, 59, 59, tzinfo=timezone.utc),
        )
        first_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline]
        first_pipeline.execute.return_value = [["open-1"]]
        self.mock_weekly_repo.totals_by_ldap.return_value = {
            "user1": IssueTotals(done=4, done_points=3.0)
        }

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE, TaskStatus.IN_PROGRESS],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2022-10-05",
            end_date="2022-10-20",
        )

        self.mock_weekly_repo.totals_by_ldap.assert_awaited_once_with(
            self.mock_session,
            ["user1"],
            date(2022, 10, 3),
            date(2022, 10, 17),
            ["proj1"],
        )
        first_pipeline.zrange.assert_not_called()
        self.assertEqual(result["user1"]["done"], [])
        self.assertEqual(result["user1"]["in_progress"], ["open-1"])
        self.assertEqual(result["user1"]["done_count"], 4)
        self.assertEqual(result["user1"]["done_story_points_total"], 3.0)
        self.assertTrue(
            result["time_range"]["end_dt"].startswith("2022-10-23T23:59:59")
        )

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_range_before_the_window_with_no_projects_reads_every_project(
        self, _
    ):
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2023, 1, 31, 23, 59, 59, 999999, tzinfo=timezone.utc),
        )
        first_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, MagicMock()]
        first_pipeline.execute.return_value = [[]]

        await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=None,
            start_date="2022-10-05",
            end_date="2023-01-31",
        )

        self.mock_weekly_repo.totals_by_ldap.assert_awaited_once_with(
            self.mock_session, ["user1"], date(2022, 10, 3), date(2022, 11, 7), None
        )

    async def test_range_before_the_window_without_done_skips_the_totals(self):
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2023, 1, 31, 23, 59, 59, 999999, tzinfo=timezone.utc),
        )
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"issue-1"}]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.TODO],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2022-10-05",
            end_date="2023-01-31",
        )

        self.mock_weekly_repo.totals_by_ldap.assert_not_awaited()
        self.assertEqual(result["user1"]["todo"], ["issue-1"])

    # Linear. Each user's addresses differ, so a count read for the wrong
    # one shows up.
    LINEAR_PROJECT = "4f2c9a1e-7b3d-4c8e-9a21-5d6f0b8c3e17"
    LINEAR_ACCOUNTS = {
        "user1": {"user1@circlecat.org", "user1.home@example.com"},
        "user2": {"user2@circlecat.org"},
    }

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_linear_issues_finished_inside_the_window_are_listed_and_counted(
        self, _
    ):
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]
        first_pipeline.execute.return_value = [["done-1", "done-2"], []]
        story_point_pipeline.execute.return_value = ["3", "5"]
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = (
            self.LINEAR_ACCOUNTS
        )
        self.mock_linear.done_issues.return_value = {
            "user1@circlecat.org": ["CIR-1", "CIR-2", "CIR-3", "CIR-4"],
            "user1.home@example.com": ["CIR-5"],
            "user2@circlecat.org": [f"CIR-{n}" for n in range(10, 16)],
        }

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1", "user2"],
            project_ids=None,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.mock_weekly_repo.linear_accounts_by_ldap.assert_awaited_once_with(
            self.mock_session, ["user1", "user2"]
        )
        emails, start, end, projects = self.mock_linear.done_issues.call_args.args
        self.assertEqual(
            set(emails),
            {"user1@circlecat.org", "user1.home@example.com", "user2@circlecat.org"},
        )
        self.assertEqual(start, datetime(2023, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(end.isoformat().startswith("2023-01-31T23:59:59"))
        self.assertIsNone(projects)
        self.assertEqual(result["user1"]["done_count"], 7)
        self.assertEqual(result["user2"]["done_count"], 6)
        # Jira's first, then Linear's address by address in sorted order;
        # Linear adds no story points.
        self.assertEqual(
            result["user1"]["done"],
            ["done-1", "done-2", "CIR-5", "CIR-1", "CIR-2", "CIR-3", "CIR-4"],
        )
        self.assertEqual(result["user1"]["done_story_points_total"], 8.0)
        self.mock_linear.open_issues.assert_not_called()
        self.assertEqual(result["user1"]["in_progress_count"], 0)

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_linear_open_issues_are_listed_and_counted(self, _):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        # user1 in progress, user1 to do, user2 in progress, user2 to do.
        mock_pipeline.execute.return_value = [{"j-1"}, {"j-2", "j-3"}, set(), set()]
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = (
            self.LINEAR_ACCOUNTS
        )
        self.mock_linear.open_issues.return_value = (
            {
                "user1.home@example.com": ["CIR-1", "CIR-2"],
                "user2@circlecat.org": ["CIR-3"],
            },
            {"user1@circlecat.org": ["CIR-4", "CIR-5", "CIR-6", "CIR-7", "CIR-8"]},
        )

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS, TaskStatus.TODO],
            ldaps=["user1", "user2"],
            project_ids=None,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["in_progress_count"], 3)
        self.assertEqual(result["user1"]["todo_count"], 7)
        self.assertEqual(result["user2"]["in_progress_count"], 1)
        self.assertEqual(result["user2"]["todo_count"], 0)
        self.assertEqual(result["user1"]["in_progress"], ["j-1", "CIR-1", "CIR-2"])
        self.assertEqual(result["user2"]["in_progress"], ["CIR-3"])
        self.assertEqual(
            result["user1"]["todo"][-5:], ["CIR-4", "CIR-5", "CIR-6", "CIR-7", "CIR-8"]
        )
        self.mock_linear.done_issues.assert_not_called()

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_a_status_not_asked_for_lists_no_linear_issues(self, _):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"j-1"}]
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = {
            "user1": {"user1@circlecat.org"}
        }
        self.mock_linear.open_issues.return_value = (
            {"user1@circlecat.org": ["CIR-1", "CIR-2"]},
            {"user1@circlecat.org": ["CIR-3"]},
        )

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS],
            ldaps=["user1"],
            project_ids=None,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["in_progress_count"], 3)
        self.assertEqual(result["user1"]["todo_count"], 0)
        self.assertEqual(result["user1"]["todo"], [])

    async def test_asking_for_jira_projects_only_leaves_linear_out(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [{"j-1"}]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.mock_weekly_repo.linear_accounts_by_ldap.assert_not_awaited()
        self.mock_linear.open_issues.assert_not_called()
        self.mock_linear.done_issues.assert_not_called()
        self.assertEqual(result["user1"]["in_progress_count"], 1)

    async def test_asking_for_jira_projects_only_counts_no_finished_linear_issues(
        self,
    ):
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]
        first_pipeline.execute.return_value = [["done-1"]]
        story_point_pipeline.execute.return_value = ["3"]

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.mock_linear.done_issues.assert_not_called()
        self.assertEqual(result["user1"]["done_count"], 1)

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_whole_weeks_still_list_linear_open_issues(self, _):
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2023, 1, 31, 23, 59, 59, 999999, tzinfo=timezone.utc),
        )
        first_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, MagicMock()]
        first_pipeline.execute.return_value = [[], {"j-1"}]
        self.mock_weekly_repo.totals_by_ldap.return_value = {
            "user1": IssueTotals(done=9, done_points=2.0)
        }
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = {
            "user1": {"user1@circlecat.org"}
        }
        self.mock_linear.open_issues.return_value = (
            {"user1@circlecat.org": ["CIR-1", "CIR-2"]},
            {"user1@circlecat.org": ["CIR-3"]},
        )

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE, TaskStatus.IN_PROGRESS],
            ldaps=["user1"],
            project_ids=None,
            start_date="2022-10-05",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["done_count"], 9)
        self.assertEqual(result["user1"]["in_progress_count"], 3)
        self.assertEqual(result["user1"]["todo_count"], 0)

    async def test_linear_projects_asked_for_count_linear_issues_in_them(self):
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]
        first_pipeline.execute.return_value = [["done-1"]]
        story_point_pipeline.execute.return_value = ["3"]
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = {
            "user1": {"user1@circlecat.org"}
        }
        self.mock_linear.done_issues.return_value = {
            "user1@circlecat.org": ["CIR-1", "CIR-2", "CIR-3", "CIR-4"]
        }

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=["proj1", self.LINEAR_PROJECT, NO_PROJECT],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        # Jira's keys are read for its own project alone.
        [key_call] = first_pipeline.zrange.call_args_list
        self.assertIn("proj1", key_call.args[0])
        *_, projects = self.mock_linear.done_issues.call_args.args
        self.assertEqual(projects, [self.LINEAR_PROJECT, NO_PROJECT])
        self.assertEqual(result["user1"]["done_count"], 5)

    async def test_linear_projects_alone_read_no_jira_issues(self):
        mock_pipeline = MagicMock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = []
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = {
            "user1": {"user1@circlecat.org"}
        }
        self.mock_linear.open_issues.return_value = (
            {"user1@circlecat.org": ["CIR-1", "CIR-2"]},
            {},
        )

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.IN_PROGRESS],
            ldaps=["user1"],
            project_ids=[self.LINEAR_PROJECT],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        mock_pipeline.smembers.assert_not_called()
        self.mock_linear.open_issues.assert_called_once_with(
            {"user1@circlecat.org"}, [self.LINEAR_PROJECT]
        )
        self.assertEqual(result["user1"]["in_progress_count"], 2)

    async def test_whole_weeks_filter_the_totals_by_every_project_asked_for(self):
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2023, 1, 31, 23, 59, 59, 999999, tzinfo=timezone.utc),
        )
        first_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, MagicMock()]
        first_pipeline.execute.return_value = [[]]
        self.mock_weekly_repo.totals_by_ldap.return_value = {
            "user1": IssueTotals(done=9, done_points=2.0)
        }

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=["proj1", self.LINEAR_PROJECT],
            start_date="2022-10-05",
            end_date="2023-01-31",
        )

        *_, projects = self.mock_weekly_repo.totals_by_ldap.await_args.args
        self.assertEqual(projects, ["proj1", self.LINEAR_PROJECT])
        self.assertEqual(result["user1"]["done_count"], 9)

    @patch(
        "backend.internal_activity_service.task_analytics_service.TaskAnalyticsService.get_all_jira_projects",
        return_value={"proj1": "Project 1"},
    )
    async def test_linear_issues_are_listed_for_the_windows_days(self, _):
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2022, 10, 5, tzinfo=timezone.utc),
            datetime(2023, 1, 31, 23, 59, 59, 999999, tzinfo=timezone.utc),
        )
        first_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, MagicMock()]
        first_pipeline.execute.return_value = [[]]
        # The totals add up Jira and Linear rows together.
        self.mock_weekly_repo.totals_by_ldap.return_value = {
            "user1": IssueTotals(done=9, done_points=2.0)
        }
        self.mock_weekly_repo.linear_accounts_by_ldap.return_value = {
            "user1": {"user1@circlecat.org"}
        }
        self.mock_linear.done_issues.return_value = {"user1@circlecat.org": ["CIR-1"]}

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=None,
            start_date="2022-10-05",
            end_date="2023-01-31",
        )

        self.assertEqual(result["user1"]["done_count"], 10)
        self.assertEqual(result["user1"]["done"], ["CIR-1"])
        _, start, end, _ = self.mock_linear.done_issues.call_args.args
        self.assertEqual(start, datetime(2022, 11, 14, tzinfo=timezone.utc))
        self.assertTrue(end.isoformat().startswith("2023-01-31T23:59:59"))

    async def test_finished_issues_in_a_zone_are_read_for_their_utc_days(self):
        beijing = timezone(timedelta(hours=8))
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            datetime(2023, 1, 10, tzinfo=beijing),
            datetime(2023, 1, 20, 23, 59, 59, 999999, tzinfo=beijing),
        )
        first_pipeline = MagicMock()
        story_point_pipeline = MagicMock()
        self.mock_redis.pipeline.side_effect = [first_pipeline, story_point_pipeline]
        first_pipeline.execute.return_value = [[]]
        story_point_pipeline.execute.return_value = []

        result = await self.jira_service.get_issues_summary(
            self.mock_session,
            status_list=[TaskStatus.DONE],
            ldaps=["user1"],
            project_ids=["proj1"],
            start_date="2023-01-10",
            end_date="2023-01-20",
            zone="Asia/Shanghai",
        )

        self.mock_date_time_util.get_start_end_timestamps.assert_called_once_with(
            "2023-01-10", "2023-01-20", "Asia/Shanghai"
        )
        # An issue finished on Jan 10 UTC counts from 08:00 that day in
        # Beijing, inside the range; one finished on Jan 9 does not.
        self.assertEqual(
            self.mock_date_time_util.format_datetime_to_int.call_args_list,
            [call(date(2023, 1, 10)), call(date(2023, 1, 20))],
        )
        self.assertEqual(result["time_range"]["start_dt"], "2023-01-10T00:00:00+08:00")


if __name__ == "__main__":
    main()
