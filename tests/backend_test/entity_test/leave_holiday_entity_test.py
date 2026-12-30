import datetime
import unittest

from backend.entity.leave_holiday_entity import LeaveHolidayEntity


class TestLeaveHolidayEntity(unittest.TestCase):
    def test_holiday_carries_year_date_name_and_exchangeability(self):
        holiday = LeaveHolidayEntity(
            year=2026,
            date=datetime.date(2026, 10, 1),
            name="National Day",
            is_exchangeable=True,
        )

        self.assertEqual(holiday.__tablename__, "leave_holiday")
        self.assertEqual(holiday.year, 2026)
        self.assertEqual(holiday.date, datetime.date(2026, 10, 1))
        self.assertEqual(holiday.name, "National Day")
        self.assertTrue(holiday.is_exchangeable)

    def test_a_date_is_entered_once_per_region_with_region_and_year_leading(self):
        """The leading columns matter: "has 2027 been entered for this region?"
        is answered by an existence lookup on this index."""
        unique = [
            constraint
            for constraint in LeaveHolidayEntity.__table__.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        ]

        self.assertEqual(len(unique), 1)
        self.assertEqual(
            [column.name for column in unique[0].columns], ["region", "year", "date"]
        )

    def test_a_check_constraint_ties_the_redundant_year_to_the_date(self):
        checks = [
            str(constraint.sqltext)
            for constraint in LeaveHolidayEntity.__table__.constraints
            if constraint.__class__.__name__ == "CheckConstraint"
        ]

        self.assertEqual(len(checks), 1)
        self.assertIn("EXTRACT(YEAR FROM date)", checks[0])

    def test_every_holiday_belongs_to_a_region(self):
        self.assertFalse(LeaveHolidayEntity.__table__.c.region.nullable)


if __name__ == "__main__":
    unittest.main()
