load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "constants",
    srcs = ["constants.py"],
)

py_library(
    name = "google_calendar_sync_service",
    srcs = [
        "google_calendar_sync_service.py",
    ],
    deps = [
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/dto",
        "//backend/utils:date_time_util",
    ],
)

py_library(
    name = "microsoft_member_sync_service",
    srcs = [
        "microsoft_member_sync_service.py",
    ],
    deps = [
        "//backend/common:constants",
    ],
)

py_library(
    name = "historical_controller",
    srcs = ["historical_controller.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:gerrit_collection",
        "//backend/common:identity_type",
        "//backend/common:permissions",
        "//backend/utils:date_time_util",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "google_chat_history_sync_service",
    srcs = [
        "google_chat_history_sync_service.py",
    ],
)

py_library(
    name = "gerrit_sync_service",
    srcs = [
        "gerrit_sync_service.py",
    ],
    deps = [
        "//backend/common:constants",
    ],
)

py_library(
    name = "microsoft_chat_history_sync_service",
    srcs = [
        "microsoft_chat_history_sync_service.py",
    ],
)

py_library(
    name = "jira_weekly_counter",
    srcs = ["jira_weekly_counter.py"],
    deps = [
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "meeting_weekly_counter",
    srcs = ["meeting_weekly_counter.py"],
    deps = [
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "chat_weekly_counter",
    srcs = ["chat_weekly_counter.py"],
    deps = [
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "jira_history_sync_service",
    srcs = [
        "jira_history_sync_service.py",
    ],
    deps = [
        "//backend/common:constants",
    ],
)

py_library(
    name = "linear_issues",
    srcs = ["linear_issues.py"],
    deps = [
        "//backend/common:linear_client",
        "//backend/internal_activity_service:pipeline_results",
    ],
)

py_library(
    name = "linear_sync_service",
    srcs = ["linear_sync_service.py"],
    deps = [
        ":linear_issues",
        "//backend/common:activity_window",
        "//backend/common:linear_client",
        "//backend/repository:repositories",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "linear_sync_controller",
    srcs = ["linear_sync_controller.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:permissions",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)
