load("@rules_python//python:defs.bzl", "py_test")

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
    name = "github_sync_service_test",
    srcs = ["github_sync_service_test.py"],
    deps = [
        "//backend/code_activity:github_counting",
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
