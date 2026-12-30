import unittest

from backend.common.leave_enums import LeavePlan
from backend.leave.employment_profile import (
    EmploymentProfile,
    ProfileProblem,
    build_employment_profile,
    is_in_leave_scope,
    leave_plan,
)


class BuildEmploymentProfileTest(unittest.TestCase):
    """A raw Graph user payload becomes an EmploymentProfile or a named problem."""

    def _raw(self, **overrides) -> dict:
        raw = {
            "mail": "alice@u.circlecat.org",
            "employeeType": "Full-time Employee",
            "officeLocation": "CN-CAN-ZQ",
            "jobTitle": "Software Engineer (L3)",
            "employeeHireDate": "2024-03-01T00:00:00Z",
            "employeeLeaveDateTime": None,
            "managerLdap": "bob",
        }
        raw.update(overrides)
        return raw

    def test_full_time_cn_swe_is_eligible_with_parsed_level(self):
        profile = build_employment_profile(self._raw())

        self.assertEqual(
            profile,
            EmploymentProfile(
                ldap="alice",
                level="L3",
                annual_hours=80,
                hire_date="2024-03-01",
                leave_date=None,
                manager_ldap="bob",
                problems=(),
            ),
        )

    def test_ldap_is_lowercased(self):
        profile = build_employment_profile(self._raw(mail="Alice@u.circlecat.org"))

        self.assertEqual(profile.ldap, "alice")

    def test_non_swe_job_title_gets_zero_hours_and_no_problem(self):
        """Deliberately silent: entitlement is 0h and admins are not alerted."""
        profile = build_employment_profile(self._raw(jobTitle="Office Manager"))

        self.assertEqual(profile.annual_hours, 0)
        self.assertIsNone(profile.level)
        self.assertEqual(profile.problems, ())

    def test_missing_hire_date_is_reported_as_a_problem(self):
        profile = build_employment_profile(self._raw(employeeHireDate=None))

        self.assertEqual(profile.problems, (ProfileProblem.MISSING_HIRE_DATE,))

    def test_missing_manager_is_reported_as_a_problem(self):
        profile = build_employment_profile(self._raw(managerLdap=None))

        self.assertEqual(profile.problems, (ProfileProblem.MISSING_MANAGER,))

    def test_unparseable_job_title_shaped_like_a_level_is_a_problem(self):
        """`Software Engineer (L9)` is a typo, not a non-SWE role."""
        profile = build_employment_profile(self._raw(jobTitle="Software Engineer (L9)"))

        self.assertEqual(profile.problems, (ProfileProblem.UNPARSEABLE_JOB_TITLE,))

    def test_level_parsing_ignores_case(self):
        profile = build_employment_profile(self._raw(jobTitle="software engineer (l2)"))

        self.assertEqual(profile.level, "L2")
        self.assertEqual(profile.annual_hours, 80)

    def test_hire_date_is_the_beijing_calendar_date_not_the_utc_one(self):
        """Azure stores Beijing midnight as 16:00 the previous day in UTC.

        Truncating the timestamp gives the UTC date, which is a day early. The
        hire date is the accrual start point, so that day is real.
        """
        profile = build_employment_profile(
            self._raw(employeeHireDate="2025-03-23T16:00:00+00:00")
        )

        self.assertEqual(profile.hire_date, "2025-03-24")

    def test_a_date_already_carrying_the_beijing_offset_is_unchanged(self):
        """The conversion is a no-op when Azure already hands back +08:00."""
        profile = build_employment_profile(
            self._raw(employeeHireDate="2024-03-01T00:00:00+08:00")
        )

        self.assertEqual(profile.hire_date, "2024-03-01")

    def test_a_date_already_on_the_beijing_day_is_unchanged(self):
        profile = build_employment_profile(
            self._raw(employeeHireDate="2024-03-01T00:00:00Z")
        )

        self.assertEqual(profile.hire_date, "2024-03-01")

    def test_leave_date_gets_the_same_treatment(self):
        profile = build_employment_profile(
            self._raw(employeeLeaveDateTime="2025-06-30T16:00:00+00:00")
        )

        self.assertEqual(profile.leave_date, "2025-07-01")

    def test_l1_is_eligible_but_has_no_entitlement(self):
        profile = build_employment_profile(self._raw(jobTitle="Software Engineer (L1)"))

        self.assertEqual(profile.level, "L1")
        self.assertEqual(profile.annual_hours, 0)
        self.assertEqual(profile.problems, ())


