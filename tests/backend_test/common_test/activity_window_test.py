import unittest
from datetime import date, datetime, timedelta, timezone

from backend.common.activity_window import (
    split_at_window,
    ActivityRange,
    resolve_range,
    week_of,
    whole_weeks,
    window_start,
    window_weeks,
)

UTC = timezone.utc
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

    def test_range_starting_inside_the_window_is_exact(self):
        r = resolve_range(WINDOW_START, date(2026, 10, 1), TODAY)

        self.assertEqual(r, ActivityRange(WINDOW_START, date(2026, 10, 1), True))
        self.assertEqual(r.start, datetime(2026, 9, 14, tzinfo=UTC))
        self.assertEqual(r.end, datetime(2026, 10, 1, 23, 59, 59, 999999, tzinfo=UTC))

    def test_range_starting_before_the_window_is_whole_weeks(self):
        r = resolve_range(date(2026, 9, 13), date(2026, 10, 1), TODAY)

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


if __name__ == "__main__":
    unittest.main()
