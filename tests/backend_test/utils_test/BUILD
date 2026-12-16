load("@rules_python//python:defs.bzl", "py_library", "py_test")

py_library(
    name = "chat_fakes",
    testonly = True,
    srcs = ["chat_fakes.py"],
    deps = ["@pypi//google_api_core"],
)

py_test(
    name = "chat_message_events_test",
    srcs = ["chat_message_events_test.py"],
    deps = [
        ":chat_fakes",
        "//backend/common:constants",
        "//backend/utils:chat_message_store",
        "//backend/utils:date_time_util",
        "//backend/utils:google_chat_message_utils",
        "//backend/utils:microsoft_chat_message_util",
    ],
)

py_test(
    name = "chat_message_store_test",
    srcs = ["chat_message_store_test.py"],
    deps = [
        ":chat_fakes",
        "//backend/utils:chat_message_store",
        "@pypi//google_api_core",
    ],
)

py_test(
    name = "google_chat_message_utils_test",
    srcs = ["google_chat_message_utils_test.py"],
    deps = [
        "//backend/utils:google_chat_message_utils",
    ],
)

py_test(
    name = "date_time_util_test",
    srcs = ["date_time_util_test.py"],
    deps = [
        "//backend/utils:date_time_util",
    ],
)

py_test(
    name = "retry_utils_test",
    srcs = [
        "retry_utils_test.py",
    ],
    deps = [
        "//backend/utils:retry_utils",
        "@pypi//redis",
        "@pypi//tenacity",
    ],
)

py_test(
    name = "app_dependency_builder_test",
    srcs = ["app_dependency_builder_test.py"],
    deps = [
        "//backend/internal_activity_service:activity_query_cache",
        "//backend/utils:app_dependency_builder",
    ],
)

py_test(
    name = "fast_app_factory_test",
    srcs = ["fast_app_factory_test.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/notification_management:delivery_controller",
        "//backend/onboarding_guide:guide_progress_controller",
        "//backend/recruiting",
        "//backend/utils:fast_app_factory",
        "@pypi//httpx",
    ],
)

py_test(
    name = "microsoft_chat_message_util_test",
    srcs = ["microsoft_chat_message_util_test.py"],
    deps = [
        "//backend/utils:microsoft_chat_message_util",
    ],
)

py_test(
    name = "auth_middleware_test",
    srcs = ["auth_middleware_test.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:identity_type",
        "//backend/common:permissions",
        "//backend/training:content_host",
        "//backend/utils:auth_middleware",
        "@pypi//httpx",
        "@pypi//sqlalchemy",
        "@pypi//starlette",
    ],
)

py_test(
    name = "permission_decorators_test",
    srcs = ["permission_decorators_test.py"],
    deps = [
        "//backend/common:permissions",
        "//backend/utils:permission_decorators",
        "@pypi//httpx",
    ],
)