class LeavePlanTest(unittest.TestCase):
    """Which rules somebody falls under, judged on their Azure record."""

    def _raw(self, **overrides) -> dict:
        raw = {
            "mail": "Alice@circlecat.org",
            "employeeType": "Full-time Employee",
            "officeLocation": "CN-CAN-ZQ",
        }
        raw.update(overrides)
        return raw

    def test_the_office_decides_the_region(self):
        for office, employee_type, plan in (
            ("CN-CAN-ZQ", "Full-time Employee", LeavePlan.CN_FULL_TIME),
            ("Remote", "Full-time Employee", LeavePlan.CN_FULL_TIME),
            ("CN-CAN-ZQ", "Intern", None),
            ("CN-CAN-ZQ", None, None),
            ("US-CA-SFO", "Full-time Employee", LeavePlan.US),
            ("US-CA-SFO", "Intern", LeavePlan.US),
            ("Remote - US", None, LeavePlan.US),
            ("US_CA_SFO", None, LeavePlan.US),
            # "us" inside another word is not the United States.
            ("Augusta House", "Intern", None),
            (None, "Full-time Employee", None),
            ("  ", "Full-time Employee", None),
        ):
            with self.subTest(office=office, employee_type=employee_type):
                self.assertIs(
                    leave_plan(
                        self._raw(officeLocation=office, employeeType=employee_type)
                    ),
                    plan,
                )

    def test_only_the_employees_group_is_covered(self):
        self.assertTrue(is_in_leave_scope(self._raw(), frozenset({"alice"})))
        self.assertFalse(is_in_leave_scope(self._raw(), frozenset({"bob"})))

    def test_a_united_states_profile_needs_no_hire_date_or_level(self):
        profile = build_employment_profile(
            self._raw(
                officeLocation="US-CA-SFO",
                jobTitle="Software Engineer (L9)",
                employeeHireDate=None,
                # 1 July in Beijing and UTC, still 30 June in Los Angeles.
                employeeLeaveDateTime="2027-07-01T05:00:00Z",
                managerLdap="bob",
            )
        )

        self.assertIs(profile.plan, LeavePlan.US)
        self.assertIsNone(profile.level)
        self.assertEqual(profile.annual_hours, 0)
        self.assertEqual(profile.leave_date, "2027-06-30")
        self.assertEqual(profile.problems, ())


class TestAccountEnabled(unittest.TestCase):
    """The accrual engine's fallback for "has left".

    A leaver is supposed to carry employeeLeaveDateTime, and one of the five
    China full-timers in the directory is disabled with that field empty. On
    the leave date alone that person would keep accruing for good.
    """

    def test_a_disabled_account_is_carried_onto_the_profile(self):
        profile = build_employment_profile({
            "mail": "ann@circlecat.org",
            "jobTitle": "Software Engineer (L3)",
            "employeeHireDate": "2024-03-01T00:00:00Z",
            "managerLdap": "bob",
            "accountEnabled": False,
        })

        self.assertFalse(profile.account_enabled)

    def test_an_enabled_account_is_carried_onto_the_profile(self):
        profile = build_employment_profile({
            "mail": "ann@circlecat.org",
            "jobTitle": "Software Engineer (L3)",
            "employeeHireDate": "2024-03-01T00:00:00Z",
            "managerLdap": "bob",
            "accountEnabled": True,
        })

        self.assertTrue(profile.account_enabled)

    def test_a_payload_without_the_field_counts_as_enabled(self):
        """Erring the other way would stop accrual for the entire directory
        the moment the field went missing, and stopping is invisible in a
        balance while over-paying is not."""
        profile = build_employment_profile({
            "mail": "ann@circlecat.org",
            "jobTitle": "Software Engineer (L3)",
            "employeeHireDate": "2024-03-01T00:00:00Z",
            "managerLdap": "bob",
        })

        self.assertTrue(profile.account_enabled)


if __name__ == "__main__":
    unittest.main()
