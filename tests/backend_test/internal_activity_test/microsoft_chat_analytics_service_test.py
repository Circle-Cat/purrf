from unittest import IsolatedAsyncioTestCase, main
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, Mock, call

from backend.common.exceptions import ActivityDataUnavailableError
from backend.common.constants import (
    MICROSOFT_CHAT_MESSAGES_INDEX_KEY,
    MicrosoftChatMessagesChangeType,
)
from backend.internal_activity_service.activity_query_cache import (
    ActivityQueryCache,
)
from backend.internal_activity_service.microsoft_chat_analytics_service import (
    MicrosoftChatAnalyticsService,
)


class TestMicrosoftChatAnalyticsService(IsolatedAsyncioTestCase):
    def setUp(self):
        self.mock_logger = Mock()
        self.mock_redis_client = Mock()
        self.mock_date_time_util = Mock()
        self.mock_ldap_service = Mock()
        self.mock_retry_utils = Mock()
        self.mock_chat_weekly_stats_repository = Mock()
        self.mock_chat_weekly_stats_repository.counts_by_ldap = AsyncMock(
            return_value={}
        )

        self.mock_retry_utils.execute_pipeline.side_effect = (
            lambda pipeline: pipeline.execute()
        )

        self.service = MicrosoftChatAnalyticsService(
            logger=self.mock_logger,
            redis_client=self.mock_redis_client,
            date_time_util=self.mock_date_time_util,
            ldap_service=self.mock_ldap_service,
            retry_utils=self.mock_retry_utils,
            activity_query_cache=ActivityQueryCache(logger=Mock()),
            chat_weekly_stats_repository=self.mock_chat_weekly_stats_repository,
            # The ranges below fall inside the window, so Redis counts them.
            today=lambda: date(2024, 2, 1),
        )
        self.session = Mock()

        self.start_date_str = "2024-01-01T00:00:00Z"
        self.end_date_str = "2024-01-31T23:59:59Z"
        self.start_dt_utc = datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.end_dt_utc = datetime(2024, 1, 31, 23, 59, 59, tzinfo=timezone.utc)
        self.start_timestamp = self.start_dt_utc.timestamp()
        self.end_timestamp = self.end_dt_utc.timestamp()

        self.mock_date_time_util.get_start_end_timestamps.return_value = (
            self.start_dt_utc,
            self.end_dt_utc,
        )

    async def test_count_messages_with_ldap_list_and_date_range(self):
        ldap_list = ["user1", "user2"]
        redis_counts = [10, 20]

        mock_pipeline = Mock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = redis_counts

        result = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session,
            ldap_list=ldap_list,
            start_date=self.start_date_str,
            end_date=self.end_date_str,
        )

        self.mock_date_time_util.get_start_end_timestamps.assert_called_once_with(
            self.start_date_str, self.end_date_str, None
        )
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_not_called()
        self.mock_redis_client.pipeline.assert_called_once()

        expected_zcount_calls = []
        for ldap in ldap_list:
            redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                message_status=MicrosoftChatMessagesChangeType.CREATED.value,
                sender_ldap=ldap,
            )
            expected_zcount_calls.append(
                call.zcount(redis_key, self.start_timestamp, self.end_timestamp)
            )
        mock_pipeline.zcount.assert_has_calls(expected_zcount_calls, any_order=False)
        self.assertEqual(mock_pipeline.zcount.call_count, len(ldap_list))
        self.mock_retry_utils.execute_pipeline.assert_called_once_with(mock_pipeline)
        mock_pipeline.execute.assert_called_once()

        expected_result = {
            "start_date": self.start_dt_utc.isoformat(),
            "end_date": self.end_dt_utc.isoformat(),
            "result": {"user1": 10, "user2": 20},
        }
        self.assertEqual(result, expected_result)

    async def test_count_messages_without_ldap_list_uses_interns_and_employees(self):
        intern_ldaps = ["intern1", "intern2"]
        employee_ldaps = ["employee1", "employee2"]
        redis_counts = [5, 15, 7, 27]

        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = (
            intern_ldaps + employee_ldaps
        )

        mock_pipeline = Mock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = redis_counts

        result = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session,
            start_date=self.start_date_str,
            end_date=self.end_date_str,
            ldap_list=None,
        )

        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()

        self.mock_redis_client.pipeline.assert_called_once()
        expected_zcount_calls = []
        for ldap in intern_ldaps + employee_ldaps:
            redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                message_status=MicrosoftChatMessagesChangeType.CREATED.value,
                sender_ldap=ldap,
            )
            expected_zcount_calls.append(
                call.zcount(redis_key, self.start_timestamp, self.end_timestamp)
            )
        mock_pipeline.zcount.assert_has_calls(expected_zcount_calls, any_order=False)
        mock_pipeline.execute.assert_called_once()

        expected_result = {
            "start_date": self.start_dt_utc.isoformat(),
            "end_date": self.end_dt_utc.isoformat(),
            "result": {
                "intern1": 5,
                "intern2": 15,
                "employee1": 7,
                "employee2": 27,
            },
        }
        self.assertEqual(result, expected_result)

    async def test_repeated_query_reads_redis_once(self):
        mock_pipeline = Mock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [10, 20]

        first = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session,
            ldap_list=["user1", "user2"],
            start_date=self.start_date_str,
            end_date=self.end_date_str,
        )
        second = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session,
            ldap_list=["user2", "user1"],
            start_date=self.start_date_str,
            end_date=self.end_date_str,
        )

        self.assertEqual(first, second)
        self.assertEqual(second["result"], {"user1": 10, "user2": 20})
        mock_pipeline.execute.assert_called_once()

    async def test_different_ldaps_do_not_share_a_result(self):
        mock_pipeline = Mock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.side_effect = [[10], [20]]

        first = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session, ldap_list=["user1"]
        )
        second = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session, ldap_list=["user2"]
        )

        self.assertEqual(first["result"], {"user1": 10})
        self.assertEqual(second["result"], {"user2": 20})

    async def test_short_pipeline_result_raises(self):
        mock_pipeline = Mock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [10]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.service.count_microsoft_chat_messages_in_date_range(
                self.session, ldap_list=["user1", "user2"]
            )

    async def test_error_in_pipeline_results_raises(self):
        mock_pipeline = Mock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline
        mock_pipeline.execute.return_value = [10, Exception("WRONGTYPE")]

        with self.assertRaises(ActivityDataUnavailableError):
            await self.service.count_microsoft_chat_messages_in_date_range(
                self.session, ldap_list=["user1", "user2"]
            )


