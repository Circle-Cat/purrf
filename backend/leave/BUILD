load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "employment_profile",
    srcs = ["employment_profile.py"],
    deps = ["//backend/common:leave_enums"],
)

py_library(
    name = "coverage_report",
    srcs = ["coverage_report.py"],
    deps = [
        ":employment_profile",
        "//backend/common:leave_enums",
    ],
)

py_library(
    name = "annual_grant_service",
    srcs = ["annual_grant_service.py"],
    deps = [
        ":annual_allowance",
        ":leave_clock",
        "//backend/common:leave_enums",
        "//backend/entity:entities",
    ],
)

py_library(
    name = "employment_sync_service",
    srcs = ["employment_sync_service.py"],
    deps = [
        ":coverage_report",
        ":employment_profile",
        ":leave_clock",
        ":leave_participants",
        "//backend/common:constants",
        "//backend/common:leave_enums",
        "//backend/common:permissions",
        "//backend/entity:entities",
        "//backend/repository:repositories",
    ],
)

py_library(
    name = "leave_calendar_segments",
    srcs = ["leave_calendar_segments.py"],
    deps = [
        "//backend/common:leave_enums",
        "//backend/dto",
        "//backend/entity:entities",
    ],
)

py_library(
    name = "leave_policy",
    srcs = ["leave_policy.py"],
    deps = [
        ":employment_profile",
        "//backend/common:leave_enums",
        "//backend/dto",
    ],
)

py_library(
    name = "leave_calendar_service",
    srcs = ["leave_calendar_service.py"],
    deps = [
        ":leave_calendar_segments",
        ":leave_clock",
        ":leave_policy",
        "//backend/common:leave_enums",
        "//backend/dto",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_clock",
    srcs = ["leave_clock.py"],
    deps = [
        ":leave_policy",
        "//backend/common:leave_enums",
    ],
)

py_library(
    name = "leave_calendar_controller",
    srcs = ["leave_calendar_controller.py"],
    deps = [
        ":leave_calendar_service",
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:leave_enums",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "leave_accrual",
    srcs = ["leave_accrual.py"],
)

py_library(
    name = "leave_adjustment_service",
    srcs = ["leave_adjustment_service.py"],
    deps = [
        ":leave_accrual",
        ":leave_clock",
        ":leave_policy",
        "//backend/common:leave_enums",
        "//backend/dto",
        "//backend/entity:entities",
        "//backend/notification_management:event_recorder",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_admin_controller",
    srcs = ["leave_admin_controller.py"],
    deps = [
        ":leave_adjustment_service",
        ":leave_engine_service",
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:leave_enums",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "leave_participants",
    srcs = ["leave_participants.py"],
    deps = [
        "//backend/common:constants",
        "//backend/common:name_utils",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_engine_service",
    srcs = ["leave_engine_service.py"],
    deps = [
        ":annual_allowance",
        ":employment_profile",
        ":leave_accrual",
        ":leave_clock",
        ":leave_participants",
        ":leave_policy",
        "//backend/common:leave_enums",
        "//backend/common:name_utils",
        "//backend/entity:entities",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_job_controller",
    srcs = ["leave_job_controller.py"],
    deps = [
        ":leave_engine_service",
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:permissions",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "leave_workdays",
    srcs = ["leave_workdays.py"],
    deps = [
        ":leave_policy",
        "//backend/common:leave_enums",
    ],
)

py_library(
    name = "annual_allowance",
    srcs = ["annual_allowance.py"],
    deps = [
        ":leave_policy",
        ":leave_workdays",
        "//backend/common:leave_enums",
        "//backend/entity:entities",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_request_service",
    srcs = ["leave_request_service.py"],
    deps = [
        ":employment_profile",
        ":leave_clock",
        ":leave_participants",
        ":leave_policy",
        ":leave_workdays",
        "//backend/common:constants",
        "//backend/common:exceptions",
        "//backend/common:leave_enums",
        "//backend/common:name_utils",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/entity:entities",
        "//backend/notification_management:event_recorder",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_request_handler",
    srcs = ["leave_request_handler.py"],
    deps = [
        ":leave_clock",
        ":leave_request_service",
        ":leave_workdays",
        "//backend/approval:approval_handler",
        "//backend/common:approval_enums",
        "//backend/common:leave_enums",
        "//backend/common:name_utils",
    ],
)

py_library(
    name = "notifications",
    srcs = [
        "notification_email_copy.py",
        "notification_renderers.py",
        "recipient_resolvers.py",
    ],
    deps = [
        ":leave_workdays",
        "//backend/common:approval_enums",
        "//backend/common:leave_enums",
        "//backend/common:name_utils",
        "//backend/entity:entities",
        "//backend/notification_management:recipient_registry",
        "//backend/notification_management:render_registry",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_request_controller",
    srcs = ["leave_request_controller.py"],
    deps = [
        ":leave_request_service",
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "leave_balance_service",
    srcs = ["leave_balance_service.py"],
    deps = [
        ":leave_participants",
        "//backend/common:leave_enums",
        "//backend/common:name_utils",
        "//backend/dto",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "leave_balance_controller",
    srcs = ["leave_balance_controller.py"],
    deps = [
        ":leave_balance_service",
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/dto",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)
