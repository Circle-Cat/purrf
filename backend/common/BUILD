load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "environment_constants",
    srcs = ["environment_constants.py"],
)

py_library(
    name = "constants",
    srcs = ["constants.py"],
)

py_library(
    name = "gerrit_collection",
    srcs = ["gerrit_collection.py"],
    deps = [
        ":environment_constants",
    ],
)

py_library(
    name = "activity_window",
    srcs = ["activity_window.py"],
)

py_library(
    name = "exceptions",
    srcs = ["exceptions.py"],
)

py_library(
    name = "permissions",
    srcs = ["permissions.py"],
)

py_library(
    name = "permission_descriptions",
    srcs = ["permission_descriptions.py"],
    deps = [
        ":permissions",
    ],
)

py_library(
    name = "auth0_client",
    srcs = ["auth0_client.py"],
    deps = [
        ":environment_constants",
        ":exceptions",
        "@pypi//pyjwt",
        "@pypi//requests",
    ],
)

py_library(
    name = "logger",
    srcs = ["logger.py"],
    deps = [
        ":environment_constants",
        "@pypi//python_json_logger",
    ],
)

py_library(
    name = "google_client",
    srcs = [
        "google_client.py",
    ],
    deps = [
        ":constants",
        ":environment_constants",
        "@pypi//google_api_python_client",
        "@pypi//google_apps_meet",
        "@pypi//google_auth_oauthlib",
        "@pypi//google_cloud_pubsub",
        "@pypi//grpcio",
        "@pypi//tenacity",
    ],
)

py_library(
    name = "linkedin_url",
    srcs = ["linkedin_url.py"],
)

py_library(
    name = "html_text",
    srcs = ["html_text.py"],
)

py_library(
    name = "email_sending",
    srcs = ["email_sending.py"],
    deps = [":environment_constants"],
)

py_library(
    name = "gmail_client",
    srcs = ["gmail_client.py"],
    deps = [
        ":email_sending",
        ":environment_constants",
        ":exceptions",
        ":html_text",
        "@pypi//google_api_python_client",
        "@pypi//google_auth",
    ],
)

py_library(
    name = "redis_client",
    srcs = ["redis_client.py"],
    deps = [
        ":constants",
        ":environment_constants",
        "@pypi//redis",
        "@pypi//tenacity",
    ],
)

py_library(
    name = "fast_api_response_wrapper",
    srcs = [
        "fast_api_response_wrapper.py",
    ],
    deps = [
        "@pypi//fastapi",
    ],
)

py_library(
    name = "fast_api_error_handler",
    srcs = [
        "fast_api_error_handler.py",
    ],
    deps = [
        ":exceptions",
        ":fast_api_response_wrapper",
        ":logger",
    ],
)

py_library(
    name = "gerrit_client",
    srcs = [
        "gerrit_client.py",
    ],
    deps = [
        ":environment_constants",
        "@pypi//requests",
    ],
)

py_library(
    name = "github_client",
    srcs = [
        "github_client.py",
    ],
    deps = [
        ":environment_constants",
        "@pypi//pyjwt",
        "@pypi//requests",
    ],
)

py_library(
    name = "linear_client",
    srcs = [
        "linear_client.py",
    ],
    deps = [
        ":environment_constants",
        "@pypi//requests",
    ],
)

py_library(
    name = "jira_client",
    srcs = [
        "jira_client.py",
    ],
    deps = [
        ":environment_constants",
        "@pypi//jira",
        "@pypi//tenacity",
    ],
)

py_library(
    name = "validation",
    srcs = ["validation.py"],
    data = [
        "//backend/schemas",
    ],
    deps = [
        ":logger",
        "@pypi//jsonschema",
    ],
)

py_library(
    name = "json_schema_validator",
    srcs = ["json_schema_validator.py"],
    data = [
        "//backend/schemas",
    ],
    deps = [
        "@pypi//jsonschema",
    ],
)

py_library(
    name = "microsoft_graph_service_client",
    srcs = [
        "microsoft_graph_service_client.py",
    ],
    deps = [
        ":constants",
        "@pypi//azure_identity",
        "@pypi//msgraph_sdk",
    ],
)

py_library(
    name = "base",
    srcs = ["base.py"],
    deps = [
        ":environment_constants",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "database",
    srcs = ["database.py"],
    deps = [
        "base",
        ":environment_constants",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "kit_html_checks",
    srcs = ["kit_html_checks.py"],
)

py_library(
    name = "mentorship_email_enums",
    srcs = ["mentorship_email_enums.py"],
)

py_library(
    name = "mentorship_enums",
    srcs = ["mentorship_enums.py"],
)

py_library(
    name = "recruiting_enums",
    srcs = ["recruiting_enums.py"],
)

py_library(
    name = "user_enums",
    srcs = ["user_enums.py"],
)

py_library(
    name = "approval_enums",
    srcs = ["approval_enums.py"],
)

py_library(
    name = "monitor_events",
    srcs = ["monitor_events.py"],
)

py_library(
    name = "communication_enums",
    srcs = ["communication_enums.py"],
)

py_library(
    name = "inbox_enums",
    srcs = ["inbox_enums.py"],
)

py_library(
    name = "leave_enums",
    srcs = ["leave_enums.py"],
)

py_library(
    name = "onboarding_guide_enums",
    srcs = ["onboarding_guide_enums.py"],
)

py_library(
    name = "identity_type",
    srcs = [
        "identity_type.py",
    ],
)

py_library(
    name = "api_endpoints",
    srcs = ["api_endpoints.py"],
)

py_library(
    name = "name_utils",
    srcs = ["name_utils.py"],
)

py_library(
    name = "wall_clock",
    srcs = ["wall_clock.py"],
)

py_library(
    name = "launchdarkly_client",
    srcs = ["launchdarkly_client.py"],
    deps = [
        ":environment_constants",
        "//backend/dto",
        "@pypi//launchdarkly_server_sdk",
    ],
)

py_library(
    name = "trusted_connections",
    srcs = ["trusted_connections.py"],
)

py_library(
    name = "training_links",
    srcs = ["training_links.py"],
    visibility = ["//visibility:public"],
    deps = [
        ":environment_constants",
        ":mentorship_enums",
    ],
)

py_library(
    name = "mentorship_survey_codes",
    srcs = ["mentorship_survey_codes.py"],
)

py_library(
    name = "matching_job_client",
    srcs = ["matching_job_client.py"],
    deps = [
        "@pypi//google_auth",
        "@pypi//requests",
    ],
)

py_library(
    name = "kit_client",
    srcs = ["kit_client.py"],
    deps = [
        ":environment_constants",
        ":exceptions",
        "@pypi//requests",
    ],
)
