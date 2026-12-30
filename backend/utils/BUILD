load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "chat_message_store",
    srcs = [
        "chat_message_store.py",
    ],
    deps = [
        "@pypi//google_api_core",
        "@pypi//google_cloud_storage",
    ],
)

py_library(
    name = "google_chat_message_utils",
    srcs = [
        "google_chat_message_utils.py",
    ],
    deps = [
        ":chat_message_store",
        "//backend/common:constants",
    ],
)

py_library(
    name = "date_time_util",
    srcs = [
        "date_time_util.py",
    ],
    deps = [
        "//backend/common:constants",
        "@pypi//python_dateutil",
    ],
)

py_library(
    name = "retry_utils",
    srcs = [
        "retry_utils.py",
    ],
    deps = [
        "@pypi//tenacity",
    ],
)

py_library(
    name = "microsoft_chat_message_util",
    srcs = [
        "microsoft_chat_message_util.py",
    ],
    deps = [
        ":chat_message_store",
        "//backend/common:activity_window",
        "//backend/common:constants",
    ],
)

py_library(
    name = "auth_middleware",
    srcs = [
        "auth_middleware.py",
    ],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:identity_type",
        "//backend/common:permissions",
        "//backend/training:content_host",
        "@pypi//fastapi",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "permission_decorators",
    srcs = [
        "permission_decorators.py",
    ],
    deps = [
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:identity_type",
        "//backend/common:permissions",
        "@pypi//starlette",
    ],
)

py_library(
    name = "fast_app_factory",
    srcs = [
        "fast_app_factory.py",
    ],
    deps = [
        ":auth_middleware",
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_error_handler",
        "//backend/communication",
        "//backend/leave:notifications",
        "//backend/mentorship",
        "//backend/notification_management:publish_on_commit",
        "//backend/recruiting",
        "//backend/user_identity:notification_renderers",
        "//backend/user_identity:user_recipient_resolvers",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "app_dependency_builder",
    srcs = [
        "app_dependency_builder.py",
    ],
    deps = [
        ":chat_message_store",
        ":date_time_util",
        ":fast_app_factory",
        ":google_chat_message_utils",
        ":microsoft_chat_message_util",
        ":retry_utils",
        "//backend/admin:block_controller",
        "//backend/admin:block_service",
        "//backend/admin:block_user_handler",
        "//backend/admin:permission_admin_controller",
        "//backend/admin:permission_admin_service",
        "//backend/admin:user_account_controller",
        "//backend/admin:user_account_service",
        "//backend/approval:approval_service",
        "//backend/authentication:authentication_controller",
        "//backend/authentication:authentication_service",
        "//backend/authentication:email_management_controller",
        "//backend/authentication:email_management_service",
        "//backend/code_activity:code_activity_controller",
        "//backend/code_activity:code_activity_service",
        "//backend/code_activity:github_identity_service",
        "//backend/code_activity:github_sync_controller",
        "//backend/code_activity:github_sync_service",
        "//backend/common:auth0_client",
        "//backend/common:database",
        "//backend/common:email_sending",
        "//backend/common:gerrit_client",
        "//backend/common:github_client",
        "//backend/common:gmail_client",
        "//backend/common:jira_client",
        "//backend/common:json_schema_validator",
        "//backend/common:launchdarkly_client",
        "//backend/common:logger",
        "//backend/common:matching_job_client",
        "//backend/common:microsoft_graph_service_client",
        "//backend/common:redis_client",
        "//backend/communication",
        "//backend/consumers:gerrit_processor_service",
        "//backend/consumers:google_chat_processor_service",
        "//backend/consumers:pubsub_push_controller",
        "//backend/consumers:pubsub_push_service",
        "//backend/historical_data:chat_weekly_counter",
        "//backend/historical_data:gerrit_sync_service",
        "//backend/historical_data:google_calendar_sync_service",
        "//backend/historical_data:google_chat_history_sync_service",
        "//backend/historical_data:historical_controller",
        "//backend/historical_data:jira_history_sync_service",
        "//backend/historical_data:jira_weekly_counter",
        "//backend/historical_data:linear_issues",
        "//backend/historical_data:linear_sync_controller",
        "//backend/historical_data:linear_sync_service",
        "//backend/historical_data:meeting_weekly_counter",
        "//backend/historical_data:microsoft_chat_history_sync_service",
        "//backend/historical_data:microsoft_member_sync_service",
        "//backend/internal_activity_service:activity_query_cache",
        "//backend/internal_activity_service:google_calendar_analytics_service",
        "//backend/internal_activity_service:google_chat_analytics_service",
        "//backend/internal_activity_service:internal_activity_controller",
        "//backend/internal_activity_service:ldap_service",
        "//backend/internal_activity_service:microsoft_chat_analytics_service",
        "//backend/internal_activity_service:microsoft_meeting_chat_topic_cache_service",
        "//backend/internal_activity_service:summary_service",
        "//backend/internal_activity_service:task_analytics_service",
        "//backend/leave:annual_allowance",
        "//backend/leave:annual_grant_service",
        "//backend/leave:employment_sync_service",
        "//backend/leave:leave_admin_controller",
        "//backend/leave:leave_balance_controller",
        "//backend/leave:leave_balance_service",
        "//backend/leave:leave_calendar_controller",
        "//backend/leave:leave_calendar_service",
        "//backend/leave:leave_engine_service",
        "//backend/leave:leave_job_controller",
        "//backend/leave:leave_participants",
        "//backend/leave:leave_request_controller",
        "//backend/leave:leave_request_handler",
        "//backend/leave:leave_request_service",
        "//backend/mentorship",
        "//backend/notification_management:chat_subscription_check_service",
        "//backend/notification_management:delivery_controller",
        "//backend/notification_management:delivery_service",
        "//backend/notification_management:google_chat_subscription_service",
        "//backend/notification_management:microsoft_chat_subscription_service",
        "//backend/notification_management:notification_controller",
        "//backend/notification_management:notification_event_email_service",
        "//backend/notification_management:notification_teams_service",
        "//backend/onboarding_guide:guide_progress_controller",
        "//backend/onboarding_guide:guide_progress_service",
        "//backend/ops",
        "//backend/profile",
        "//backend/recruiting",
        "//backend/repository:repositories",
        "//backend/service:google_service",
        "//backend/service:jira_search_service",
        "//backend/service:launchdarkly_service",
        "//backend/service:microsoft_service",
        "//backend/training:content_host",
        "//backend/training:training_admin_controller",
        "//backend/training:training_assignment_service",
        "//backend/training:training_content_controller",
        "//backend/training:training_content_service",
        "//backend/training:training_course_service",
        "//backend/training:training_package_service",
        "//backend/training:training_progress_service",
        "//backend/training:training_storage",
        "//backend/user_identity:internal_onboarding_training",
        "//backend/user_identity:user_identity_service",
        "@pypi//asyncpg",
    ],
)
