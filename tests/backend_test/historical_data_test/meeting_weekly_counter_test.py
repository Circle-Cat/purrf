import json
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from backend.common.constants import (
    GOOGLE_CALENDAR_EVENT_DETAIL_KEY,
    GOOGLE_CALENDAR_LIST_INDEX_KEY,
    GOOGLE_CALENDAR_USER_EVENTS_KEY,
    GOOGLE_EVENT_ATTENDANCE_KEY,
)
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

    def written(self):
        _, weeks, rows = self.repo.replace_weeks.await_args.args
        return weeks, sorted(rows, key=lambda r: (r.ldap, r.calendar_id, r.week_start))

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

    async def test_later_runs_leave_weeks_before_the_window_alone(self):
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

        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(
            rows, [MeetingWeekCounts("grace", "personal", WINDOW_START, 900, 1)]
        )

    async def test_a_pull_reaching_back_rewrites_its_earlier_weeks(self):
        """A 180-day backfill can move old meetings to personal; their weeks,
        before the window, must be written again or they stay short."""
        self.meet(
            "personal",
            "kim",
            "k1",
            at(2026, 6, 24, 15),
            (at(2026, 6, 24, 15), at(2026, 6, 24, 15, 40)),
        )
        self.meet(
            "personal",
            "kim",
            "k2",
            at(2026, 7, 8, 15),
            (at(2026, 7, 8, 15), at(2026, 7, 8, 15, 25)),
        )

        result = await self.counter.recount(self.session, date(2026, 7, 9))

        weeks, rows = self.written()
        # Every week from the pull's first week, 2026-07-06, to this one.
        self.assertEqual(
            weeks, {date(2026, 7, 6) + timedelta(weeks=i) for i in range(22)}
        )
        self.assertEqual(
            rows, [MeetingWeekCounts("kim", "personal", date(2026, 7, 6), 1500, 1)]
        )
        self.assertEqual(result["weeks"], 22)

    async def test_a_pull_inside_the_window_rewrites_only_the_window(self):
        await self.counter.recount(self.session, date(2026, 12, 3))

        weeks, _ = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)

    async def test_the_read_transaction_ends_before_redis_is_counted(self):
        """The Redis count can take a while on the first run; the connection
        must not sit idle in a transaction meanwhile."""
        order = []
        self.repo.has_rows.side_effect = lambda session: order.append("has_rows")
        self.session.commit.side_effect = lambda: order.append("commit")
        counted = self.counter.count_meetings
        self.counter.count_meetings = lambda since: order.append("count") or counted(
            since
        )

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
        self.assertEqual(weeks, WINDOW_WEEKS | {date(2026, 6, 15)})
        self.assertEqual(
            rows, [MeetingWeekCounts("heidi", "personal", date(2026, 6, 15), 3000, 1)]
        )
        self.assertEqual(result, {"weeks": 13, "rows": 1, "first_run": True})

    async def test_nothing_stored_still_clears_the_window(self):
        """A week whose meetings are gone must lose its rows."""
        await self.counter.recount(self.session)

        weeks, rows = self.written()
        self.assertEqual(weeks, WINDOW_WEEKS)
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
