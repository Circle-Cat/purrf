load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "internal_activity_controller",
    srcs = ["internal_activity_controller.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:constants",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:identity_type",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/utils:date_time_util",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "google_chat_analytics_service",
    srcs = ["google_chat_analytics_service.py"],
    deps = [
        ":activity_query_cache",
        ":pipeline_results",
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/repository:repositories",
    ],
)

py_library(
    name = "microsoft_meeting_chat_topic_cache_service",
    srcs = ["microsoft_meeting_chat_topic_cache_service.py"],
    deps = [
        "//backend/common:constants",
        "//backend/common:environment_constants",
    ],
)

py_library(
    name = "google_calendar_analytics_service",
    srcs = [
        "google_calendar_analytics_service.py",
    ],
    deps = [
        ":activity_query_cache",
        ":pipeline_results",
        "//backend/common:activity_window",
        "//backend/common:constants",
    ],
)

py_library(
    name = "ldap_service",
    srcs = [
        "ldap_service.py",
    ],
    deps = [
        ":pipeline_results",
        "//backend/common:constants",
    ],
)

py_library(
    name = "microsoft_chat_analytics_service",
    srcs = [
        "microsoft_chat_analytics_service.py",
    ],
    deps = [
        ":activity_query_cache",
        ":pipeline_results",
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/repository:repositories",
    ],
)

py_library(
    name = "task_analytics_service",
    srcs = [
        "task_analytics_service.py",
    ],
    deps = [
        ":activity_query_cache",
        ":pipeline_results",
        "//backend/common:activity_window",
        "//backend/common:constants",
        "//backend/common:linear_client",
        "//backend/repository:repositories",
    ],
)

py_library(
    name = "summary_service",
    srcs = [
        "summary_service.py",
    ],
    deps = [
        ":activity_query_cache",
        "//backend/common:constants",
        "//backend/dto",
    ],
)

py_library(
    name = "activity_query_cache",
    srcs = ["activity_query_cache.py"],
)

py_library(
    name = "pipeline_results",
    srcs = ["pipeline_results.py"],
    deps = [
        "//backend/common:exceptions",
    ],
)
