import unittest
from datetime import date, datetime, timedelta, timezone

from backend.common.activity_window import (
    day_end,
    day_start,
    split_at_window,
    split_moments,
    ActivityRange,
    week_of,
    whole_weeks,
    window_start,
    window_weeks,
)

UTC = timezone.utc
BEIJING = timezone(timedelta(hours=8))
LOS_ANGELES = timezone(timedelta(hours=-8))
# A Friday; its week starts Monday Nov 30, and the window 11 weeks before that.
TODAY = date(2026, 12, 4)
WINDOW_START = date(2026, 9, 14)


class TestActivityWindow(unittest.TestCase):
    def test_window_starts_on_the_monday_eleven_weeks_before_this_one(self):
        self.assertEqual(window_start(TODAY), WINDOW_START)
        self.assertEqual(window_start(date(2026, 11, 30)), WINDOW_START)
        self.assertEqual(window_start(date(2026, 12, 7)), date(2026, 9, 21))

    def test_week_of_is_the_utc_monday(self):
        self.assertEqual(
            week_of(datetime(2026, 11, 2, 0, 0, tzinfo=UTC)), date(2026, 11, 2)
        )
        self.assertEqual(
            week_of(datetime(2026, 11, 8, 23, 59, tzinfo=UTC)), date(2026, 11, 2)
        )
        self.assertEqual(
            week_of(datetime(2026, 11, 9, 0, 0, tzinfo=UTC)), date(2026, 11, 9)
        )

    def test_week_of_converts_to_utc_first(self):
        # Monday 02:00 in Beijing is still Sunday in UTC.
        beijing_monday = datetime(
            2026, 11, 9, 2, 0, tzinfo=timezone(timedelta(hours=8))
        )
        self.assertEqual(week_of(beijing_monday), date(2026, 11, 2))

    def test_window_weeks_are_the_twelve_mondays_ending_with_this_week(self):
        weeks = window_weeks(TODAY)

        self.assertEqual(len(weeks), 12)
        self.assertEqual(min(weeks), WINDOW_START)
        self.assertEqual(max(weeks), date(2026, 11, 30))
        self.assertTrue(all(w.weekday() == 0 for w in weeks))

    def test_a_range_runs_from_its_first_midnight_to_its_last_moment(self):
        r = ActivityRange(WINDOW_START, date(2026, 10, 1), True)

        self.assertEqual(r.start, datetime(2026, 9, 14, tzinfo=UTC))
        self.assertEqual(r.end, datetime(2026, 10, 1, 23, 59, 59, 999999, tzinfo=UTC))

    def test_whole_weeks_run_monday_to_sunday(self):
        r = whole_weeks(date(2026, 9, 13), date(2026, 10, 1))

        self.assertEqual(r, ActivityRange(date(2026, 9, 7), date(2026, 10, 4), False))
        self.assertEqual(r.first_week, date(2026, 9, 7))
        self.assertEqual(r.last_week, date(2026, 9, 28))

    def test_whole_weeks_of_whole_weeks_are_the_same_days(self):
        self.assertEqual(
            whole_weeks(date(2026, 6, 1), date(2026, 6, 14)),
            ActivityRange(date(2026, 6, 1), date(2026, 6, 14), False),
        )


class TestSplitAtWindow(unittest.TestCase):
    def test_inside_the_window_is_read_to_the_day(self):
        split = split_at_window(date(2026, 9, 16), date(2026, 10, 2), TODAY)

        self.assertIsNone(split.weeks)
        self.assertEqual(
            split.recent,
            ActivityRange(date(2026, 9, 16), date(2026, 10, 2), exact=True),
        )
        self.assertEqual(split.covered, split.recent)

    def test_window_start_itself_is_inside(self):
        split = split_at_window(WINDOW_START, TODAY, TODAY)

        self.assertIsNone(split.weeks)

    def test_before_the_window_reads_whole_weeks(self):
        # Wednesday to Thursday, both before the window.
        split = split_at_window(date(2026, 6, 3), date(2026, 7, 2), TODAY)

        self.assertEqual(split.weeks, (date(2026, 6, 1), date(2026, 6, 29)))
        self.assertIsNone(split.recent)
        self.assertEqual(
            split.covered,
            ActivityRange(date(2026, 6, 1), date(2026, 7, 5), exact=False),
        )

    def test_ending_the_day_before_the_window_reads_no_window_day(self):
        split = split_at_window(
            date(2026, 8, 1), WINDOW_START - timedelta(days=1), TODAY
        )

        self.assertEqual(split.weeks, (date(2026, 7, 27), date(2026, 9, 7)))
        self.assertIsNone(split.recent)

    def test_across_the_window_start_splits_at_it(self):
        split = split_at_window(date(2026, 6, 3), date(2026, 11, 20), TODAY)

        self.assertEqual(split.weeks, (date(2026, 6, 1), date(2026, 9, 7)))
        self.assertEqual(
            split.recent, ActivityRange(WINDOW_START, date(2026, 11, 20), exact=True)
        )
        self.assertEqual(
            split.covered,
            ActivityRange(date(2026, 6, 1), date(2026, 11, 20), exact=False),
        )


