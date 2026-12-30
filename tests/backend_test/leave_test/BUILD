load("@rules_python//python:defs.bzl", "py_test")

py_test(
    name = "employment_profile_test",
    srcs = ["employment_profile_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/leave:employment_profile",
    ],
)

py_test(
    name = "coverage_report_test",
    srcs = ["coverage_report_test.py"],
    deps = [
        "//backend/leave:coverage_report",
    ],
)

py_test(
    name = "employment_sync_service_test",
    srcs = ["employment_sync_service_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/common:permissions",
        "//backend/leave:employment_sync_service",
        "//backend/leave:leave_participants",
    ],
)

py_test(
    name = "leave_calendar_segments_test",
    srcs = ["leave_calendar_segments_test.py"],
    deps = [
        "//backend/leave:leave_calendar_segments",
    ],
)

py_test(
    name = "leave_policy_test",
    srcs = ["leave_policy_test.py"],
    deps = [
        "//backend/leave:leave_policy",
    ],
)

py_test(
    name = "leave_calendar_service_test",
    srcs = ["leave_calendar_service_test.py"],
    deps = [
        "//backend/leave:leave_calendar_service",
    ],
)

py_test(
    name = "leave_clock_test",
    srcs = ["leave_clock_test.py"],
    deps = [
        "//backend/leave:leave_clock",
    ],
)

py_test(
    name = "leave_calendar_controller_test",
    srcs = ["leave_calendar_controller_test.py"],
    deps = [
        "//backend/leave:leave_calendar_controller",
    ],
)

py_test(
    name = "leave_accrual_test",
    srcs = ["leave_accrual_test.py"],
    deps = [
        "//backend/leave:leave_accrual",
        "//backend/leave:leave_clock",
    ],
)

py_test(
    name = "leave_adjustment_service_test",
    srcs = ["leave_adjustment_service_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/leave:leave_adjustment_service",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "leave_admin_controller_test",
    srcs = ["leave_admin_controller_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/leave:leave_admin_controller",
        "@pypi//fastapi",
        "@pypi//httpx",
    ],
)

py_test(
    name = "leave_participants_test",
    srcs = ["leave_participants_test.py"],
    deps = [
        "//backend/leave:leave_participants",
    ],
)

py_test(
    name = "leave_engine_service_test",
    srcs = ["leave_engine_service_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/entity:entities",
        "//backend/leave:annual_allowance",
        "//backend/leave:leave_engine_service",
    ],
)

py_test(
    name = "leave_job_controller_test",
    srcs = ["leave_job_controller_test.py"],
    deps = [
        "//backend/leave:leave_job_controller",
    ],
)

py_test(
    name = "leave_workdays_test",
    srcs = ["leave_workdays_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/leave:leave_workdays",
    ],
)

py_test(
    name = "leave_balance_service_test",
    srcs = ["leave_balance_service_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/entity:entities",
        "//backend/leave:leave_balance_service",
    ],
)

py_test(
    name = "leave_balance_controller_test",
    srcs = ["leave_balance_controller_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/leave:leave_balance_controller",
    ],
)

py_test(
    name = "leave_request_service_test",
    srcs = ["leave_request_service_test.py"],
    deps = [
        "//backend/approval:approval_service",
        "//backend/common:approval_enums",
        "//backend/common:exceptions",
        "//backend/common:leave_enums",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/entity:entities",
        "//backend/leave:annual_allowance",
        "//backend/leave:leave_participants",
        "//backend/leave:leave_request_handler",
        "//backend/leave:leave_request_service",
        "@pypi//sqlalchemy",
    ],
)

py_test(
    name = "leave_request_controller_test",
    srcs = ["leave_request_controller_test.py"],
    deps = [
        "//backend/approval:approval_service",
        "//backend/common:api_endpoints",
        "//backend/common:exceptions",
        "//backend/common:fast_api_error_handler",
        "//backend/common:leave_enums",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/leave:leave_request_controller",
        "@pypi//fastapi",
        "@pypi//httpx",
    ],
)

py_test(
    name = "recipient_resolvers_test",
    srcs = ["recipient_resolvers_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/entity:entities",
        "//backend/leave:notifications",
        "//backend/notification_management:recipient_registry",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "notification_renderers_test",
    srcs = ["notification_renderers_test.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/entity:entities",
        "//backend/leave:notifications",
        "//backend/notification_management:recipient_registry",
        "//backend/notification_management:render_registry",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "leave_request_handler_test",
    srcs = ["leave_request_handler_test.py"],
    deps = [
        "//backend/common:approval_enums",
        "//backend/common:leave_enums",
        "//backend/entity:entities",
        "//backend/leave:leave_request_handler",
        "//backend/leave:leave_workdays",
    ],
)

py_test(
    name = "leave_request_flow_test",
    srcs = ["leave_request_flow_test.py"],
    env_inherit = ["DATABASE_URL"],
    deps = [
        "//backend/approval:approval_service",
        "//backend/common:approval_enums",
        "//backend/common:exceptions",
        "//backend/common:leave_enums",
        "//backend/common:mentorship_enums",
        "//backend/entity:entities",
        "//backend/leave:annual_allowance",
        "//backend/leave:leave_request_handler",
        "//backend/leave:leave_request_service",
        "//backend/leave:notifications",
        "//backend/repository:repositories",
        "//tests/backend_test/repository_test:base_repository_test_lib",
        "@pypi//sqlalchemy",
    ],
)

py_test(
    name = "leave_balances_flow_test",
    srcs = ["leave_balances_flow_test.py"],
    env_inherit = ["DATABASE_URL"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/common:mentorship_enums",
        "//backend/dto",
        "//backend/entity:entities",
        "//backend/leave:leave_engine_service",
        "//backend/leave:leave_participants",
        "//backend/repository:repositories",
        "//tests/backend_test/repository_test:base_repository_test_lib",
    ],
)

py_test(
    name = "annual_grant_service_test",
    srcs = ["annual_grant_service_test.py"],
    env_inherit = ["DATABASE_URL"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/common:mentorship_enums",
        "//backend/entity:entities",
        "//backend/leave:annual_grant_service",
        "//backend/leave:leave_participants",
        "//backend/repository:repositories",
        "//tests/backend_test/repository_test:base_repository_test_lib",
        "@pypi//sqlalchemy",
    ],
)
