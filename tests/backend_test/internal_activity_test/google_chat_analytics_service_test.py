import unittest
from unittest.mock import AsyncMock, MagicMock, call
import datetime
from backend.common.exceptions import ActivityDataUnavailableError
from backend.common.constants import CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY
from backend.internal_activity_service.activity_query_cache import (
    ActivityQueryCache,
)
from backend.internal_activity_service.google_chat_analytics_service import (
    GoogleChatAnalyticsService,
)


class TestGoogleChatAnalyticsService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        """Set up mock objects for each test."""
        self.mock_logger = MagicMock()
        self.mock_redis_client = MagicMock()
        self.mock_retry_utils = MagicMock()
        self.mock_date_time_util = MagicMock()
        self.mock_google_service = MagicMock()
        self.mock_ldap_service = MagicMock()
        self.mock_chat_weekly_stats_repository = MagicMock()
        self.mock_chat_weekly_stats_repository.counts_by_ldap = AsyncMock(
            return_value={}
        )

        self.service = GoogleChatAnalyticsService(
            logger=self.mock_logger,
            redis_client=self.mock_redis_client,
            retry_utils=self.mock_retry_utils,
            date_time_util=self.mock_date_time_util,
            google_service=self.mock_google_service,
            ldap_service=self.mock_ldap_service,
            activity_query_cache=ActivityQueryCache(logger=MagicMock()),
            chat_weekly_stats_repository=self.mock_chat_weekly_stats_repository,
            # The ranges below fall inside the window, so Redis counts them.
            today=lambda: datetime.date(2023, 2, 1),
        )
        self.session = MagicMock()

        self.start_dt = datetime.datetime(2023, 1, 1, tzinfo=datetime.timezone.utc)
        self.end_dt = datetime.datetime(
            2023, 1, 31, 23, 59, 59, tzinfo=datetime.timezone.utc
        )
        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            self.start_dt,
            self.end_dt,
        )

        self.mock_pipeline = MagicMock()
        self.mock_redis_client.pipeline.return_value = self.mock_pipeline
        self.mock_pipeline.zcount.return_value = None

    async def test_count_messages_defaults_to_all_spaces_by_interns_and_employees(self):
        """Test with no space_ids or sender_ldaps provided."""
        mock_spaces = {"spaceA": "Space A Name", "spaceB": "Space B Name"}
        mock_intern_ldaps = ["intern1", "intern2"]
        mock_employee_ldaps = ["employee1", "employee2"]

        self.mock_google_service.get_chat_spaces.return_value = mock_spaces
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = (
            mock_intern_ldaps + mock_employee_ldaps
        )
        self.mock_retry_utils.execute_pipeline.return_value = [
            10,
            5,
            7,
            26,
            0,
            20,
            9,
            27,
        ]
        expected_result = {
            "start_date": self.start_dt.isoformat(),
            "end_date": self.end_dt.isoformat(),
            "result": {
                "intern1": {"spaceA": 10, "spaceB": 0},
                "intern2": {"spaceA": 5, "spaceB": 20},
                "employee1": {"spaceA": 7, "spaceB": 9},
                "employee2": {"spaceA": 26, "spaceB": 27},
            },
        }

        result = await self.service.count_messages(
            self.session, start_date="2023-01-01", end_date="2023-01-31"
        )

        self.mock_google_service.get_chat_spaces.assert_called_once_with(
            space_type="SPACE"
        )
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()
        self.assertEqual(result, expected_result)
        expected_zcount_calls = [
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceA", sender_ldap="intern1"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceA", sender_ldap="intern2"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceA", sender_ldap="employee1"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceA", sender_ldap="employee2"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceB", sender_ldap="intern1"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceB", sender_ldap="intern2"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceB", sender_ldap="employee1"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="spaceB", sender_ldap="employee2"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
        ]
        self.mock_pipeline.zcount.assert_has_calls(
            expected_zcount_calls, any_order=True
        )
        self.mock_retry_utils.execute_pipeline.assert_called_once_with(
            self.mock_pipeline
        )

    async def test_count_messages_with_specific_inputs(self):
        """Test with specific space_ids and sender_ldaps provided."""
        space_ids = ["space1", "space2"]
        sender_ldaps = ["userA", "userB"]
        self.mock_retry_utils.execute_pipeline.return_value = [5, 10, 15, 20]

        expected_result = {
            "start_date": self.start_dt.isoformat(),
            "end_date": self.end_dt.isoformat(),
            "result": {
                "userA": {"space1": 5, "space2": 15},
                "userB": {"space1": 10, "space2": 20},
            },
        }

        result = await self.service.count_messages(
            self.session,
            space_ids=space_ids,
            sender_ldaps=sender_ldaps,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result, expected_result)
        self.mock_google_service.get_chat_spaces.assert_not_called()
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_not_called()

        expected_zcount_calls = [
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space1", sender_ldap="userA"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space1", sender_ldap="userB"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space2", sender_ldap="userA"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space2", sender_ldap="userB"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
        ]
        self.mock_pipeline.zcount.assert_has_calls(
            expected_zcount_calls, any_order=True
        )
        self.mock_retry_utils.execute_pipeline.assert_called_once_with(
            self.mock_pipeline
        )

    async def test_count_messages_with_empty_and_whitespace_inputs(self):
        """Test that empty strings and strings with only whitespace are ignored."""
        space_ids_input = ["space1", " ", "space2", ""]
        sender_ldaps_input = ["userA", "", "  ", "userB"]

        space_ids_filtered = ["space1", "space2"]
        sender_ldaps_filtered = ["userA", "userB"]

        self.mock_retry_utils.execute_pipeline.return_value = [1, 2, 3, 4]

        expected_result = {
            "start_date": self.start_dt.isoformat(),
            "end_date": self.end_dt.isoformat(),
            "result": {
                "userA": {"space1": 1, "space2": 3},
                "userB": {"space1": 2, "space2": 4},
            },
        }

        result = await self.service.count_messages(
            self.session,
            space_ids=space_ids_input,
            sender_ldaps=sender_ldaps_input,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result, expected_result)
        self.mock_google_service.get_chat_spaces.assert_not_called()
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_not_called()

        expected_zcount_calls = [
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space1", sender_ldap="userA"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space1", sender_ldap="userB"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space2", sender_ldap="userA"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="space2", sender_ldap="userB"
                ),
                self.start_dt.timestamp(),
                self.end_dt.timestamp(),
            ),
        ]
        self.mock_pipeline.zcount.assert_has_calls(
            expected_zcount_calls, any_order=True
        )
        self.assertEqual(
            self.mock_pipeline.zcount.call_count,
            len(space_ids_filtered) * len(sender_ldaps_filtered),
        )

    async def test_count_messages_redis_returns_zero_counts(self):
        """Test when Redis pipeline returns zero for some or all counts."""
        space_ids = ["spaceX"]
        sender_ldaps = ["userC", "userD"]
        self.mock_retry_utils.execute_pipeline.return_value = [0, 5]

        expected_result = {
            "start_date": self.start_dt.isoformat(),
            "end_date": self.end_dt.isoformat(),
            "result": {
                "userC": {"spaceX": 0},
                "userD": {"spaceX": 5},
            },
        }

        result = await self.service.count_messages(
            self.session,
            space_ids=space_ids,
            sender_ldaps=sender_ldaps,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result, expected_result)

    async def test_count_messages_date_time_util_called_correctly(self):
        """Test that date_time_util is called with the correct arguments."""
        self.mock_retry_utils.execute_pipeline.return_value = [0]
        await self.service.count_messages(
            self.session,
            space_ids=["s1"],
            sender_ldaps=["u1"],
            start_date="2024-03-01",
            end_date="2024-03-05",
        )
        self.mock_date_time_util.get_start_end_timestamps.assert_called_once_with(
            "2024-03-01", "2024-03-05", None
        )

    async def test_count_messages_empty_input_lists_cause_defaults_to_be_fetched(self):
        """Test that empty list inputs for space_ids and sender_ldaps trigger default fetching."""
        self.mock_google_service.get_chat_spaces.return_value = {"s1": "S1"}
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "u1"
        ]
        self.mock_retry_utils.execute_pipeline.return_value = [10]

        expected_result = {
            "start_date": self.start_dt.isoformat(),
            "end_date": self.end_dt.isoformat(),
            "result": {"u1": {"s1": 10}},
        }

        result = await self.service.count_messages(
            self.session,
            space_ids=[],  # Empty list
            sender_ldaps=[],  # Empty list
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result, expected_result)
        self.mock_google_service.get_chat_spaces.assert_called_once()
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()

    async def test_count_messages_no_messages_found_for_any(self):
        """Test case where no messages are found for any sender/space pair."""
        space_ids = ["s1", "s2"]
        sender_ldaps = ["u1", "u2"]
        self.mock_retry_utils.execute_pipeline.return_value = [0, 0, 0, 0]

        expected_result = {
            "start_date": self.start_dt.isoformat(),
            "end_date": self.end_dt.isoformat(),
            "result": {
                "u1": {"s1": 0, "s2": 0},
                "u2": {"s1": 0, "s2": 0},
            },
        }

        result = await self.service.count_messages(
            self.session,
            space_ids=space_ids,
            sender_ldaps=sender_ldaps,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(result, expected_result)
        self.assertEqual(self.mock_pipeline.zcount.call_count, 4)

    async def test_count_messages_execute_pipeline_called(self):
        """Ensure execute_pipeline is used for pipeline execution."""
        space_ids = ["s1"]
        sender_ldaps = ["u1"]
        self.mock_retry_utils.execute_pipeline.return_value = [1]

        await self.service.count_messages(
            self.session,
            space_ids=space_ids,
            sender_ldaps=sender_ldaps,
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.mock_retry_utils.execute_pipeline.assert_called_once_with(
            self.mock_pipeline
        )

    async def test_count_messages_repeated_query_reads_redis_once(self):
        self.mock_retry_utils.execute_pipeline.return_value = [1, 2]

        first = await self.service.count_messages(
            self.session,
            space_ids=["s1"],
            sender_ldaps=["u1", "u2"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )
        # Same ldaps in another order: the counts are keyed by ldap.
        second = await self.service.count_messages(
            self.session,
            space_ids=["s1"],
            sender_ldaps=["u2", "u1"],
            start_date="2023-01-01",
            end_date="2023-01-31",
        )

        self.assertEqual(first, second)
        self.assertEqual(second["result"], {"u1": {"s1": 1}, "u2": {"s1": 2}})
        self.mock_redis_client.pipeline.assert_called_once()
        self.mock_retry_utils.execute_pipeline.assert_called_once()

    async def test_count_messages_different_range_reads_redis_again(self):
        self.mock_retry_utils.execute_pipeline.side_effect = [[1], [7]]
        self.mock_date_time_util.get_start_end_timestamps.side_effect = [
            (self.start_dt, self.end_dt),
            (self.start_dt, self.end_dt + datetime.timedelta(days=1)),
        ]

        first = await self.service.count_messages(
            self.session, space_ids=["s1"], sender_ldaps=["u1"]
        )
        second = await self.service.count_messages(
            self.session, space_ids=["s1"], sender_ldaps=["u1"]
        )

        self.assertEqual(first["result"], {"u1": {"s1": 1}})
        self.assertEqual(second["result"], {"u1": {"s1": 7}})

    async def test_count_messages_short_pipeline_result_raises(self):
        self.mock_retry_utils.execute_pipeline.return_value = [1]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.service.count_messages(
                self.session, space_ids=["s1"], sender_ldaps=["u1", "u2"]
            )

    async def test_count_messages_error_in_pipeline_results_raises(self):
        self.mock_retry_utils.execute_pipeline.return_value = [
            1,
            Exception("WRONGTYPE"),
        ]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.service.count_messages(
                self.session, space_ids=["s1"], sender_ldaps=["u1", "u2"]
            )

    async def test_count_messages_failed_query_is_not_cached(self):
        self.mock_retry_utils.execute_pipeline.side_effect = [[1], [3, 4]]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.service.count_messages(
                self.session, space_ids=["s1"], sender_ldaps=["u1", "u2"]
            )
        result = await self.service.count_messages(
            self.session, space_ids=["s1"], sender_ldaps=["u1", "u2"]
        )

        self.assertEqual(result["result"], {"u1": {"s1": 3}, "u2": {"s1": 4}})


class TestGoogleChatCountsBeforeTheWindow(unittest.IsolatedAsyncioTestCase):
    """Today is 2023-02-01, so the window starts on Monday 2022-11-14."""

    def setUp(self):
        self.redis = MagicMock()
        self.pipeline = MagicMock()
        self.redis.pipeline.return_value = self.pipeline
        self.retry_utils = MagicMock()
        self.date_time_util = MagicMock()
        self.ldap_service = MagicMock()
        self.repo = MagicMock()
        self.repo.counts_by_ldap = AsyncMock(
            return_value={"u1": {"s1": 4, "dm-space": 50}}
        )
        self.session = MagicMock()
        self.service = GoogleChatAnalyticsService(
            logger=MagicMock(),
            redis_client=self.redis,
            retry_utils=self.retry_utils,
            date_time_util=self.date_time_util,
            google_service=MagicMock(),
            ldap_service=self.ldap_service,
            activity_query_cache=ActivityQueryCache(logger=MagicMock()),
            chat_weekly_stats_repository=self.repo,
            today=lambda: datetime.date(2023, 2, 1),
        )

    def asked(self, first, last):
        utc = datetime.timezone.utc
        self.date_time_util.get_start_end_timestamps.return_value = (
            datetime.datetime(*first, tzinfo=utc),
            datetime.datetime(*last, 23, 59, 59, 999999, tzinfo=utc),
        )

    async def test_range_across_the_window_adds_totals_and_redis(self):
        self.asked((2022, 10, 5), (2022, 11, 20))
        self.retry_utils.execute_pipeline.return_value = [3, 1]

        result = await self.service.count_messages(
            self.session, space_ids=["s1", "s2"], sender_ldaps=["u1"]
        )

        self.repo.counts_by_ldap.assert_awaited_once_with(
            self.session,
            "google",
            ["u1"],
            datetime.date(2022, 10, 3),
            datetime.date(2022, 11, 7),
        )
        recent_start = datetime.datetime(2022, 11, 14, tzinfo=datetime.timezone.utc)
        recent_end = datetime.datetime(
            2022, 11, 20, 23, 59, 59, 999999, tzinfo=datetime.timezone.utc
        )
        self.pipeline.zcount.assert_has_calls([
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="s1", sender_ldap="u1"
                ),
                recent_start.timestamp(),
                recent_end.timestamp(),
            ),
            call(
                CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                    space_id="s2", sender_ldap="u1"
                ),
                recent_start.timestamp(),
                recent_end.timestamp(),
            ),
        ])
        # The totals' other spaces are left out.
        self.assertEqual(result["result"], {"u1": {"s1": 7, "s2": 1}})
        self.assertEqual(result["start_date"], "2022-10-03T00:00:00+00:00")
        self.assertEqual(result["end_date"], recent_end.isoformat())

    async def test_range_before_the_window_reads_only_totals(self):
        self.asked((2022, 10, 5), (2022, 10, 20))

        result = await self.service.count_messages(
            self.session, space_ids=["s1"], sender_ldaps=["u1"]
        )

        self.repo.counts_by_ldap.assert_awaited_once_with(
            self.session,
            "google",
            ["u1"],
            datetime.date(2022, 10, 3),
            datetime.date(2022, 10, 17),
        )
        self.retry_utils.execute_pipeline.assert_not_called()
        self.assertEqual(result["result"], {"u1": {"s1": 4}})
        self.assertEqual(result["start_date"], "2022-10-03T00:00:00+00:00")
        self.assertEqual(result["end_date"], "2022-10-23T23:59:59.999999+00:00")

    async def test_default_senders_are_looked_up_for_the_totals(self):
        self.asked((2022, 10, 5), (2022, 10, 20))
        self.ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "u1",
            "u2",
        ]

        result = await self.service.count_messages(self.session, space_ids=["s1"])

        self.assertEqual(self.repo.counts_by_ldap.await_args.args[2], ["u1", "u2"])
        self.assertEqual(result["result"], {"u1": {"s1": 4}, "u2": {"s1": 0}})

    async def test_repeated_senders_and_spaces_are_counted_once(self):
        self.asked((2022, 11, 15), (2022, 11, 20))
        self.retry_utils.execute_pipeline.return_value = [2]

        result = await self.service.count_messages(
            self.session, space_ids=["s1", "s1"], sender_ldaps=["u1", " u1 "]
        )

        self.assertEqual(self.pipeline.zcount.call_count, 1)
        self.assertEqual(result["result"], {"u1": {"s1": 2}})

    async def test_range_inside_the_window_does_not_read_totals(self):
        self.asked((2022, 11, 15), (2022, 11, 20))
        self.retry_utils.execute_pipeline.return_value = [2]

        result = await self.service.count_messages(
            self.session, space_ids=["s1"], sender_ldaps=["u1"]
        )

        self.repo.counts_by_ldap.assert_not_awaited()
        self.assertEqual(result["result"], {"u1": {"s1": 2}})

    async def test_days_in_a_zone_are_counted_between_their_moments(self):
        beijing = datetime.timezone(datetime.timedelta(hours=8))
        start = datetime.datetime(2023, 1, 10, tzinfo=beijing)
        end = datetime.datetime(2023, 1, 20, 23, 59, 59, 999999, tzinfo=beijing)
        self.date_time_util.get_start_end_timestamps.return_value = (start, end)
        self.retry_utils.execute_pipeline.return_value = [4]

        result = await self.service.count_messages(
            self.session,
            space_ids=["s1"],
            sender_ldaps=["u1"],
            start_date="2023-01-10",
            end_date="2023-01-20",
            zone="Asia/Shanghai",
        )

        self.date_time_util.get_start_end_timestamps.assert_called_once_with(
            "2023-01-10", "2023-01-20", "Asia/Shanghai"
        )
        self.pipeline.zcount.assert_called_once_with(
            CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                space_id="s1", sender_ldap="u1"
            ),
            start.timestamp(),
            end.timestamp(),
        )
        self.assertEqual(result["start_date"], "2023-01-10T00:00:00+08:00")
        self.assertEqual(result["end_date"], end.isoformat())


if __name__ == "__main__":
    unittest.main()
