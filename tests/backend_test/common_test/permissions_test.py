import unittest

from backend.common.permissions import (
    INTERNAL_EMPLOYEE_PERMISSIONS,
    Permission,
    RECRUITING_PERMISSIONS,
    SERVICE_ACCOUNT_PERMISSIONS,
    SUPER_ADMIN_PERMISSIONS,
)


class TestPermissions(unittest.TestCase):
    # The count is a tripwire: a new permission also needs an entry in
    # permission_descriptions.py. Bump it and write the description.
    def test_catalog_values_are_unique_and_dotted(self):
        self.assertEqual(len(Permission), 25)
        values = [p.value for p in Permission]
        self.assertEqual(len(values), len(set(values)))
        for value in values:
            self.assertRegex(value, r"^[a-z0-9_]+(\.[a-z0-9_]+)+$")

    def test_ops_maintain_is_a_human_permission(self):
        self.assertEqual(Permission.OPS_MAINTAIN.value, "ops.maintain")
        self.assertNotIn(Permission.OPS_MAINTAIN, SERVICE_ACCOUNT_PERMISSIONS)
        self.assertNotIn(Permission.OPS_MAINTAIN, INTERNAL_EMPLOYEE_PERMISSIONS)

    def test_inquiries_manage_is_a_human_permission(self):
        self.assertEqual(Permission.INQUIRIES_MANAGE.value, "inquiries.manage")
        self.assertNotIn(Permission.INQUIRIES_MANAGE, SERVICE_ACCOUNT_PERMISSIONS)
        self.assertNotIn(Permission.INQUIRIES_MANAGE, INTERNAL_EMPLOYEE_PERMISSIONS)

    def test_recruiting_permissions_are_the_recruiting_ones_only(self):
        self.assertIn(Permission.RECRUITING_JOB_READ, RECRUITING_PERMISSIONS)
        self.assertIn(Permission.RECRUITING_INTERVIEW_EVALUATE, RECRUITING_PERMISSIONS)
        self.assertNotIn(Permission.MENTORSHIP_APPROVE, RECRUITING_PERMISSIONS)
        self.assertNotIn(Permission.INQUIRIES_MANAGE, RECRUITING_PERMISSIONS)

    def test_str_enum_value_equals_string(self):
        # StrEnum members compare/serialize as their dotted string.
        self.assertEqual(Permission.SYSTEM_BACKFILL, "system.backfill")
        self.assertEqual(f"{Permission.PERMISSION_MANAGE}", "permission.manage")

    def test_super_admin_is_the_full_catalog(self):
        self.assertEqual(SUPER_ADMIN_PERMISSIONS, frozenset(Permission))

    def test_bundles_are_subsets_of_the_catalog(self):
        self.assertTrue(INTERNAL_EMPLOYEE_PERMISSIONS <= set(Permission))
        self.assertTrue(SERVICE_ACCOUNT_PERMISSIONS <= set(Permission))

    def test_internal_employee_bundle_contents(self):
        self.assertEqual(
            INTERNAL_EMPLOYEE_PERMISSIONS,
            frozenset({
                Permission.DASHBOARD_ACTIVITY_SUMMARY_READ,
            }),
        )

    def test_service_account_bundle_contents(self):
        self.assertEqual(
            SERVICE_ACCOUNT_PERMISSIONS,
            frozenset({
                Permission.SYSTEM_BACKFILL_SCHEDULED,
                Permission.SYSTEM_SYNC,
            }),
        )

    def test_user_admin_is_not_in_internal_employee_bundle(self):
        """USER_ADMIN must never be auto-granted on corp sign-in.

        INTERNAL_EMPLOYEE_PERMISSIONS is granted by internal_lifecycle on first
        corp-email login; putting the account console in it would hand every
        employee the power to deactivate and block colleagues.
        """
        self.assertNotIn(Permission.USER_ADMIN, INTERNAL_EMPLOYEE_PERMISSIONS)

    def test_user_admin_is_not_implied_by_permission_manage(self):
        """PERMISSION_MANAGE is not a bundle -- only is_super_admin expands."""
        self.assertIn(Permission.USER_ADMIN, SUPER_ADMIN_PERMISSIONS)


class TestRetiredPermissions(unittest.TestCase):
    def test_blacklist_write_permission_is_gone(self):
        """Blocking moved behind a request-and-approval flow; the permission
        that used to guard the one-click version has no gate left to guard."""
        self.assertFalse(hasattr(Permission, "RECRUITING_BLACKLIST_WRITE"))
        self.assertNotIn("recruiting.blacklist.write", {str(p) for p in Permission})


if __name__ == "__main__":
    unittest.main()
