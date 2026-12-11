from unittest import IsolatedAsyncioTestCase, TestCase, main
from unittest.mock import AsyncMock, Mock, patch
import json
from datetime import date, datetime, timezone
from backend.common.exceptions import ActivityDataUnavailableError
from backend.internal_activity_service.activity_query_cache import (
    ActivityQueryCache,
)
from backend.internal_activity_service.google_calendar_analytics_service import (
    GoogleCalendarAnalyticsService,
    round_to_total,
)
from backend.repository.meeting_weekly_stats_repository import MeetingTotals


class TestGoogleCalendarAnalyticsService(TestCase):
    def setUp(self):
        self.mock_logger = Mock()
        self.mock_redis = Mock()
        self.mock_retry_utils = Mock()
        self.mock_ldap_service = Mock()
        self.service = GoogleCalendarAnalyticsService(
            logger=self.mock_logger,
            redis_client=self.mock_redis,
            retry_utils=self.mock_retry_utils,
            ldap_service=self.mock_ldap_service,
            activity_query_cache=ActivityQueryCache(logger=Mock()),
            meeting_weekly_stats_repository=Mock(),
        )

    def test_get_calendar_name_success(self):
        calendar_id = "personal"
        expected_name = "Personal Calendar"
        self.mock_retry_utils.get_retry_on_transient.return_value = expected_name

        name = self.service._get_calendar_name(calendar_id)

        self.assertEqual(name, expected_name)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hget, "calendarlist", calendar_id
        )

    def test_get_all_calendars_success(self):
        self.mock_retry_utils.get_retry_on_transient.return_value = {
            "calendar_id_1": "Work",
            "calendar_id_2": "Personal",
        }

        expected_result = [
            {"id": "calendar_id_1", "name": "Work"},
            {"id": "calendar_id_2", "name": "Personal"},
        ]

        result = self.service.get_all_calendars()
        self.assertEqual(result, expected_result)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hgetall,
            "calendarlist",  # GOOGLE_CALENDAR_LIST_INDEX_KEY
        )

    def test_get_all_calendars_empty(self):
        self.mock_retry_utils.get_retry_on_transient.return_value = {}

        result = self.service.get_all_calendars()
        self.assertEqual(result, [])

    def test_get_all_events_success(self):
        calendar_id = "personal"
        ldaps = ["user1"]
        start_date = datetime.fromisoformat("2025-07-01")
        end_date = datetime.fromisoformat("2025-08-02")

        mock_pipeline = Mock()
        self.mock_redis.pipeline.return_value = mock_pipeline

        self.mock_retry_utils.execute_pipeline.side_effect = [
            [["event123"]],
            [
                [
                    json.dumps({
                        "join_time": "2025-08-01T10:00:00",
                        "leave_time": "2025-08-01T10:30:00",
                    }),
                    json.dumps({
                        "join_time": "2025-08-01T11:00:00",
                        "leave_time": "2025-08-01T11:45:00",
                    }),
                ]
            ],
            [
                json.dumps({
                    "summary": "Team Sync",
                    "calendar_id": "personal",
                    "is_recurring": True,
                })
            ],
        ]
        self.mock_retry_utils.get_retry_on_transient.return_value = "Personal Calendar"

        expected_result = {
            "user1": [
                {
                    "event_id": "event123",
                    "summary": "Team Sync",
                    "calendar_name": "Personal Calendar",
                    "is_recurring": True,
                    "attendance": [
                        {
                            "join_time": "2025-08-01T10:00:00",
                            "leave_time": "2025-08-01T10:30:00",
                        },
                        {
                            "join_time": "2025-08-01T11:00:00",
                            "leave_time": "2025-08-01T11:45:00",
                        },
                    ],
                }
            ]
        }

        result = self.service.get_all_events(calendar_id, ldaps, start_date, end_date)
        self.assertEqual(result, expected_result)

        self.assertTrue(self.mock_redis.pipeline.called)
        self.assertEqual(self.mock_retry_utils.execute_pipeline.call_count, 3)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hget, "calendarlist", calendar_id
        )

    def test_get_all_events_from_calendars_success(self):
        calendar_ids = ["cal1", "cal2"]
        ldaps = ["user1", "user2"]
        start_date = datetime.fromisoformat("2025-07-01")
        end_date = datetime.fromisoformat("2025-08-02")

        self.service.get_all_events = Mock(
            side_effect=[
                {"user1": [{"event_id": "e1"}], "user2": []},  # cal1
                {"user1": [], "user2": [{"event_id": "e2"}]},  # cal2
            ]
        )

        expected_result = {
            "user1": [{"event_id": "e1"}],
            "user2": [{"event_id": "e2"}],
        }

        result = self.service.get_all_events_from_calendars(
            calendar_ids, ldaps, start_date, end_date
        )
        self.assertEqual(result, expected_result)

        self.service.get_all_events.assert_any_call("cal1", ldaps, start_date, end_date)
        self.service.get_all_events.assert_any_call("cal2", ldaps, start_date, end_date)

    def test_get_meeting_hours_for_user(self):
        ldap_list = ["alice"]
        calendar_ids = ["cal1", "cal2"]
        start_date = datetime(2025, 9, 1)
        end_date = datetime(2025, 9, 30)

        self.service.get_all_events_from_calendars = Mock(
            return_value={
                "alice": [
                    {
                        "event_id": "event1",
                        "attendance": [
                            {
                                "join_time": "2025-09-01T10:00:00",
                                "leave_time": "2025-09-01T11:00:00",
                            },
                            {
                                "join_time": "2025-09-01T11:15:00",
                                "leave_time": "2025-09-01T12:00:00",
                            },
                        ],
                    },
                    {
                        "event_id": "event2",
                        "attendance": [
                            {
                                "join_time": "2025-09-02T14:00:00",
                                "leave_time": "2025-09-02T15:30:00",
                            }
                        ],
                    },
                ]
            }
        )

        meeting_hours = self.service.get_meeting_hours_for_user(
            calendar_ids=calendar_ids,
            ldap_list=ldap_list,
            start_date=start_date,
            end_date=end_date,
        )

        expected_hours = 1.75 + 1.5

        self.assertIn("alice", meeting_hours)
        self.assertAlmostEqual(meeting_hours["alice"], expected_hours, places=2)

        self.service.get_all_events_from_calendars.assert_called_once_with(
            calendar_ids=calendar_ids,
            ldaps=ldap_list,
            start_date=start_date,
            end_date=end_date,
        )

    def test_get_all_events_with_ldaps_none(self):
        """Test get_all_events when ldaps=None, use ldap_service to fill"""
        calendar_id = "personal"
        ldaps = None
        start_date = datetime.fromisoformat("2025-07-01")
        end_date = datetime.fromisoformat("2025-08-02")

        # Reuse the mock ldap_service from setUp
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "user1"
        ]

        mock_pipeline = Mock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        self.mock_retry_utils.execute_pipeline.side_effect = [
            [["event123"]],  # get event ids
            [
                [
                    json.dumps({
                        "join_time": "2025-08-01T10:00:00",
                        "leave_time": "2025-08-01T10:30:00",
                    }),
                    json.dumps({
                        "join_time": "2025-08-01T11:00:00",
                        "leave_time": "2025-08-01T11:45:00",
                    }),
                ]
            ],  # get attendance
            [
                json.dumps({
                    "summary": "Team Sync",
                    "calendar_id": "personal",
                    "is_recurring": True,
                })
            ],  # get event details
        ]
        self.mock_retry_utils.get_retry_on_transient.return_value = "Personal Calendar"

        expected_result = {
            "user1": [
                {
                    "event_id": "event123",
                    "summary": "Team Sync",
                    "calendar_name": "Personal Calendar",
                    "is_recurring": True,
                    "attendance": [
                        {
                            "join_time": "2025-08-01T10:00:00",
                            "leave_time": "2025-08-01T10:30:00",
                        },
                        {
                            "join_time": "2025-08-01T11:00:00",
                            "leave_time": "2025-08-01T11:45:00",
                        },
                    ],
                }
            ]
        }

        result = self.service.get_all_events(calendar_id, ldaps, start_date, end_date)
        self.assertEqual(result, expected_result)
        self.assertTrue(self.mock_redis.pipeline.called)
        self.assertEqual(self.mock_retry_utils.execute_pipeline.call_count, 3)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hget, "calendarlist", calendar_id
        )
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()

    def test_get_all_events_with_ldaps_empty(self):
        """Test get_all_events when ldaps=[], use ldap_service to fill"""
        calendar_id = "personal"
        ldaps = []
        start_date = datetime.fromisoformat("2025-07-01")
        end_date = datetime.fromisoformat("2025-08-02")

        # Reuse the mock ldap_service from setUp
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "user2"
        ]

        mock_pipeline = Mock()
        self.mock_redis.pipeline.return_value = mock_pipeline
        self.mock_retry_utils.execute_pipeline.side_effect = [
            [["event456"]],  # get event ids
            [
                [
                    json.dumps({
                        "join_time": "2025-08-02T09:00:00",
                        "leave_time": "2025-08-02T10:00:00",
                    }),
                ]
            ],  # get attendance
            [
                json.dumps({
                    "summary": "Project Meeting",
                    "calendar_id": "personal",
                    "is_recurring": False,
                })
            ],  # get event details
        ]
        self.mock_retry_utils.get_retry_on_transient.return_value = "Personal Calendar"

        expected_result = {
            "user2": [
                {
                    "event_id": "event456",
                    "summary": "Project Meeting",
                    "calendar_name": "Personal Calendar",
                    "is_recurring": False,
                    "attendance": [
                        {
                            "join_time": "2025-08-02T09:00:00",
                            "leave_time": "2025-08-02T10:00:00",
                        },
                    ],
                }
            ]
        }

        result = self.service.get_all_events(calendar_id, ldaps, start_date, end_date)
        self.assertEqual(result, expected_result)
        self.assertTrue(self.mock_redis.pipeline.called)
        self.assertEqual(self.mock_retry_utils.execute_pipeline.call_count, 3)
        self.mock_retry_utils.get_retry_on_transient.assert_called_once_with(
            self.mock_redis.hget, "calendarlist", calendar_id
        )
        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()

    def test_get_all_events_from_calendars_with_ldaps_none(self):
        """Test get_all_events_from_calendars when ldaps=None"""
        calendar_ids = ["cal1"]
        ldaps = None
        start_date = datetime.fromisoformat("2025-07-01")
        end_date = datetime.fromisoformat("2025-08-02")

        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "user1",
            "user2",
        ]

        self.service.get_all_events = Mock(
            return_value={
                "user1": [{"event_id": "e1"}],
                "user2": [{"event_id": "e2"}],
            }
        )

        result = self.service.get_all_events_from_calendars(
            calendar_ids=calendar_ids,
            ldaps=ldaps,
            start_date=start_date,
            end_date=end_date,
        )

        self.assertEqual(
            result,
            {
                "user1": [{"event_id": "e1"}],
                "user2": [{"event_id": "e2"}],
            },
        )

        self.mock_ldap_service.get_all_active_interns_and_employees_ldaps.assert_called_once()

    def _event_detail(self):
        return json.dumps({"summary": "Sync", "is_recurring": False})

    def _attendance(self):
        return [
            json.dumps({
                "join_time": "2025-08-01T10:00:00",
                "leave_time": "2025-08-01T10:30:00",
            })
        ]

    def test_get_all_events_from_calendars_repeated_query_reads_redis_once(self):
        start_date = datetime.fromisoformat("2025-07-01T00:00:00+00:00")
        end_date = datetime.fromisoformat("2025-08-02T23:59:59+00:00")
        self.service.get_all_events = Mock(
            return_value={"user1": [{"event_id": "e1"}], "user2": []}
        )

        first = self.service.get_all_events_from_calendars(
            ["cal1"], ["user1", "user2"], start_date, end_date
        )
        second = self.service.get_all_events_from_calendars(
            ["cal1"], ["user2", "user1"], start_date, end_date
        )

        self.assertEqual(first, second)
        self.service.get_all_events.assert_called_once()

    def test_get_all_events_from_calendars_calendar_order_is_part_of_the_key(self):
        start_date = datetime.fromisoformat("2025-07-01T00:00:00+00:00")
        end_date = datetime.fromisoformat("2025-08-02T23:59:59+00:00")
        self.service.get_all_events = Mock(
            side_effect=lambda cal_id, *_: {"user1": [{"event_id": cal_id}]}
        )

        self.service.get_all_events_from_calendars(
            ["cal1", "cal2"], ["user1"], start_date, end_date
        )
        second = self.service.get_all_events_from_calendars(
            ["cal2", "cal1"], ["user1"], start_date, end_date
        )

        self.assertEqual(
            [event["event_id"] for event in second["user1"]], ["cal2", "cal1"]
        )
        self.assertEqual(self.service.get_all_events.call_count, 4)

    def test_get_all_events_reads_each_ldap_once_when_ldaps_repeat(self):
        start_date = datetime.fromisoformat("2025-07-01")
        end_date = datetime.fromisoformat("2025-08-02")
        self.mock_redis.pipeline.return_value = Mock()
        self.mock_retry_utils.execute_pipeline.side_effect = [
            [[], ["event2"]],
            [self._attendance()],
            [self._event_detail()],
        ]
        self.mock_retry_utils.get_retry_on_transient.return_value = "Personal"

        result = self.service.get_all_events(
            "personal", ["user1", "user1", "user2"], start_date, end_date
        )

        self.assertEqual(result["user1"], [])
        self.assertEqual([e["event_id"] for e in result["user2"]], ["event2"])

    def test_get_all_events_short_event_id_result_raises(self):
        self.mock_redis.pipeline.return_value = Mock()
        self.mock_retry_utils.execute_pipeline.side_effect = [[["event1"]]]

        with self.assertRaises(ActivityDataUnavailableError):
            self.service.get_all_events(
                "personal",
                ["user1", "user2"],
                datetime.fromisoformat("2025-07-01"),
                datetime.fromisoformat("2025-08-02"),
            )

    def test_get_all_events_short_attendance_result_raises(self):
        self.mock_redis.pipeline.return_value = Mock()
        self.mock_retry_utils.execute_pipeline.side_effect = [
            [["event1", "event2"]],
            [self._attendance()],
        ]

        with self.assertRaises(ActivityDataUnavailableError):
            self.service.get_all_events(
                "personal",
                ["user1"],
                datetime.fromisoformat("2025-07-01"),
                datetime.fromisoformat("2025-08-02"),
            )

    def test_get_all_events_error_in_event_detail_results_raises(self):
        self.mock_redis.pipeline.return_value = Mock()
        self.mock_retry_utils.execute_pipeline.side_effect = [
            [["event1"]],
            [self._attendance()],
            [Exception("WRONGTYPE")],
        ]

        with self.assertRaises(ActivityDataUnavailableError):
            self.service.get_all_events(
                "personal",
                ["user1"],
                datetime.fromisoformat("2025-07-01"),
                datetime.fromisoformat("2025-08-02"),
            )


