from unittest import TestCase, main
from unittest.mock import MagicMock

from backend.common.exceptions import ActivityDataUnavailableError
from backend.common.constants import (
    LDAP_KEY_TEMPLATE,
    MicrosoftAccountStatus,
    MicrosoftGroups,
)
from backend.internal_activity_service.ldap_service import LdapService


class TestLdapService(TestCase):
    def setUp(self):
        self.logger = MagicMock()
        self.redis_client = MagicMock()
        self.retry_utils = MagicMock()
        self.service = LdapService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
        )
        self.retry_utils.get_retry_on_transient.side_effect = (
            lambda fn, *args, **kwargs: fn(*args, **kwargs)
        )
        self.retry_utils.execute_pipeline.side_effect = (
            lambda pipeline: pipeline.execute()
        )

    def test_get_ldaps_by_status_and_group_single_status_and_group(self):
        status = MicrosoftAccountStatus.ACTIVE
        groups = [MicrosoftGroups.EMPLOYEES]

        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock

        expected_redis_result = [{"alice": "Alice", "bob": "Bob"}]
        pipeline_mock.execute.return_value = expected_redis_result

        result = self.service.get_ldaps_by_status_and_group(status, groups)

        self.redis_client.pipeline.assert_called_once()
        key = LDAP_KEY_TEMPLATE.format(
            account_status=status.value, group=groups[0].value
        )
        pipeline_mock.hgetall.assert_called_once_with(key)
        self.retry_utils.execute_pipeline.assert_called_once_with(pipeline_mock)

        expected_output = {"employees": {"active": {"alice": "Alice", "bob": "Bob"}}}
        self.assertEqual(result, expected_output)

    def test_get_ldaps_by_status_and_group_all_status_multiple_groups(self):
        status = MicrosoftAccountStatus.ALL
        groups = [MicrosoftGroups.EMPLOYEES, MicrosoftGroups.INTERNS]

        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock

        redis_results = [
            {"emp_active": "Emp Active"},
            {"emp_term": "Emp Terminated"},
            {"intern_active": "Intern Active"},
            {},
        ]
        pipeline_mock.execute.return_value = redis_results

        result = self.service.get_ldaps_by_status_and_group(status, groups)

        self.assertEqual(pipeline_mock.hgetall.call_count, 4)

        expected_output = {
            "employees": {
                "active": {"emp_active": "Emp Active"},
                "terminated": {"emp_term": "Emp Terminated"},
            },
            "interns": {
                "active": {"intern_active": "Intern Active"},
                "terminated": {},
            },
        }
        self.assertEqual(result, expected_output)

    def test_get_ldaps_by_status_and_group_repeated_group_keeps_groups_apart(self):
        stored = {
            LDAP_KEY_TEMPLATE.format(account_status="active", group="employees"): {
                "emp": "Employee"
            },
            LDAP_KEY_TEMPLATE.format(account_status="active", group="interns"): {
                "intern": "Intern"
            },
        }
        pipeline_mock = MagicMock()
        queued = []
        pipeline_mock.hgetall.side_effect = queued.append
        pipeline_mock.execute.side_effect = lambda: [stored[k] for k in queued]
        self.redis_client.pipeline.return_value = pipeline_mock

        result = self.service.get_ldaps_by_status_and_group(
            MicrosoftAccountStatus.ACTIVE,
            [
                MicrosoftGroups.EMPLOYEES,
                MicrosoftGroups.EMPLOYEES,
                MicrosoftGroups.INTERNS,
            ],
        )

        self.assertEqual(
            result,
            {
                "employees": {"active": {"emp": "Employee"}},
                "interns": {"active": {"intern": "Intern"}},
            },
        )

    def test_get_ldaps_by_status_and_group_no_groups(self):
        status = MicrosoftAccountStatus.ACTIVE
        groups = []

        with self.assertRaises(TypeError):
            self.service.get_ldaps_by_status_and_group(status, groups)

    def test_get_ldaps_by_groups_and_no_status(self):
        status = None
        groups = [MicrosoftGroups.EMPLOYEES, MicrosoftGroups.INTERNS]

        with self.assertRaises(TypeError):
            self.service.get_ldaps_by_status_and_group(status, groups)

    def test_get_ldaps_by_status_and_group_redis_returns_nothing(self):
        status = MicrosoftAccountStatus.ACTIVE
        groups = [MicrosoftGroups.EMPLOYEES]

        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock
        pipeline_mock.execute.return_value = [{}]

        result = self.service.get_ldaps_by_status_and_group(status, groups)

        expected_output = {"employees": {"active": {}}}
        self.assertEqual(result, expected_output)

    def test_get_ldaps_by_status_and_group_raises_when_redis_answers_short(self):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock
        groups = [MicrosoftGroups.EMPLOYEES, MicrosoftGroups.INTERNS]
        for reply in ([], [{"alice": "Alice"}], [{}, Exception("WRONGTYPE")]):
            with self.subTest(reply=reply):
                pipeline_mock.execute.return_value = reply

                with self.assertRaises(ActivityDataUnavailableError):
                    self.service.get_ldaps_by_status_and_group(
                        MicrosoftAccountStatus.ACTIVE, groups
                    )

    def test_returns_all_ldaps_from_all_groups_and_statuses(self):
        pipeline = MagicMock()
        self.redis_client.pipeline.return_value = pipeline
        pipeline.hkeys.side_effect = lambda key: None
        pipeline.execute.return_value = [["ldap1"], ["ldap2"], ["ldap3"], [], [], []]

        result = self.service.get_all_ldaps()

        expected_keys = []
        for group in MicrosoftGroups:
            for status in (
                MicrosoftAccountStatus.ACTIVE,
                MicrosoftAccountStatus.TERMINATED,
            ):
                expected_keys.append(
                    LDAP_KEY_TEMPLATE.format(
                        account_status=status.value,
                        group=group.value,
                    )
                )

        actual_keys = [args[0] for args, _ in pipeline.hkeys.call_args_list]

        self.assertEqual(set(result), {"ldap1", "ldap2", "ldap3"})
        self.assertEqual(set(actual_keys), set(expected_keys))

    def test_get_all_ldaps_raises_when_redis_answers_short(self):
        pipeline = MagicMock()
        self.redis_client.pipeline.return_value = pipeline
        for reply in ([], [["ldap1"], ["ldap2"]], [[]] * 5 + [Exception("WRONGTYPE")]):
            with self.subTest(reply=reply):
                pipeline.execute.return_value = reply

                with self.assertRaises(ActivityDataUnavailableError):
                    self.service.get_all_ldaps()

    def test_pipeline_execute_with_empty_ldaps(self):
        pipeline = MagicMock()
        self.redis_client.pipeline.return_value = pipeline
        pipeline.hkeys.side_effect = lambda key: None
        pipeline.execute.return_value = [[]] * 6

        result = self.service.get_all_ldaps()
        self.assertEqual(result, [])

    def test_get_directory_ldaps_lowercases_every_ldap(self):
        pipeline = MagicMock()
        self.redis_client.pipeline.return_value = pipeline
        pipeline.execute.return_value = [["Ann.Lee"], [b"bob"], [], [], [], []]

        self.assertEqual(self.service.get_directory_ldaps(), {"ann.lee", "bob"})

    def test_get_directory_ldaps_is_none_when_redis_fails(self):
        """A short answer or a dropped connection must not take everyone's
        ldap away; the callers fall back to the addresses."""
        pipeline = MagicMock()
        self.redis_client.pipeline.return_value = pipeline
        for failure in (
            lambda: pipeline.execute.configure_mock(return_value=[]),
            lambda: pipeline.execute.configure_mock(
                side_effect=ConnectionError("down")
            ),
        ):
            with self.subTest(failure=failure):
                failure()

                self.assertIsNone(self.service.get_directory_ldaps())
                self.logger.warning.assert_called()

    def test_get_active_interns_ldaps_returns_list(self):
        self.redis_client.hkeys.return_value = ["intern1", "intern2"]

        result = self.service.get_active_interns_ldaps()

        expected_key = LDAP_KEY_TEMPLATE.format(
            account_status=MicrosoftAccountStatus.ACTIVE.value,
            group=MicrosoftGroups.INTERNS.value,
        )

        self.assertIn(
            expected_key,
            [args[0] for args, _ in self.redis_client.hkeys.call_args_list],
        )
        self.assertEqual(result, ["intern1", "intern2"])

    def test_get_active_interns_ldaps_empty_redis_returns_empty_list(self):
        self.redis_client.hkeys.return_value = []

        result = self.service.get_active_interns_ldaps()

        self.assertEqual(result, [])

    def test_get_all_active_interns_and_employees_ldaps(self):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock

        expected_keys = [
            LDAP_KEY_TEMPLATE.format(
                account_status=MicrosoftAccountStatus.ACTIVE.value,
                group=MicrosoftGroups.INTERNS.value,
            ),
            LDAP_KEY_TEMPLATE.format(
                account_status=MicrosoftAccountStatus.ACTIVE.value,
                group=MicrosoftGroups.EMPLOYEES.value,
            ),
        ]

        pipeline_mock.hkeys.side_effect = lambda key: [f"ldap_for_{key}"]
        pipeline_mock.execute.return_value = [
            ["ldap_for_interns"],
            ["ldap_for_employees"],
        ]

        result = self.service.get_all_active_interns_and_employees_ldaps()

        for key in expected_keys:
            pipeline_mock.hkeys.assert_any_call(key)

        self.assertEqual(
            sorted(result), sorted(["ldap_for_interns", "ldap_for_employees"])
        )

    def test_get_all_active_interns_and_employees_ldaps_from_some_groups_within_ldaps(
        self,
    ):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock

        pipeline_mock.hkeys.side_effect = lambda key: (
            [] if "intern" in key else ["ldap_for_employee"]
        )

        pipeline_mock.execute.return_value = [[], ["ldap_for_employee"]]

        expected_keys = [
            LDAP_KEY_TEMPLATE.format(
                account_status=MicrosoftAccountStatus.ACTIVE.value,
                group=MicrosoftGroups.INTERNS.value,
            ),
            LDAP_KEY_TEMPLATE.format(
                account_status=MicrosoftAccountStatus.ACTIVE.value,
                group=MicrosoftGroups.EMPLOYEES.value,
            ),
        ]

        result = self.service.get_all_active_interns_and_employees_ldaps()

        for key in expected_keys:
            pipeline_mock.hkeys.assert_any_call(key)

        self.assertEqual(result, ["ldap_for_employee"])

    def test_get_all_active_interns_and_employees_ldaps_raises_when_redis_answers_short(
        self,
    ):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock
        for reply in ([], [["ldap1"]], [["ldap1"], Exception("WRONGTYPE")]):
            with self.subTest(reply=reply):
                pipeline_mock.execute.return_value = reply

                with self.assertRaises(ActivityDataUnavailableError):
                    self.service.get_all_active_interns_and_employees_ldaps()

    def test_get_all_active_interns_and_employees_ldaps_pipeline_execute_with_empty_ldaps(
        self,
    ):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock

        pipeline_mock.hkeys.side_effect = (
            lambda key: ["ldap_for_interns"] if "interns" in key else []
        )
        pipeline_mock.execute.return_value = [[], []]

        result = self.service.get_all_active_interns_and_employees_ldaps()
        self.assertEqual(result, [])

    def test_get_all_active_interns_and_employees_ldaps_empty_redis_returns_empty_list(
        self,
    ):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock

        pipeline_mock.hkeys.side_effect = lambda key: None
        pipeline_mock.execute.return_value = [[], []]

        expected_keys = [
            LDAP_KEY_TEMPLATE.format(
                account_status=MicrosoftAccountStatus.ACTIVE.value,
                group=MicrosoftGroups.INTERNS.value,
            ),
            LDAP_KEY_TEMPLATE.format(
                account_status=MicrosoftAccountStatus.ACTIVE.value,
                group=MicrosoftGroups.EMPLOYEES.value,
            ),
        ]

        result = self.service.get_all_active_interns_and_employees_ldaps()

        for key in expected_keys:
            pipeline_mock.hkeys.assert_any_call(key)

        self.assertEqual(result, [])

    def test_get_all_active_interns_and_employees_ldaps_redis_raises_exception(self):
        pipeline_mock = MagicMock()
        self.redis_client.pipeline.return_value = pipeline_mock
        pipeline_mock.execute.side_effect = Exception("Redis connection error")

        with self.assertRaises(Exception) as context:
            self.service.get_all_active_interns_and_employees_ldaps()

        self.assertEqual(str(context.exception), "Redis connection error")


if __name__ == "__main__":
    main()
