import json
from unittest import TestCase, main
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from backend.historical_data.google_calendar_sync_service import (
    GoogleCalendarSyncService,
)
from backend.dto.calendar_dto import CalendarDTO, AttendanceDTO, CalendarEventDTO


class TestGoogleCalendarSyncService(TestCase):
    def setUp(self):
        self.mock_logger = MagicMock()
        self.mock_redis_client = MagicMock()
        self.mock_google_calendar_client = MagicMock()
        self.mock_google_reports_client = MagicMock()
        self.mock_retry_utils = MagicMock()

        # Mock retry utility so it executes the given function directly
        self.mock_retry_utils.get_retry_on_transient.side_effect = (
            lambda func, *args, **kwargs: func()
        )
        self.mock_retry_utils.execute_pipeline.side_effect = (
            lambda pipeline: pipeline.execute()
        )

        self.mock_google_service = MagicMock()

        self.service = GoogleCalendarSyncService(
            logger=self.mock_logger,
            redis_client=self.mock_redis_client,
            google_calendar_client=self.mock_google_calendar_client,
            google_reports_client=self.mock_google_reports_client,
            retry_utils=self.mock_retry_utils,
            google_service=self.mock_google_service,
            bot_account_email="purrf@circlecat.org",
        )

        # Predefined test time range strings
        self.time_max_str = "2025-11-30T23:59:59Z"
        self.time_min_str = "2025-11-01T00:00:00Z"

    # Helper Methods
    def test_is_circlecat_email(self):
        self.assertTrue(self.service._is_circlecat_email("test@circlecat.org"))
        self.assertFalse(self.service._is_circlecat_email("test@gmail.com"))

    # Meeting code & conference detection
    def test_get_meeting_code_from_event_removes_hyphens(self):
        """Verify that the meeting code is extracted and hyphens are removed."""
        event = {
            "conferenceData": {
                "entryPoints": [
                    {
                        "entryPointType": "video",
                        "uri": "https://meet.google.com/abc-defg-hij",
                    }
                ]
            }
        }
        code = self.service._get_meeting_code_from_event(event)
        self.assertEqual(code, "abcdefghij")

    def test_detect_third_party_conference_teams(self):
        """Verify that Microsoft Teams meetings can be detected from the location or description."""
        event_with_teams_loc = {
            "location": "Microsoft Teams Meeting",
            "description": "Some notes",
        }
        event_with_teams_desc = {
            "location": "Room 101",
            "description": "Join via Microsoft Teams",
        }
        event_no_teams = {
            "location": "Room 101",
            "description": "Regular meeting",
        }

        self.assertEqual(
            self.service._detect_third_party_conference(event_with_teams_loc),
            "microsoft_teams",
        )
        self.assertEqual(
            self.service._detect_third_party_conference(event_with_teams_desc),
            "microsoft_teams",
        )
        self.assertIsNone(self.service._detect_third_party_conference(event_no_teams))

    def test_get_meeting_code_skips_teams(self):
        """Verify that Teams meetings are skipped even if other links exist, and an info log is emitted."""
        event = {
            "summary": "Teams Sync",
            "location": "Microsoft Teams",
            "conferenceData": {"entryPoints": []},  # Assume no Google Meet link
        }
        code = self.service._get_meeting_code_from_event(event)
        self.assertIsNone(code)

    # Calendar Metadata
    def test_get_calendar_list_dto_conversion(self):
        """Verify calendar list retrieval and conversion to CalendarDTO objects."""
        mock_response = {
            "items": [
                {"id": "cal_1", "summary": "Team Alpha", "accessRole": "reader"},
                {"id": "cal_2", "summary": "Team Beta", "accessRole": "writer"},
            ]
        }
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.return_value = mock_response

        calendars = self.service._get_calendar_list()

        self.assertEqual(len(calendars), 2)
        self.assertIsInstance(calendars[0], CalendarDTO)
        self.assertEqual(calendars[0].calendar_id, "cal_1")
        self.assertEqual(calendars[0].access_role, "reader")

    def _service_listing(self, calendar_ids):
        return GoogleCalendarSyncService(
            logger=self.mock_logger,
            redis_client=self.mock_redis_client,
            google_calendar_client=self.mock_google_calendar_client,
            google_reports_client=self.mock_google_reports_client,
            retry_utils=self.mock_retry_utils,
            google_service=self.mock_google_service,
            bot_account_email="purrf@circlecat.org",
            activity_calendar_ids=calendar_ids,
        )

    def _indexed(self):
        """The mapping the rebuilt calendar index was written with."""
        pipeline = self.mock_redis_client.pipeline.return_value
        pipeline.hset.assert_called_once()
        return pipeline.hset.call_args.kwargs["mapping"]

    def test_cache_calendars_indexes_only_listed_calendars(self):
        """Shared calendars that are not listed stay out of the index and the sync."""
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "c_listed@group.calendar.google.com",
                    "summary": "Volunteer Hours",
                    "accessRole": "reader",
                },
                {
                    "id": "c_other@group.calendar.google.com",
                    "summary": "Newly Shared",
                    "accessRole": "reader",
                },
                {
                    "id": "c_own@group.calendar.google.com",
                    "summary": "Purrf Mentorship (prod)",
                    "accessRole": "owner",
                },
            ]
        }
        service = self._service_listing(["c_listed@group.calendar.google.com"])

        result = service._cache_calendars()

        self.assertEqual(result, ["c_listed@group.calendar.google.com"])
        self.assertEqual(
            self._indexed(),
            {
                "personal": "Personal Calendars",
                "c_listed@group.calendar.google.com": "Volunteer Hours",
            },
        )

    def test_cache_calendars_replaces_the_whole_index(self):
        """The index is deleted before it is written, in the same pipeline.

        Fields were only ever added before, so a calendar no longer synced
        stayed in Data Search as a source.
        """
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.return_value = {
            "items": []
        }
        pipeline = self.mock_redis_client.pipeline.return_value

        self._service_listing([])._cache_calendars()

        calls = [c[0] for c in pipeline.method_calls]
        self.assertLess(calls.index("delete"), calls.index("hset"))
        pipeline.delete.assert_called_once_with("calendarlist")
        self.assertEqual(self._indexed(), {"personal": "Personal Calendars"})
        self.mock_retry_utils.execute_pipeline.assert_called_once_with(pipeline)

    def test_cache_calendars_keeps_a_listed_calendar_the_list_call_missed(self):
        """A failed calendar list call must not drop a listed calendar from the index.

        A listed calendar never indexed before is left out: there is no name
        to show for it.
        """
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.side_effect = Exception(
            "Deadline Exceeded"
        )
        self.mock_redis_client.hgetall.return_value = {
            "personal": "Personal Calendars",
            "c_known@group.calendar.google.com": "Board Meetings",
            "c_dropped@group.calendar.google.com": "Old Team",
        }
        service = self._service_listing([
            "c_known@group.calendar.google.com",
            "c_unseen@group.calendar.google.com",
        ])

        result = service._cache_calendars()

        self.assertEqual(result, ["c_known@group.calendar.google.com"])
        self.assertEqual(
            self._indexed(),
            {
                "personal": "Personal Calendars",
                "c_known@group.calendar.google.com": "Board Meetings",
            },
        )
        logged = " ".join(str(c) for c in self.mock_logger.warning.call_args_list)
        self.assertIn("c_known@group.calendar.google.com", logged)
        self.assertIn("c_unseen@group.calendar.google.com", logged)

    def test_pull_calendar_history_syncs_listed_and_personal_calendars(self):
        self.mock_google_service.list_directory_all_people_ldap.return_value = {
            "id-1": "alice",
        }
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.return_value = {
            "items": [
                {
                    "id": "c_listed@group.calendar.google.com",
                    "summary": "Volunteer Hours",
                    "accessRole": "reader",
                },
                {
                    "id": "c_other@group.calendar.google.com",
                    "summary": "Newly Shared",
                    "accessRole": "writer",
                },
            ]
        }
        service = self._service_listing(["c_listed@group.calendar.google.com"])

        with (
            patch.object(
                service, "_cache_calendar_events", return_value={}
            ) as mock_cache_events,
            patch.object(service, "_cache_events_attendees"),
        ):
            service.pull_calendar_history(self.time_min_str, self.time_max_str)

        self.assertEqual(
            mock_cache_events.call_args.args[0],
            ["c_listed@group.calendar.google.com", "alice@circlecat.org"],
        )

    def test_pull_calendar_history_excludes_the_bot_account_calendar(self):
        """The bot account is listed in the domain directory like a person.

        pull_calendar_history turns every directory ldap into
        "<ldap>@circlecat.org", so without this filter the bot's own primary
        calendar -- where all three environments used to create meetings --
        gets synced as if it belonged to an employee, and every environment's
        analytics ends up holding every other environment's meetings.
        """
        self.mock_google_service.list_directory_all_people_ldap.return_value = {
            "id-1": "alice",
            "id-2": "purrf",
        }
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.return_value = {
            "items": []
        }

        with (
            patch.object(
                self.service, "_cache_calendar_events", return_value={}
            ) as mock_cache_events,
            patch.object(self.service, "_cache_events_attendees"),
        ):
            self.service.pull_calendar_history(self.time_min_str, self.time_max_str)

        synced_ids = mock_cache_events.call_args.args[0]
        self.assertIn("alice@circlecat.org", synced_ids)
        self.assertNotIn("purrf@circlecat.org", synced_ids)

    def test_pull_calendar_history_reads_attendance_past_the_range(self):
        """A meeting ending at 00:00 UTC is listed only by the pull of the day
        before; someone who left at 00:03 is logged after that range ends, so
        attendance is read past it."""
        self.mock_google_service.list_directory_all_people_ldap.return_value = {}
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.return_value = {
            "items": []
        }
        service = self._service_listing([])
        service.now = lambda: datetime(2026, 12, 9, 10, 50, tzinfo=timezone.utc)

        with (
            patch.object(
                service, "_cache_calendar_events", return_value={}
            ) as cache_events,
            patch.object(service, "_cache_events_attendees") as cache_attendance,
        ):
            service.pull_calendar_history(
                "2026-12-08T00:00:00Z", "2026-12-09T00:00:00Z"
            )

        self.assertEqual(
            cache_events.call_args.args[1:],
            ("2026-12-08T00:00:00Z", "2026-12-09T00:00:00Z"),
        )
        self.assertEqual(
            cache_attendance.call_args.args[1:],
            ("2026-12-08T00:00:00Z", "2026-12-09T10:50:00Z"),
        )

    def test_attendance_end_is_twelve_hours_past_a_range_long_gone(self):
        self.service.now = lambda: datetime(2026, 12, 11, tzinfo=timezone.utc)

        self.assertEqual(
            self.service._attendance_end("2026-09-07T23:59:59.999999Z"),
            "2026-09-08T11:59:59.999999Z",
        )

    def test_attendance_end_is_left_alone_when_already_past_now(self):
        self.service.now = lambda: datetime(2026, 12, 11, 3, tzinfo=timezone.utc)

        self.assertEqual(
            self.service._attendance_end("2026-12-11T23:59:59.999999Z"),
            "2026-12-11T23:59:59.999999Z",
        )

    def _daily_range_after(self, last_pulled_day):
        self.service.now = lambda: datetime(2026, 12, 11, 10, 50, tzinfo=timezone.utc)
        self.mock_redis_client.get.return_value = last_pulled_day
        return self.service.daily_range()

    def test_daily_range_without_a_record_is_yesterday(self):
        self.assertEqual(
            self._daily_range_after(None),
            ("2026-12-10T00:00:00Z", "2026-12-11T00:00:00Z"),
        )
        self.mock_redis_client.get.assert_called_once_with(
            "google:calendar:sync:last_pulled_day"
        )

    def test_daily_range_catches_up_the_days_a_failed_run_missed(self):
        # The runs of 12-09 and 12-10 failed after 12-07 was pulled.
        self.assertEqual(
            self._daily_range_after("2026-12-07"),
            ("2026-12-08T00:00:00Z", "2026-12-11T00:00:00Z"),
        )

    def test_daily_range_pulls_yesterday_again_on_a_second_run(self):
        self.assertEqual(
            self._daily_range_after("2026-12-10"),
            ("2026-12-10T00:00:00Z", "2026-12-11T00:00:00Z"),
        )

    def test_daily_range_starts_no_earlier_than_reports_keeps(self):
        self.assertEqual(
            self._daily_range_after("2026-01-05"),
            ("2026-06-14T00:00:00Z", "2026-12-11T00:00:00Z"),
        )

    def test_record_daily_pull_keeps_the_day_before_the_range_end(self):
        self.service.record_daily_pull("2026-12-11T00:00:00Z")

        self.mock_redis_client.set.assert_called_once_with(
            "google:calendar:sync:last_pulled_day", "2026-12-10"
        )

    def test_get_calendar_list_api_error_handling(self):
        """Verify that an empty list is returned and no crash occurs when the Calendar List API fails."""
        self.mock_google_calendar_client.calendarList.return_value.list.return_value.execute.side_effect = Exception(
            "Deadline Exceeded"
        )

        calendars = self.service._get_calendar_list()
        self.assertEqual(calendars, [])

    # Calendar event fetching
    def test_get_calendars_events_deduplication(self):
        """Test event deduplication logic: prefer non-personal calendars."""
        # Simulate the same event appearing in two calendars
        event_raw = {
            "id": "evt_duplicate",
            "summary": "Sync Meeting",
            "status": "confirmed",
            "start": {"dateTime": "2025-11-19T10:00:00Z"},
            "conferenceData": {
                "entryPoints": [
                    {
                        "entryPointType": "video",
                        "uri": "https://meet.google.com/aaa-bbb-ccc",
                    }
                ]
            },
        }

        def batch_side_effect(callback):
            mock_batch = MagicMock()

            def execute():
                # Simulate receiving responses from a personal calendar
                # followed by a team calendar
                callback("user@circlecat.org:rid1", {"items": [event_raw]}, None)
                callback("team@group.calendar:rid2", {"items": [event_raw]}, None)

            mock_batch.execute.side_effect = execute
            return mock_batch

        self.mock_google_calendar_client.new_batch_http_request.side_effect = (
            batch_side_effect
        )
        self.mock_google_calendar_client.events.return_value.list.return_value = (
            MagicMock()
        )

        events_dict = self.service._get_calendars_events(
            ["user@circlecat.org", "team@group.calendar"], "min", "max"
        )

        # The result should reference the non-personal calendar
        self.assertEqual(
            events_dict["evt_duplicate"].calendar_id, "team@group.calendar"
        )

    def test_get_calendars_events_filters_cancelled(self):
        """Verify that events with status 'cancelled' are completely filtered out."""
        event_cancelled = {
            "id": "bad_evt",
            "status": "cancelled",
            "summary": "Deleted Meeting",
            "start": {"dateTime": "2025-11-19T10:00:00Z"},
            "conferenceData": {
                "entryPoints": [
                    {
                        "entryPointType": "video",
                        "uri": "https://meet.google.com/abc-defg-hij",
                    }
                ]
            },
        }

        def batch_side_effect(callback):
            mock_batch = MagicMock()
            mock_batch.execute.side_effect = lambda: callback(
                "cal1:rid", {"items": [event_cancelled]}, None
            )
            return mock_batch

        self.mock_google_calendar_client.new_batch_http_request.side_effect = (
            batch_side_effect
        )
        self.mock_google_calendar_client.events.return_value.list.return_value = (
            MagicMock()
        )

        events_dict = self.service._get_calendars_events(["cal1"], "min", "max")
        self.assertEqual(len(events_dict), 0)

    # Attendance Matching
    def test_get_events_attendees_proximity_matching(self):
        """Test attendee proximity matching logic."""
        # Two events with the same meeting code: one at 10:00 and one at 14:00
        code = "code123"
        events = {
            "morn": CalendarEventDTO(
                event_id="morn",
                calendar_id="c",
                summary="S",
                start="2025-11-19T10:00:00Z",
                meeting_code=code,
            ),
            "aftn": CalendarEventDTO(
                event_id="aftn",
                calendar_id="c",
                summary="S",
                start="2025-11-19T14:00:00Z",
                meeting_code=code,
            ),
        }

        # Simulate an attendee joining at 10:05
        join_ts = int(datetime(2025, 11, 19, 10, 5, tzinfo=timezone.utc).timestamp())
        mock_response = {
            "items": [
                {
                    "events": [
                        {
                            "actor": {"email": "Bob@circlecat.org"},
                            "parameters": [
                                {
                                    "name": "start_timestamp_seconds",
                                    "intValue": join_ts,
                                },
                                {
                                    "name": "duration_seconds",
                                    "intValue": 1800,
                                },
                            ],
                        }
                    ]
                }
            ]
        }

        def batch_side_effect(callback):
            mock_batch = MagicMock()
            mock_batch.execute.side_effect = lambda: callback(code, mock_response, None)
            return mock_batch

        self.mock_google_reports_client.new_batch_http_request.side_effect = (
            batch_side_effect
        )
        self.mock_google_reports_client.activities.return_value.list.return_value = (
            MagicMock()
        )

        result = self.service._get_events_attendees(
            events, self.time_min_str, self.time_max_str
        )

        # The attendee should match only the 10:00 event
        self.assertEqual(len(result["morn"]), 1)
        self.assertEqual(len(result["aftn"]), 0)
        self.assertEqual(result["morn"][0].ldap, "bob")

    @patch("backend.historical_data.google_calendar_sync_service.time.sleep")
    def test_get_events_attendees_reads_every_page(self, _sleep):
        """A meeting code with more records than one page holds is read to
        its last page."""
        code = "code123"
        events = {
            "evt1": CalendarEventDTO(
                event_id="evt1",
                calendar_id="c",
                summary="S",
                start="2025-11-19T10:00:00Z",
                meeting_code=code,
            )
        }
        join_ts = int(datetime(2025, 11, 19, 10, 5, tzinfo=timezone.utc).timestamp())

        def call_ended(email):
            return {
                "events": [
                    {
                        "actor": {"email": email},
                        "parameters": [
                            {"name": "start_timestamp_seconds", "intValue": join_ts},
                            {"name": "duration_seconds", "intValue": 1800},
                        ],
                    }
                ]
            }

        pages = {
            None: {"items": [call_ended("bob@circlecat.org")], "nextPageToken": "p2"},
            "p2": {"items": [call_ended("alice@circlecat.org")]},
        }
        # Each request is its list() arguments, so a batch can answer by page.
        self.mock_google_reports_client.activities.return_value.list.side_effect = (
            lambda **kwargs: kwargs
        )

        def batch_side_effect(callback):
            mock_batch = MagicMock()
            added = []
            mock_batch.add.side_effect = lambda req, request_id: added.append((
                req,
                request_id,
            ))
            mock_batch.execute.side_effect = lambda: [
                callback(request_id, pages[req["pageToken"]], None)
                for req, request_id in added
            ]
            return mock_batch

        self.mock_google_reports_client.new_batch_http_request.side_effect = (
            batch_side_effect
        )

        result = self.service._get_events_attendees(events, "min", "max")

        self.assertEqual(sorted(a.ldap for a in result["evt1"]), ["alice", "bob"])
        tokens = [
            c.kwargs["pageToken"]
            for c in self.mock_google_reports_client.activities.return_value.list.call_args_list
        ]
        self.assertEqual(tokens, [None, "p2"])

    def test_get_events_attendees_outside_window(self):
        """Verify that attendance records are discarded when the join time is more than 2 hours away from the scheduled start."""
        code = "code123"
        events = {
            "evt1": CalendarEventDTO(
                event_id="evt1",
                calendar_id="c",
                summary="S",
                start="2025-11-19T10:00:00Z",
                meeting_code=code,
            )
        }

        # Simulate joining at 13:00 (3 hours after the scheduled 10:00 start)
        late_join_ts = int(
            datetime(2025, 11, 19, 13, 0, tzinfo=timezone.utc).timestamp()
        )
        mock_response = {
            "items": [
                {
                    "events": [
                        {
                            "actor": {"email": "late_user@circlecat.org"},
                            "parameters": [
                                {
                                    "name": "start_timestamp_seconds",
                                    "intValue": late_join_ts,
                                },
                                {
                                    "name": "duration_seconds",
                                    "intValue": 600,
                                },
                            ],
                        }
                    ]
                }
            ]
        }

        def batch_side_effect(callback):
            mock_batch = MagicMock()
            mock_batch.execute.side_effect = lambda: callback(code, mock_response, None)
            return mock_batch

        self.mock_google_reports_client.new_batch_http_request.side_effect = (
            batch_side_effect
        )
        self.mock_google_reports_client.activities.return_value.list.return_value = (
            MagicMock()
        )

        result = self.service._get_events_attendees(events, "min", "max")
        # Outside MATCH_WINDOW_SECONDS (7200 seconds), the result should be empty
        self.assertEqual(len(result["evt1"]), 0)

    def test_get_events_attendees_empty_response(self):
        """Verify that an empty API response does not raise errors and is handled correctly."""
        code = "empty_code"
        events = {
            "e1": CalendarEventDTO(
                event_id="e1",
                calendar_id="c",
                summary="S",
                start="2025-11-19T10:00:00Z",
                meeting_code=code,
            )
        }

        def batch_side_effect(callback):
            mock_batch = MagicMock()
            mock_batch.execute.side_effect = lambda: callback(code, {"items": []}, None)
            return mock_batch

        self.mock_google_reports_client.new_batch_http_request.side_effect = (
            batch_side_effect
        )
        self.mock_google_reports_client.activities.return_value.list.return_value = (
            MagicMock()
        )

        result = self.service._get_events_attendees(events, "min", "max")
        self.assertEqual(result["e1"], [])

    # Redis & Persistence
    def test_cache_calendar_events_strips_suffix(self):
        """Test that instance suffixes are removed when writing to Redis."""
        eid = "base_20251119T100000Z"
        dto = CalendarEventDTO(
            event_id=eid,
            calendar_id="team_cal",
            summary="Daily Standup",
            start="2025-11-19T10:00:00Z",
            meeting_code="code",
        )

        self.service._get_calendars_events = MagicMock(return_value={eid: dto})
        mock_pipeline = MagicMock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline

        self.service._cache_calendar_events(["team_cal"], "min", "max")

        # Expected Redis key should have the suffix removed
        mock_pipeline.set.assert_called_with(
            "event:base",
            json.dumps({
                "summary": "Daily Standup",
                "calendar_id": "team_cal",
                "is_recurring": False,
            }),
        )

    def test_cache_events_attendees_user_index(self):
        """Test calendar_id alias mapping when indexing user events with ZADD."""
        eid = "evt_1"
        # Personal calendar event
        dto = CalendarEventDTO(
            event_id=eid,
            calendar_id="user@circlecat.org",
            summary="S",
            start="2025-11-19T10:00:00Z",
            meeting_code="c",
        )
        att = AttendanceDTO(
            ldap="alice",
            join_time=datetime(2025, 11, 19, 10, 0, tzinfo=timezone.utc),
            leave_time=datetime(2025, 11, 19, 10, 10, tzinfo=timezone.utc),
        )

        self.service._get_events_attendees = MagicMock(return_value={eid: [att]})
        mock_pipeline = MagicMock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline

        self.service._cache_events_attendees({eid: dto}, "min", "max")

        # Verify that the calendar_id is mapped to "personal" in the ZADD key
        mock_pipeline.zadd.assert_called_with(
            "calendar:personal:user:alice:events",
            {eid: dto.start_ts},
        )

    def test_cache_calendar_events_empty_input(self):
        """Verify that the pipeline does not break when no events are returned from calendars."""
        self.service._get_calendars_events = MagicMock(return_value={})
        mock_pipeline = MagicMock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline

        res = self.service._cache_calendar_events(["cal1"], "min", "max")
        self.assertEqual(res, {})
        mock_pipeline.execute.assert_called_once()

    def test_cache_events_attendees_skips_invalid_ldap(self):
        """Verify that attendance records without a valid LDAP are not written to Redis."""
        eid = "evt1"
        dto = CalendarEventDTO(
            event_id=eid,
            calendar_id="c",
            summary="S",
            start="2025-11-19T10:00:00Z",
            meeting_code="c",
        )
        # Simulate an attendance record without an LDAP
        bad_att = AttendanceDTO(
            ldap="",
            join_time=datetime(2025, 11, 19, 10, 0, tzinfo=timezone.utc),
            leave_time=datetime(2025, 11, 19, 10, 10, tzinfo=timezone.utc),
        )

        self.service._get_events_attendees = MagicMock(return_value={eid: [bad_att]})
        mock_pipeline = MagicMock()
        self.mock_redis_client.pipeline.return_value = mock_pipeline

        self.service._cache_events_attendees({eid: dto}, "min", "max")
        mock_pipeline.sadd.assert_not_called()


if __name__ == "__main__":
    main()