class TestSplitMoments(unittest.TestCase):
    def test_utc_days_split_as_their_days_do(self):
        start = datetime(2026, 11, 2, tzinfo=UTC)
        end = day_end(date(2026, 11, 20))

        split = split_moments(start, end, TODAY)

        self.assertEqual(
            (split.covered.first_day, split.covered.last_day),
            (date(2026, 11, 2), date(2026, 11, 20)),
        )
        self.assertEqual((split.recent.start, split.recent.end), (start, end))
        self.assertIsNone(split.weeks)

    def test_days_east_of_utc_are_read_between_their_moments(self):
        start = datetime(2026, 11, 2, tzinfo=BEIJING)
        end = datetime(2026, 11, 20, 23, 59, 59, 999999, tzinfo=BEIJING)

        split = split_moments(start, end, TODAY)

        # 00:00 UTC on Nov 2 is 08:00 in Beijing on Nov 2, so the days kept
        # by UTC date are the days asked for.
        self.assertEqual(
            (split.recent.first_day, split.recent.last_day),
            (date(2026, 11, 2), date(2026, 11, 20)),
        )
        self.assertEqual((split.recent.start, split.recent.end), (start, end))
        self.assertTrue(split.covered.exact)
        self.assertTrue(split.covered.start.isoformat().startswith("2026-11-02T00:00"))

    def test_days_west_of_utc_start_with_the_next_utc_midnight(self):
        start = datetime(2026, 11, 2, tzinfo=LOS_ANGELES)
        end = datetime(2026, 11, 20, 23, 59, 59, 999999, tzinfo=LOS_ANGELES)

        split = split_moments(start, end, TODAY)

        # 00:00 UTC on Nov 2 is still Nov 1 in Los Angeles.
        self.assertEqual(
            (split.recent.first_day, split.recent.last_day),
            (date(2026, 11, 3), date(2026, 11, 21)),
        )
        self.assertEqual((split.recent.start, split.recent.end), (start, end))

    def test_no_utc_midnight_between_the_moments_leaves_no_days(self):
        # Today in Beijing before 08:00, still yesterday in UTC.
        start = datetime(2026, 12, 5, tzinfo=BEIJING)
        end = day_end(TODAY)

        split = split_moments(start, end, TODAY)

        self.assertGreater(split.recent.first_day, split.recent.last_day)
        self.assertEqual((split.recent.start, split.recent.end), (start, end))

    def test_moments_before_the_window_are_not_read(self):
        # The window's first day in Beijing starts 8 hours before it in UTC.
        start = datetime(2026, 9, 14, tzinfo=BEIJING)
        end = day_end(date(2026, 9, 20))

        split = split_moments(start, end, TODAY)

        self.assertIsNone(split.weeks)
        self.assertEqual(split.recent.start, day_start(WINDOW_START))

    def test_across_the_window_start_keeps_the_last_moment(self):
        start = datetime(2026, 9, 1, tzinfo=BEIJING)
        end = datetime(2026, 11, 20, 23, 59, 59, 999999, tzinfo=BEIJING)

        split = split_moments(start, end, TODAY)

        self.assertEqual(split.weeks, (date(2026, 8, 31), date(2026, 9, 7)))
        self.assertEqual(split.covered.start, day_start(date(2026, 8, 31)))
        self.assertEqual(split.covered.end, end)
        self.assertEqual(split.recent.start, day_start(WINDOW_START))
        self.assertEqual(split.recent.end, end)

    def test_before_the_window_reads_whole_utc_weeks(self):
        start = datetime(2026, 8, 3, tzinfo=BEIJING)
        end = datetime(2026, 8, 20, 23, 59, 59, 999999, tzinfo=BEIJING)

        split = split_moments(start, end, TODAY)

        self.assertEqual(split.weeks, (date(2026, 8, 3), date(2026, 8, 17)))
        self.assertIsNone(split.recent)
        self.assertEqual(split.covered.end, day_end(date(2026, 8, 23)))


if __name__ == "__main__":
    unittest.main()