# A Friday; the window then starts on Monday 2026-09-14.
TODAY = date(2026, 12, 4)


class TestMeetingHoursByLdap(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Mock()
        self.repo = Mock()
        self.repo.has_rows = AsyncMock(return_value=True)
        self.repo.totals_by_ldap = AsyncMock(return_value={})
        self.service = GoogleCalendarAnalyticsService(
            logger=Mock(),
            redis_client=Mock(),
            retry_utils=Mock(),
            ldap_service=Mock(),
            activity_query_cache=ActivityQueryCache(logger=Mock()),
            meeting_weekly_stats_repository=self.repo,
            today=lambda: TODAY,
        )
        self.calendars = patch.object(
            self.service,
            "get_all_calendars",
            return_value=[
                {"id": "personal", "name": "Personal Calendars"},
                {"id": "c_volunteer@group.calendar.google.com", "name": "Volunteer"},
            ],
        )
        self.calendars.start()
        self.addCleanup(self.calendars.stop)

    async def test_a_range_inside_the_window_is_counted_from_redis(self):
        start = datetime(2026, 9, 14, tzinfo=timezone.utc)
        end = datetime(2026, 10, 2, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(
            self.service,
            "_attended_hours",
            return_value={"alice": 3.25, "bob": 0.0},
        ) as from_redis:
            hours = await self.service.meeting_hours_by_ldap(
                self.session, ["alice", "bob"], start, end
            )

        self.assertEqual(hours, {"alice": 3.25, "bob": 0.0})
        from_redis.assert_called_once_with(
            calendar_ids=["personal", "c_volunteer@group.calendar.google.com"],
            ldap_list=["alice", "bob"],
            start_date=start,
            end_date=end,
        )
        self.repo.totals_by_ldap.assert_not_awaited()

    async def test_a_range_across_the_window_adds_weeks_and_days(self):
        """Starts the Sunday before the window: that week whole from Postgres,
        the window's days from Redis."""
        self.repo.totals_by_ldap.return_value = {
            "alice": MeetingTotals(seconds=11700, meetings=7),
            "carol": MeetingTotals(seconds=100, meetings=1),
        }
        start = datetime(2026, 9, 13, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(
            self.service, "_attended_hours", return_value={"alice": 1.0}
        ) as from_redis:
            hours = await self.service.meeting_hours_by_ldap(
                self.session, ["alice", "bob", "carol"], start, end
            )

        # 11700 s = 3.25 h, plus 1 h from Redis; 100 s rounds to 0.03 h.
        self.assertEqual(hours, {"alice": 4.25, "bob": 0.0, "carol": 0.03})
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session,
            ["alice", "bob", "carol"],
            date(2026, 9, 7),
            date(2026, 9, 7),
            ["personal", "c_volunteer@group.calendar.google.com"],
        )
        kwargs = from_redis.call_args.kwargs
        self.assertEqual(
            kwargs["start_date"], datetime(2026, 9, 14, tzinfo=timezone.utc)
        )
        self.assertEqual(kwargs["end_date"].date(), date(2026, 10, 1))
        self.repo.has_rows.assert_awaited_once_with(self.session)

    async def test_a_range_before_the_window_reads_only_whole_weeks(self):
        self.repo.totals_by_ldap.return_value = {
            "alice": MeetingTotals(seconds=3600, meetings=2)
        }
        start = datetime(2026, 8, 5, tzinfo=timezone.utc)
        end = datetime(2026, 8, 20, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(self.service, "_attended_hours") as from_redis:
            hours = await self.service.meeting_hours_by_ldap(
                self.session, ["alice"], start, end
            )

        self.assertEqual(hours, {"alice": 1.0})
        self.repo.totals_by_ldap.assert_awaited_once_with(
            self.session,
            ["alice"],
            date(2026, 8, 3),
            date(2026, 8, 17),
            ["personal", "c_volunteer@group.calendar.google.com"],
        )
        from_redis.assert_not_called()

    async def test_weeks_before_the_window_come_from_redis_until_first_counted(self):
        """Between deploy and the first recount the table is empty; Redis
        still holds those weeks, so they are counted there, still whole."""
        self.repo.has_rows.return_value = False
        start = datetime(2026, 9, 13, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(
            self.service,
            "_attended_hours",
            side_effect=[{"alice": 1.5}, {"alice": 0.5}],
        ) as from_redis:
            hours = await self.service.meeting_hours_by_ldap(
                self.session, ["alice"], start, end
            )

        self.assertEqual(hours, {"alice": 2.0})
        self.repo.has_rows.assert_awaited_once_with(self.session)
        older, recent = (c.kwargs for c in from_redis.call_args_list)
        self.assertEqual(older["start_date"], datetime(2026, 9, 7, tzinfo=timezone.utc))
        self.assertEqual(older["end_date"].date(), date(2026, 9, 13))
        self.assertEqual(
            recent["start_date"], datetime(2026, 9, 14, tzinfo=timezone.utc)
        )
        self.assertEqual(recent["end_date"].date(), date(2026, 10, 1))
        self.assertEqual(
            older["calendar_ids"],
            ["personal", "c_volunteer@group.calendar.google.com"],
        )
        self.repo.totals_by_ldap.assert_not_awaited()

    def test_a_listed_range_starting_before_the_window_starts_at_it(self):
        # The window then starts on Monday 14 Sep.
        self.service.get_all_events_from_calendars = Mock(return_value={"a": []})
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)

        result = self.service.list_window_events(
            ["personal"], ["a"], datetime(2026, 8, 3, tzinfo=timezone.utc), end
        )

        self.assertEqual(result, {"a": []})
        self.service.get_all_events_from_calendars.assert_called_once_with(
            ["personal"], ["a"], datetime(2026, 9, 14, tzinfo=timezone.utc), end
        )

    def test_a_listed_range_inside_the_window_is_left_as_asked(self):
        self.service.get_all_events_from_calendars = Mock(return_value={})
        start = datetime(2026, 9, 14, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, tzinfo=timezone.utc)

        self.service.list_window_events(["personal"], None, start, end)

        self.service.get_all_events_from_calendars.assert_called_once_with(
            ["personal"], None, start, end
        )

    async def test_only_the_calendars_asked_for_are_counted(self):
        self.repo.totals_by_ldap.return_value = {
            "alice": MeetingTotals(seconds=3600, meetings=2)
        }
        start = datetime(2026, 9, 13, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(
            self.service, "_attended_hours", return_value={"alice": 0.5}
        ) as from_redis:
            hours = await self.service.meeting_hours_by_ldap(
                self.session, ["alice"], start, end, calendar_ids=["personal"]
            )

        self.assertEqual(hours, {"alice": 1.5})
        self.assertEqual(self.repo.totals_by_ldap.call_args.args[-1], ["personal"])
        self.assertEqual(from_redis.call_args.kwargs["calendar_ids"], ["personal"])

    async def test_hours_by_calendar_count_each_calendar_and_name_the_days(self):
        start = datetime(2026, 9, 13, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        by_calendar = {
            "personal": {"alice": 2.0, "bob": 0.0},
            "shared": {"alice": 1.25},
        }

        async def hours(session, ldaps, start_dt, end_dt, calendar_ids):
            (calendar_id,) = calendar_ids
            return by_calendar[calendar_id]

        with patch.object(self.service, "_hours_by_ldap", side_effect=hours):
            result = await self.service.meeting_hours_by_calendar(
                self.session, ["personal", "shared"], ["alice", "bob"], start, end
            )

        self.assertEqual(
            result["result"],
            {
                "alice": {"personal": 2.0, "shared": 1.25},
                "bob": {"personal": 0.0, "shared": 0.0},
            },
        )
        # Starts the Sunday before the window, so the counts start that Monday.
        self.assertEqual(result["start_date"], "2026-09-07T00:00:00+00:00")
        self.assertTrue(result["end_date"].startswith("2026-10-01T23:59:59"))

    async def test_hours_by_calendar_inside_the_window_cover_the_range_asked(self):
        start = datetime(2026, 9, 16, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(self.service, "_hours_by_ldap", AsyncMock(return_value={})):
            result = await self.service.meeting_hours_by_calendar(
                self.session, ["personal"], ["alice"], start, end
            )

        self.assertEqual(result["start_date"], start.isoformat())
        self.assertEqual(result["end_date"], end.isoformat())
        self.assertEqual(result["result"], {"alice": {"personal": 0.0}})

    async def test_hours_by_calendar_default_to_every_active_member(self):
        self.service.ldap_service.get_all_active_interns_and_employees_ldaps.return_value = [
            "alice"
        ]
        with patch.object(
            self.service,
            "_hours_by_ldap",
            AsyncMock(return_value={"alice": 1.0}),
        ) as counted:
            result = await self.service.meeting_hours_by_calendar(
                self.session,
                ["personal"],
                None,
                datetime(2026, 9, 16, tzinfo=timezone.utc),
                datetime(2026, 9, 20, tzinfo=timezone.utc),
            )

        self.assertEqual(result["result"], {"alice": {"personal": 1.0}})
        self.assertEqual(counted.call_args.args[1], ["alice"])

    async def test_hours_from_redis_and_weekly_totals_are_rounded_once(self):
        # 15 s each side is 0.0042 h, which alone would round to 0.
        self.repo.totals_by_ldap.return_value = {
            "alice": MeetingTotals(seconds=15, meetings=1)
        }
        start = datetime(2026, 9, 13, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(
            self.service, "_attended_hours", return_value={"alice": 15 / 3600}
        ):
            hours = await self.service.meeting_hours_by_ldap(
                self.session, ["alice"], start, end
            )

        self.assertEqual(hours, {"alice": 0.01})

    async def test_hours_by_calendar_add_up_to_the_hours_over_all_of_them(self):
        """Three calendars of 20 minutes each are an hour, not 0.99 h."""
        start = datetime(2026, 9, 16, tzinfo=timezone.utc)
        end = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)
        with patch.object(
            self.service, "_hours_by_ldap", AsyncMock(return_value={"alice": 1 / 3})
        ):
            result = await self.service.meeting_hours_by_calendar(
                self.session, ["a", "b", "c"], ["alice"], start, end
            )

        by_calendar = result["result"]["alice"]
        self.assertEqual(round(sum(by_calendar.values()), 2), 1.0)
        self.assertEqual(sorted(by_calendar.values()), [0.33, 0.33, 0.34])

    async def test_no_ldaps_reads_nothing(self):
        """An empty list must not turn into every active user on the way down."""
        with patch.object(self.service, "_attended_hours") as from_redis:
            hours = await self.service.meeting_hours_by_ldap(
                self.session,
                [],
                datetime(2026, 9, 14, tzinfo=timezone.utc),
                datetime(2026, 9, 20, tzinfo=timezone.utc),
            )

        self.assertEqual(hours, {})
        from_redis.assert_not_called()
        self.repo.totals_by_ldap.assert_not_awaited()


class TestRoundToTotal(TestCase):
    def test_the_hundredths_dropped_go_to_the_parts_that_lost_most(self):
        self.assertEqual(
            round_to_total({"a": 0.334, "b": 0.333, "c": 0.336}),
            {"a": 0.33, "b": 0.33, "c": 0.34},
        )

    def test_parts_already_adding_up_are_rounded_as_usual(self):
        self.assertEqual(
            round_to_total({"a": 2.0, "b": 1.254, "c": 0.0}),
            {"a": 2.0, "b": 1.25, "c": 0.0},
        )

    def test_no_parts(self):
        self.assertEqual(round_to_total({}), {})


if __name__ == "__main__":
    main()