class TestMicrosoftChatCountsBeforeTheWindow(IsolatedAsyncioTestCase):
    """Today is 2024-02-01, so the window starts on Monday 2023-11-13."""

    def setUp(self):
        self.redis = Mock()
        self.pipeline = Mock()
        self.redis.pipeline.return_value = self.pipeline
        self.retry_utils = Mock()
        self.retry_utils.execute_pipeline.side_effect = lambda p: p.execute()
        self.date_time_util = Mock()
        self.ldap_service = Mock()
        self.repo = Mock()
        self.repo.counts_by_ldap = AsyncMock(
            return_value={"user1": {"": 6}, "user2": {"": 1}}
        )
        self.session = Mock()
        self.service = MicrosoftChatAnalyticsService(
            logger=Mock(),
            redis_client=self.redis,
            date_time_util=self.date_time_util,
            ldap_service=self.ldap_service,
            retry_utils=self.retry_utils,
            activity_query_cache=ActivityQueryCache(logger=Mock()),
            chat_weekly_stats_repository=self.repo,
            today=lambda: date(2024, 2, 1),
        )

    def asked(self, first, last):
        self.date_time_util.get_start_end_timestamps.return_value = (
            datetime(*first, tzinfo=timezone.utc),
            datetime(*last, 23, 59, 59, 999999, tzinfo=timezone.utc),
        )

    async def test_range_across_the_window_adds_totals_and_redis(self):
        self.asked((2023, 10, 4), (2023, 11, 20))
        self.pipeline.execute.return_value = [2, 0, 5]

        result = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session, ldap_list=["user1", "user2", "user3"]
        )

        self.repo.counts_by_ldap.assert_awaited_once_with(
            self.session,
            "microsoft",
            ["user1", "user2", "user3"],
            date(2023, 10, 2),
            date(2023, 11, 6),
        )
        recent_start = datetime(2023, 11, 13, tzinfo=timezone.utc)
        recent_end = datetime(2023, 11, 20, 23, 59, 59, 999999, tzinfo=timezone.utc)
        self.pipeline.zcount.assert_any_call(
            MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                message_status=MicrosoftChatMessagesChangeType.CREATED.value,
                sender_ldap="user1",
            ),
            recent_start.timestamp(),
            recent_end.timestamp(),
        )
        self.assertEqual(result["result"], {"user1": 8, "user2": 1, "user3": 5})
        self.assertEqual(result["start_date"], "2023-10-02T00:00:00+00:00")
        self.assertEqual(result["end_date"], recent_end.isoformat())

    async def test_range_before_the_window_reads_only_totals(self):
        self.asked((2023, 10, 4), (2023, 10, 20))

        result = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session, ldap_list=["user1", "user3"]
        )

        self.pipeline.execute.assert_not_called()
        self.assertEqual(result["result"], {"user1": 6, "user3": 0})
        self.assertEqual(result["end_date"], "2023-10-22T23:59:59.999999+00:00")

    async def test_default_ldaps_are_looked_up_for_the_totals(self):
        self.asked((2023, 10, 4), (2023, 10, 20))
        self.ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "user2"
        ]

        result = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session
        )

        self.assertEqual(self.repo.counts_by_ldap.await_args.args[2], ["user2"])
        self.assertEqual(result["result"], {"user2": 1})

    async def test_range_inside_the_window_does_not_read_totals(self):
        self.asked((2023, 11, 14), (2023, 11, 20))
        self.pipeline.execute.return_value = [4]

        result = await self.service.count_microsoft_chat_messages_in_date_range(
            self.session, ldap_list=["user1"]
        )

        self.repo.counts_by_ldap.assert_not_awaited()
        self.assertEqual(result["result"], {"user1": 4})


if __name__ == "__main__":
    main()
