load("@rules_python//python:defs.bzl", "py_library", "py_test")

py_library(
    name = "fake_redis",
    testonly = True,
    srcs = ["fake_redis.py"],
    visibility = ["//tests/backend_test:__subpackages__"],
)

py_test(
    name = "github_counting_test",
    srcs = ["github_counting_test.py"],
    deps = [
        "//backend/code_activity:github_counting",
        "//backend/common:github_client",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "github_events_test",
    srcs = ["github_events_test.py"],
    deps = [
        ":fake_redis",
        "//backend/code_activity:github_counting",
        "//backend/code_activity:github_events",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "github_sync_service_test",
    srcs = ["github_sync_service_test.py"],
    deps = [
        ":fake_redis",
        "//backend/code_activity:github_counting",
        "//backend/code_activity:github_events",
        "//backend/code_activity:github_sync_service",
        "//backend/common:github_client",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "github_sync_controller_test",
    srcs = ["github_sync_controller_test.py"],
    deps = [
        "//backend/code_activity:github_sync_controller",
    ],
)

py_test(
    name = "code_activity_service_test",
    srcs = ["code_activity_service_test.py"],
    deps = [
        ":fake_redis",
        "//backend/code_activity:code_activity_service",
        "//backend/code_activity:github_counting",
        "//backend/code_activity:github_events",
        "//backend/code_activity:github_sync_service",
        "//backend/repository:repositories",
    ],
)

py_test(
    name = "code_activity_controller_test",
    srcs = ["code_activity_controller_test.py"],
    deps = [
        "//backend/code_activity:code_activity_controller",
        "//backend/common:permissions",
    ],
)

py_test(
    name = "github_identity_service_test",
    srcs = ["github_identity_service_test.py"],
    deps = [
        "//backend/code_activity:github_identity_service",
    ],
)
