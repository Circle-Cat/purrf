import json
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from backend.common.constants import (
    GOOGLE_CALENDAR_EVENT_DETAIL_KEY,
    GOOGLE_CALENDAR_LIST_INDEX_KEY,
    GOOGLE_CALENDAR_USER_EVENTS_KEY,
    GOOGLE_EVENT_ATTENDANCE_KEY,
)
from backend.historical_data import meeting_weekly_counter
from backend.historical_data.meeting_weekly_counter import MeetingWeeklyCounter
from backend.repository.meeting_weekly_stats_repository import MeetingWeekCounts
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

# A Friday; the window then starts on Monday 2026-09-14.
TODAY = date(2026, 12, 4)
WINDOW_START = date(2026, 9, 14)
WINDOW_WEEKS = {WINDOW_START + timedelta(weeks=i) for i in range(12)}

SHARED = "c_volunteer@group.calendar.google.com"
DROPPED = "c_dropped@group.calendar.google.com"


def at(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def stamp(moment):
    return moment.isoformat().replace("+00:00", "Z")


class MeetingWeeklyCounterTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.redis = FakeRedis()
        self.redis.hset(
            GOOGLE_CALENDAR_LIST_INDEX_KEY,
            mapping={"personal": "Personal Calendars", SHARED: "Volunteer Hours"},
        )
        self.repo = MagicMock()
        self.repo.has_rows = AsyncMock(return_value=True)
        self.repo.replace_weeks = AsyncMock()
        self.repo.keep_larger = AsyncMock()
        self.repo.held_weeks = AsyncMock(return_value=set())
        self.session = MagicMock()
        self.session.commit = AsyncMock()
        self.counter = MeetingWeeklyCounter(
            logger=MagicMock(),
            redis_client=self.redis,
            meeting_weekly_stats_repository=self.repo,
            today=lambda: TODAY,
        )

    def meet(self, calendar, ldap, event_id, start, *spans, described=True):
        """Store a meeting the way the calendar pull does.

        Each span is a (join, leave) pair of attendance for ``ldap``.
        """
        self.redis.zadd(
            GOOGLE_CALENDAR_USER_EVENTS_KEY.format(calendar_id=calendar, ldap=ldap),
            {event_id: int(start.timestamp())},
        )
        if spans:
            self.redis.sadd(
                GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id=event_id, ldap=ldap),
                *[
                    json.dumps({"join_time": stamp(join), "leave_time": stamp(leave)})
                    for join, leave in spans
                ],
            )
        if described:
            self.redis.set(
                GOOGLE_CALENDAR_EVENT_DETAIL_KEY.format(
                    event_id=event_id.split("_")[0]
                ),
                json.dumps({"summary": "Sync", "calendar_id": calendar}),
            )

    @staticmethod
    def events(calendar, ldap):
        return GOOGLE_CALENDAR_USER_EVENTS_KEY.format(calendar_id=calendar, ldap=ldap)

    @staticmethod
    def attendance(event_id, ldap):
        return GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id=event_id, ldap=ldap)

    @staticmethod
    def detail(base_id):
        return GOOGLE_CALENDAR_EVENT_DETAIL_KEY.format(event_id=base_id)

    def written(self):
        """The window's weeks and their rows."""
        _, weeks, rows = self.repo.replace_weeks.await_args.args
        return weeks, sorted(rows, key=lambda r: (r.ldap, r.calendar_id, r.week_start))

    def kept(self):
        """The rows before the window, kept where larger."""
        _, rows = self.repo.keep_larger.await_args.args
        return sorted(rows, key=lambda r: (r.ldap, r.calendar_id, r.week_start))

    async def test_counts_each_person_calendar_and_week(self):
        # Two meetings in the week of 2026-11-23, one in the next.
        self.meet(
            "personal",
            "alice",
            "a1",
            at(2026, 11, 24, 15),
            (at(2026, 11, 24, 15), at(2026, 11, 24, 15, 30)),
        )
        self.meet(
            "personal",
            "alice",
            "a2_20261126T090000Z",
            at(2026, 11, 26, 9),
            (at(2026, 11, 26, 9, 5), at(2026, 11, 26, 9, 50)),
        )
        self.meet(
            "personal",
            "alice",
            "a3",
            at(2026, 11, 30, 10),
            (at(2026, 11, 30, 10), at(2026, 11, 30, 10, 20)),
        )
        self.meet(
            SHARED,
            "alice",
            "s1",
            at(2026, 11, 25, 18),
            (at(2026, 11, 25, 18), at(2026, 11, 25, 19)),
        )
        self.meet(
            "personal",
            "bob",
            "b1",
            at(2026, 11, 27, 12),
            (at(2026, 11, 27, 12), at(2026, 11, 27, 12, 15)),
        )

        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(
            rows,
            [
                MeetingWeekCounts("alice", SHARED, date(2026, 11, 23), 3600, 1),
                MeetingWeekCounts("alice", "personal", date(2026, 11, 23), 4500, 2),
                MeetingWeekCounts("alice", "personal", date(2026, 11, 30), 1200, 1),
                MeetingWeekCounts("bob", "personal", date(2026, 11, 23), 900, 1),
            ],
        )
        self.session.commit.assert_awaited()

    async def test_a_rejoined_meeting_counts_once_with_both_spans(self):
        self.meet(
            "personal",
            "carol",
            "c1",
            at(2026, 11, 24, 15),
            (at(2026, 11, 24, 15), at(2026, 11, 24, 15, 10)),
            (at(2026, 11, 24, 15, 12), at(2026, 11, 24, 15, 40)),
        )

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [MeetingWeekCounts("carol", "personal", date(2026, 11, 23), 2280, 1)]
        )

    async def test_a_meeting_counts_in_the_week_it_starts(self):
        # Starts Sunday 23:30 UTC and runs into Monday.
        self.meet(
            "personal",
            "dave",
            "d1",
            at(2026, 11, 29, 23, 30),
            (at(2026, 11, 29, 23, 30), at(2026, 11, 30, 0, 45)),
        )

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [MeetingWeekCounts("dave", "personal", date(2026, 11, 23), 4500, 1)]
        )

    async def test_skips_meetings_the_hours_query_skips(self):
        """No attendance, or no stored event details: not counted, as when read."""
        self.meet("personal", "erin", "e1", at(2026, 11, 24, 15))
        self.meet(
            "personal",
            "erin",
            "e4",
            at(2026, 11, 27, 15),
            (at(2026, 11, 27, 15), at(2026, 11, 27, 16)),
        )
        self.redis.set(GOOGLE_CALENDAR_EVENT_DETAIL_KEY.format(event_id="e4"), "{}")
        self.meet(
            "personal",
            "erin",
            "e2",
            at(2026, 11, 25, 15),
            (at(2026, 11, 25, 15), at(2026, 11, 25, 15, 30)),
            described=False,
        )
        self.meet(
            "personal",
            "erin",
            "e3",
            at(2026, 11, 26, 15),
            (at(2026, 11, 26, 15), at(2026, 11, 26, 15, 45)),
        )

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [MeetingWeekCounts("erin", "personal", date(2026, 11, 23), 2700, 1)]
        )

    async def test_a_meeting_joined_early_counts_in_the_week_it_is_scheduled(self):
        """The week comes from the scheduled start, not the first join."""
        self.meet(
            "personal",
            "ivan",
            "i1",
            at(2026, 11, 30, 0, 0),
            (at(2026, 11, 29, 23, 55), at(2026, 11, 30, 0, 30)),
        )

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [MeetingWeekCounts("ivan", "personal", date(2026, 11, 30), 2100, 1)]
        )

    async def test_unreadable_or_open_attendance_records_add_no_time(self):
        """A record that is not JSON is skipped; one with no leave time adds
        nothing but still marks the meeting attended, as when read."""
        self.meet(
            "personal",
            "judy",
            "j1",
            at(2026, 11, 24, 15),
            (at(2026, 11, 24, 15), at(2026, 11, 24, 15, 10)),
        )
        attendance = GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id="j1", ldap="judy")
        self.redis.sadd(attendance, "not json")
        self.redis.sadd(
            attendance, json.dumps({"join_time": stamp(at(2026, 11, 24, 15, 20))})
        )
        self.meet("personal", "judy", "j2", at(2026, 11, 25, 15))
        self.redis.sadd(
            GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id="j2", ldap="judy"),
            json.dumps({"join_time": stamp(at(2026, 11, 25, 15))}),
        )

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [MeetingWeekCounts("judy", "personal", date(2026, 11, 23), 600, 2)]
        )

    async def test_skips_calendars_not_in_the_calendar_index(self):
        """A calendar taken off the list keeps its old meetings in Redis.

        Pulled again, those meetings are stored under personal too, so
        counting the old calendar would count them twice.
        """
        self.meet(
            DROPPED,
            "frank",
            "f1",
            at(2026, 11, 24, 15),
            (at(2026, 11, 24, 15), at(2026, 11, 24, 16)),
        )
        self.meet(
            "personal",
            "frank",
            "f1",
            at(2026, 11, 24, 15),
            (at(2026, 11, 24, 15), at(2026, 11, 24, 16)),
        )

        await self.counter.recount(self.session)

        _, rows = self.written()
        self.assertEqual(
            rows, [MeetingWeekCounts("frank", "personal", date(2026, 11, 23), 3600, 1)]
        )

    async def test_weeks_before_the_window_are_only_added_to(self):
        """Redis no longer holds them whole after a trim, so they are never
        written over; their counts are kept where larger."""
        self.meet(
            "personal",
            "grace",
            "g1",
            at(2026, 9, 11, 15),
            (at(2026, 9, 11, 15), at(2026, 9, 11, 15, 30)),
        )
        self.meet(
            "personal",
            "grace",
            "g2",
            at(2026, 9, 14, 0, 10),
            (at(2026, 9, 14, 0, 10), at(2026, 9, 14, 0, 25)),
        )
        # Older than Google keeps attendance; still counted from Redis.
        self.meet(
            SHARED,
            "grace",
            "g0",
            at(2026, 3, 4, 15),
            (at(2026, 3, 4, 15), at(2026, 3, 4, 16)),
        )

        result = await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(
            rows, [MeetingWeekCounts("grace", "personal", WINDOW_START, 900, 1)]
        )
        self.assertEqual(
            self.kept(),
            [
                MeetingWeekCounts("grace", SHARED, date(2026, 3, 2), 3600, 1),
                MeetingWeekCounts("grace", "personal", date(2026, 9, 7), 1800, 1),
            ],
        )
        self.assertEqual((result["rows"], result["older_rows"]), (1, 2))

    async def test_the_read_transaction_ends_before_redis_is_counted(self):
        """The Redis count can take a while on the first run; the connection
        must not sit idle in a transaction meanwhile."""
        order = []
        self.repo.has_rows.side_effect = lambda session: order.append("has_rows")
        self.session.commit.side_effect = lambda: order.append("commit")
        counted = self.counter.count_meetings
        self.counter.count_meetings = lambda: order.append("count") or counted()

        await self.counter.recount(self.session)

        self.assertEqual(order[:3], ["has_rows", "commit", "count"])

    async def test_first_run_counts_every_week(self):
        self.repo.has_rows.return_value = False
        self.meet(
            "personal",
            "heidi",
            "h1",
            at(2026, 6, 17, 15),
            (at(2026, 6, 17, 15), at(2026, 6, 17, 15, 50)),
        )

        result = await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(rows, [])
        self.assertEqual(
            self.kept(),
            [MeetingWeekCounts("heidi", "personal", date(2026, 6, 15), 3000, 1)],
        )
        self.assertEqual(
            result,
            {
                "weeks": 12,
                "rows": 0,
                "older_rows": 1,
                "first_run": True,
                "trimmed": 0,
                "not_in_totals": 0,
            },
        )
        self.repo.held_weeks.assert_not_awaited()
        # The first count leaves Redis whole, to be checked against.
        self.assertIn(self.events("personal", "heidi"), self.redis.zsets)
        self.assertIn(self.attendance("h1", "heidi"), self.redis.sets)

    async def test_nothing_stored_still_clears_the_window(self):
        """A week whose meetings are gone must lose its rows."""
        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(rows, [])

    async def test_later_runs_trim_meetings_the_totals_hold(self):
        self.meet(
            "personal",
            "ivan",
            "old1",
            at(2026, 9, 13, 23, 59) + timedelta(seconds=59),
            (at(2026, 9, 13, 23), at(2026, 9, 13, 23, 30)),
        )
        # The window's first second.
        self.meet(
            "personal",
            "ivan",
            "new1",
            at(2026, 9, 14, 0),
            (at(2026, 9, 14, 0), at(2026, 9, 14, 0, 30)),
        )
        hour = (at(2026, 8, 3, 15), at(2026, 8, 3, 16))
        self.meet(SHARED, "ivan", "sh1", at(2026, 8, 3, 15), hour)
        self.meet(SHARED, "judy", "sh1", at(2026, 8, 3, 15), hour)
        self.repo.held_weeks.return_value = {
            ("ivan", "personal", date(2026, 9, 7)),
            ("ivan", SHARED, date(2026, 8, 3)),
            ("judy", SHARED, date(2026, 8, 3)),
        }

        result = await self.counter.recount(self.session)

        self.repo.held_weeks.assert_awaited_once_with(self.session, WINDOW_START)
        self.assertEqual((result["trimmed"], result["not_in_totals"]), (3, 0))
        self.assertEqual(
            self.redis.zrange(self.events("personal", "ivan"), 0, -1), ["new1"]
        )
        self.assertNotIn(self.events(SHARED, "ivan"), self.redis.zsets)
        self.assertNotIn(self.events(SHARED, "judy"), self.redis.zsets)
        for gone in (
            self.attendance("old1", "ivan"),
            self.attendance("sh1", "ivan"),
            self.attendance("sh1", "judy"),
        ):
            self.assertNotIn(gone, self.redis.sets)
        self.assertIn(self.attendance("new1", "ivan"), self.redis.sets)
        self.assertIsNone(self.redis.get(self.detail("old1")))
        self.assertIsNone(self.redis.get(self.detail("sh1")))
        self.assertIsNotNone(self.redis.get(self.detail("new1")))

    async def test_meetings_the_totals_do_not_hold_stay(self):
        """A calendar put back on the list after the first count: its old
        meetings were never counted, so they must not be deleted."""
        self.meet(
            SHARED,
            "kara",
            "late1",
            at(2026, 8, 5, 15),
            (at(2026, 8, 5, 15), at(2026, 8, 5, 16)),
        )
        # The totals hold kara's personal week, not the shared calendar's.
        self.repo.held_weeks.return_value = {("kara", "personal", date(2026, 8, 3))}

        result = await self.counter.recount(self.session)

        self.assertEqual((result["trimmed"], result["not_in_totals"]), (0, 1))
        self.assertIn(self.events(SHARED, "kara"), self.redis.zsets)
        self.assertIn(self.attendance("late1", "kara"), self.redis.sets)
        self.assertIsNotNone(self.redis.get(self.detail("late1")))

    async def test_only_the_week_the_totals_hold_is_trimmed(self):
        for event_id, day in (("before", 2), ("held", 5), ("after", 10)):
            start = at(2026, 8, day, 15)
            self.meet(
                "personal", "kara", event_id, start, (start, at(2026, 8, day, 16))
            )
        self.repo.held_weeks.return_value = {("kara", "personal", date(2026, 8, 3))}

        result = await self.counter.recount(self.session)

        self.assertEqual((result["trimmed"], result["not_in_totals"]), (1, 2))
        self.assertEqual(
            self.redis.zrange(self.events("personal", "kara"), 0, -1),
            ["before", "after"],
        )
        self.assertNotIn(self.attendance("held", "kara"), self.redis.sets)
        self.assertIn(self.attendance("before", "kara"), self.redis.sets)
        self.assertIn(self.attendance("after", "kara"), self.redis.sets)

    async def test_a_meeting_the_totals_do_not_hold_keeps_what_it_shares(self):
        """The same meeting under a held calendar and one the totals do not
        hold: its attendance and details stay for the entry left behind."""
        hour = (at(2026, 8, 4, 15), at(2026, 8, 4, 16))
        self.meet("personal", "kara", "both1", at(2026, 8, 4, 15), hour)
        self.meet(SHARED, "kara", "both1", at(2026, 8, 4, 15), hour)
        self.repo.held_weeks.return_value = {("kara", "personal", date(2026, 8, 3))}

        result = await self.counter.recount(self.session)

        self.assertEqual((result["trimmed"], result["not_in_totals"]), (1, 1))
        self.assertNotIn(self.events("personal", "kara"), self.redis.zsets)
        self.assertIn(self.events(SHARED, "kara"), self.redis.zsets)
        self.assertIn(self.attendance("both1", "kara"), self.redis.sets)
        self.assertIsNotNone(self.redis.get(self.detail("both1")))

    async def test_calendars_off_the_list_are_not_trimmed_and_keep_details(self):
        hour = (at(2026, 8, 4, 15), at(2026, 8, 4, 16))
        self.meet("personal", "ivan", "both1", at(2026, 8, 4, 15), hour)
        self.meet(DROPPED, "liam", "both1", at(2026, 8, 4, 15), hour)
        self.repo.held_weeks.return_value = {
            ("ivan", "personal", date(2026, 8, 3)),
            ("liam", DROPPED, date(2026, 8, 3)),
        }

        result = await self.counter.recount(self.session)

        self.assertEqual(result["trimmed"], 1)
        self.assertNotIn(self.events("personal", "ivan"), self.redis.zsets)
        self.assertIn(self.events(DROPPED, "liam"), self.redis.zsets)
        self.assertIn(self.attendance("both1", "liam"), self.redis.sets)
        self.assertIsNotNone(self.redis.get(self.detail("both1")))

    async def test_a_series_keeps_its_details_while_any_instance_stays(self):
        self.meet(
            "personal",
            "ivan",
            "rec_20260907T150000Z",
            at(2026, 9, 7, 15),
            (at(2026, 9, 7, 15), at(2026, 9, 7, 15, 30)),
        )
        self.meet(
            "personal",
            "ivan",
            "rec_20260921T150000Z",
            at(2026, 9, 21, 15),
            (at(2026, 9, 21, 15), at(2026, 9, 21, 15, 30)),
        )
        # A series whose every instance is before the window.
        self.meet(
            "personal",
            "ivan",
            "done_20260803T150000Z",
            at(2026, 8, 3, 15),
            (at(2026, 8, 3, 15), at(2026, 8, 3, 15, 30)),
        )
        self.repo.held_weeks.return_value = {
            ("ivan", "personal", date(2026, 9, 7)),
            ("ivan", "personal", date(2026, 8, 3)),
        }

        await self.counter.recount(self.session)

        self.assertEqual(
            self.redis.zrange(self.events("personal", "ivan"), 0, -1),
            ["rec_20260921T150000Z"],
        )
        self.assertIsNotNone(self.redis.get(self.detail("rec")))
        self.assertIsNone(self.redis.get(self.detail("done")))

    async def test_details_stay_while_another_person_still_holds_the_meeting(self):
        """Moved into the window after one person's attendance was stored:
        the old entry goes, the details the new one needs stay."""
        self.meet(
            "personal",
            "judy",
            "mv1",
            at(2026, 9, 1, 15),
            (at(2026, 9, 1, 15), at(2026, 9, 1, 16)),
        )
        self.meet(
            "personal",
            "ivan",
            "mv1",
            at(2026, 10, 6, 15),
            (at(2026, 10, 6, 15), at(2026, 10, 6, 16)),
        )
        self.repo.held_weeks.return_value = {("judy", "personal", date(2026, 8, 31))}

        result = await self.counter.recount(self.session)

        self.assertEqual(result["trimmed"], 1)
        self.assertNotIn(self.events("personal", "judy"), self.redis.zsets)
        self.assertNotIn(self.attendance("mv1", "judy"), self.redis.sets)
        self.assertIn(self.attendance("mv1", "ivan"), self.redis.sets)
        self.assertIsNotNone(self.redis.get(self.detail("mv1")))

    async def test_a_trim_cut_short_leaves_the_index_entries_to_find_again(self):
        self.meet(
            "personal",
            "ivan",
            "old1",
            at(2026, 9, 1, 15),
            (at(2026, 9, 1, 15), at(2026, 9, 1, 16)),
        )
        self.repo.held_weeks.return_value = {("ivan", "personal", date(2026, 8, 31))}

        def unreachable(*_):
            raise ConnectionError("Redis went away")

        self.redis.zrem = unreachable

        with self.assertRaises(ConnectionError):
            await self.counter.recount(self.session)

        self.assertNotIn(self.attendance("old1", "ivan"), self.redis.sets)
        self.assertIn(self.events("personal", "ivan"), self.redis.zsets)

    async def test_attendance_another_calendar_still_needs_stays(self):
        """Attendance is kept per person, not per calendar: a meeting stored
        under personal and under a calendar off the list shares it."""
        hour = (at(2026, 8, 4, 15), at(2026, 8, 4, 16))
        self.meet("personal", "ivan", "both1", at(2026, 8, 4, 15), hour)
        self.meet(DROPPED, "ivan", "both1", at(2026, 8, 4, 15), hour)
        self.repo.held_weeks.return_value = {("ivan", "personal", date(2026, 8, 3))}

        result = await self.counter.recount(self.session)

        self.assertEqual(result["trimmed"], 1)
        self.assertNotIn(self.events("personal", "ivan"), self.redis.zsets)
        self.assertIn(self.events(DROPPED, "ivan"), self.redis.zsets)
        self.assertIn(self.attendance("both1", "ivan"), self.redis.sets)

    async def test_what_the_totals_hold_is_read_after_they_are_written(self):
        order = []
        self.session.commit.side_effect = lambda: order.append("commit")
        self.repo.replace_weeks.side_effect = lambda *_: order.append("replace")
        self.repo.keep_larger.side_effect = lambda *_: order.append("keep")
        self.repo.held_weeks.side_effect = lambda *_: order.append("held") or set()

        await self.counter.recount(self.session)

        self.assertEqual(order[1:], ["replace", "keep", "commit", "held", "commit"])

    async def test_a_trim_spread_over_many_round_trips_deletes_it_all(self):
        hour = (at(2026, 8, 4, 15), at(2026, 8, 4, 16))
        for person in ("ivan", "judy", "kara"):
            for n in range(3):
                self.meet("personal", person, f"m{n}", at(2026, 8, 4, 15), hour)
        self.repo.held_weeks.return_value = {
            (person, "personal", date(2026, 8, 3))
            for person in ("ivan", "judy", "kara")
        }

        with patch.object(meeting_weekly_counter, "_TRIM_BATCH", 2):
            result = await self.counter.recount(self.session)

        self.assertEqual(result["trimmed"], 9)
        self.assertEqual(self.redis.zsets, {})
        self.assertEqual(self.redis.sets, {})
        for n in range(3):
            self.assertIsNone(self.redis.get(self.detail(f"m{n}")))

    async def test_a_meeting_after_this_week_is_written_with_its_week(self):
        """A pull ending in the future can store a meeting next week."""
        self.meet(
            "personal",
            "kim",
            "k1",
            at(2026, 12, 8, 15),
            (at(2026, 12, 8, 15), at(2026, 12, 8, 15, 30)),
        )

        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS | {date(2026, 12, 7)})
        self.assertEqual(
            rows, [MeetingWeekCounts("kim", "personal", date(2026, 12, 7), 1800, 1)]
        )

    async def test_trimming_waits_for_the_totals_to_be_written(self):
        """If writing the totals fails, Redis must still hold the meetings."""
        self.meet(
            "personal",
            "ivan",
            "old1",
            at(2026, 9, 1, 15),
            (at(2026, 9, 1, 15), at(2026, 9, 1, 16)),
        )
        self.repo.held_weeks.return_value = {("ivan", "personal", date(2026, 8, 31))}
        self.repo.replace_weeks.side_effect = RuntimeError("database down")

        with self.assertRaises(RuntimeError):
            await self.counter.recount(self.session)

        self.assertIn(self.events("personal", "ivan"), self.redis.zsets)
        self.assertIn(self.attendance("old1", "ivan"), self.redis.sets)


if __name__ == "__main__":
    unittest.main()
