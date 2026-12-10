load("@rules_python//python:defs.bzl", "py_test")

py_test(
    name = "google_calendar_sync_service_test",
    srcs = ["google_calendar_sync_service_test.py"],
    deps = [
        "//backend/historical_data:google_calendar_sync_service",
    ],
)

py_test(
    name = "historical_controller_test",
    srcs = ["historical_controller_test.py"],
    deps = [
        "//backend/common:environment_constants",
        "//backend/common:permissions",
        "//backend/dto",
        "//backend/historical_data:historical_controller",
        "@pypi//httpx",
    ],
)

py_test(
    name = "google_chat_history_sync_service_test",
    srcs = ["google_chat_history_sync_service_test.py"],
    deps = [
        "//backend/historical_data:google_chat_history_sync_service",
    ],
)

py_test(
    name = "gerrit_sync_service_test",
    srcs = ["gerrit_sync_service_test.py"],
    deps = [
        "//backend/historical_data:gerrit_sync_service",
        "@pypi//redis",
    ],
)

py_test(
    name = "microsoft_chat_history_sync_service_test",
    srcs = ["microsoft_chat_history_sync_service_test.py"],
    deps = [
        "//backend/historical_data:microsoft_chat_history_sync_service",
    ],
)

py_test(
    name = "microsoft_member_sync_service_test",
    srcs = ["microsoft_member_sync_service_test.py"],
    deps = [
        "//backend/common:constants",
        "//backend/historical_data:microsoft_member_sync_service",
    ],
)

py_test(
    name = "jira_weekly_counter_test",
    srcs = ["jira_weekly_counter_test.py"],
    deps = [
        "//backend/common:constants",
        "//backend/historical_data:jira_weekly_counter",
        "//backend/repository:repositories",
        "//backend/utils:date_time_util",
        "//tests/backend_test/code_activity_test:fake_redis",
    ],
)

py_test(
    name = "chat_weekly_counter_test",
    srcs = ["chat_weekly_counter_test.py"],
    deps = [
        "//backend/common:constants",
        "//backend/historical_data:chat_weekly_counter",
        "//backend/repository:repositories",
        "//tests/backend_test/code_activity_test:fake_redis",
    ],
)

py_test(
    name = "meeting_weekly_counter_test",
    srcs = ["meeting_weekly_counter_test.py"],
    deps = [
        "//backend/common:constants",
        "//backend/historical_data:meeting_weekly_counter",
        "//backend/repository:repositories",
        "//tests/backend_test/code_activity_test:fake_redis",
    ],
)

py_test(
    name = "jira_history_sync_service_test",
    srcs = ["jira_history_sync_service_test.py"],
    deps = [
        "//backend/historical_data:jira_history_sync_service",
    ],
)

py_test(
    name = "linear_sync_service_test",
    srcs = ["linear_sync_service_test.py"],
    deps = [
        "//backend/common:linear_client",
        "//backend/historical_data:linear_issues",
        "//backend/historical_data:linear_sync_service",
        "//backend/repository:repositories",
        "//tests/backend_test/code_activity_test:fake_redis",
    ],
)

py_test(
    name = "linear_sync_controller_test",
    srcs = ["linear_sync_controller_test.py"],
    deps = [
        "//backend/common:permissions",
        "//backend/historical_data:linear_sync_controller",
    ],
)

py_test(
    name = "linear_issues_test",
    srcs = ["linear_issues_test.py"],
    deps = [
        "//backend/common:exceptions",
        "//backend/common:linear_client",
        "//backend/historical_data:linear_issues",
        "//tests/backend_test/code_activity_test:fake_redis",
    ],
)
