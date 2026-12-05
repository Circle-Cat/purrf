load("@rules_python//python:defs.bzl", "py_test")

py_test(
    name = "activity_window_test",
    srcs = ["activity_window_test.py"],
    deps = [
        "//backend/common:activity_window",
    ],
)

py_test(
    name = "constants_test",
    srcs = ["constants_test.py"],
    deps = [
        "//backend/common:constants",
    ],
)

py_test(
    name = "logger_test",
    srcs = ["logger_test.py"],
    deps = [
        "//backend/common:logger",
    ],
)

py_test(
    name = "environment_constants_test",
    srcs = ["environment_constants_test.py"],
    deps = [
        "//backend/common:environment_constants",
    ],
)

py_test(
    name = "permissions_test",
    srcs = ["permissions_test.py"],
    deps = [
        "//backend/common:permissions",
    ],
)

py_test(
    name = "communication_enums_test",
    srcs = ["communication_enums_test.py"],
    deps = [
        "//backend/common:communication_enums",
    ],
)

py_test(
    name = "permission_descriptions_test",
    srcs = ["permission_descriptions_test.py"],
    deps = [
        "//backend/common:permission_descriptions",
        "//backend/common:permissions",
    ],
)

py_test(
    name = "recruiting_enums_test",
    srcs = ["recruiting_enums_test.py"],
    deps = [
        "//backend/common:permissions",
        "//backend/common:recruiting_enums",
    ],
)

py_test(
    name = "auth0_client_test",
    srcs = ["auth0_client_test.py"],
    deps = [
        "//backend/common:auth0_client",
        "//backend/common:exceptions",
        "@pypi//pyjwt",
    ],
)

py_test(
    name = "google_client_test",
    srcs = ["google_client_test.py"],
    deps = [
        "//backend/common:google_client",
    ],
)

py_test(
    name = "email_sending_test",
    srcs = ["email_sending_test.py"],
    deps = ["//backend/common:email_sending"],
)

py_test(
    name = "gmail_client_test",
    srcs = ["gmail_client_test.py"],
    deps = [
        "//backend/common:email_sending",
        "//backend/common:exceptions",
        "//backend/common:gmail_client",
        "@pypi//google_api_python_client",
        "@pypi//google_auth",
    ],
)

py_test(
    name = "redis_client_test",
    srcs = ["redis_client_test.py"],
    deps = [
        "//backend/common:redis_client",
    ],
)

py_test(
    name = "fast_api_error_handler_test",
    srcs = ["fast_api_error_handler_test.py"],
    deps = [
        "//backend/common:exceptions",
        "//backend/common:fast_api_error_handler",
        "@pypi//fastapi",
        "@pypi//httpx",
    ],
)

py_test(
    name = "fast_api_response_wrapper_test",
    srcs = ["fast_api_response_wrapper_test.py"],
    deps = [
        "//backend/common:fast_api_response_wrapper",
        "//backend/dto",
        "@pypi//fastapi",
        "@pypi//httpx",
    ],
)

py_test(
    name = "gerrit_client_test",
    srcs = ["gerrit_client_test.py"],
    deps = [
        "//backend/common:gerrit_client",
    ],
)

py_test(
    name = "linear_client_test",
    srcs = ["linear_client_test.py"],
    deps = [
        "//backend/common:linear_client",
        "@pypi//requests",
    ],
)

py_test(
    name = "github_client_test",
    srcs = ["github_client_test.py"],
    deps = [
        "//backend/common:github_client",
        "@pypi//cryptography",
        "@pypi//pyjwt",
        "@pypi//requests",
    ],
)

py_test(
    name = "jira_client_test",
    srcs = ["jira_client_test.py"],
    deps = [
        "//backend/common:jira_client",
    ],
)

py_test(
    name = "validation_test",
    srcs = ["validation_test.py"],
    deps = [
        "//backend/common:validation",
    ],
)

py_test(
    name = "json_schema_validator_test",
    srcs = ["json_schema_validator_test.py"],
    deps = [
        "//backend/common:json_schema_validator",
    ],
)

py_test(
    name = "launchdarkly_client_test",
    srcs = ["launchdarkly_client_test.py"],
    deps = [
        "//backend/common:launchdarkly_client",
    ],
)

py_test(
    name = "microsoft_graph_service_client_test",
    srcs = ["microsoft_graph_service_client_test.py"],
    deps = [
        "//backend/common:microsoft_graph_service_client",
    ],
)

py_test(
    name = "database_test",
    srcs = ["database_test.py"],
    deps = [
        "//backend/common:database",
    ],
)

py_test(
    name = "name_utils_test",
    srcs = ["name_utils_test.py"],
    deps = [
        "//backend/common:name_utils",
    ],
)

py_test(
    name = "trusted_connections_test",
    srcs = ["trusted_connections_test.py"],
    deps = [
        "//backend/common:trusted_connections",
    ],
)

py_test(
    name = "identity_type_test",
    srcs = ["identity_type_test.py"],
    deps = [
        "//backend/common:identity_type",
    ],
)

py_test(
    name = "training_links_test",
    srcs = ["training_links_test.py"],
    deps = ["//backend/common:training_links"],
)

py_test(
    name = "wall_clock_test",
    srcs = ["wall_clock_test.py"],
    deps = [
        "//backend/common:wall_clock",
    ],
)

py_test(
    name = "matching_job_client_test",
    srcs = ["matching_job_client_test.py"],
    deps = [
        "//backend/common:matching_job_client",
    ],
)

py_test(
    name = "mentorship_email_enums_test",
    srcs = ["mentorship_email_enums_test.py"],
    deps = ["//backend/common:mentorship_email_enums"],
)

py_test(
    name = "kit_html_checks_test",
    srcs = ["kit_html_checks_test.py"],
    deps = ["//backend/common:kit_html_checks"],
)

py_test(
    name = "kit_client_test",
    srcs = ["kit_client_test.py"],
    deps = ["//backend/common:kit_client"],
)

py_test(
    name = "html_text_test",
    srcs = ["html_text_test.py"],
    deps = [
        "//backend/common:html_text",
    ],
)

py_test(
    name = "linkedin_url_test",
    srcs = ["linkedin_url_test.py"],
    deps = [
        "//backend/common:linkedin_url",
    ],
)

py_test(
    name = "gerrit_collection_test",
    srcs = ["gerrit_collection_test.py"],
    deps = [
        "//backend/common:environment_constants",
        "//backend/common:gerrit_collection",
    ],
)
