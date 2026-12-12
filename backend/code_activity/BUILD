load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "github_counting",
    srcs = ["github_counting.py"],
    deps = [
        "//backend/common:activity_window",
        "//backend/common:github_client",
        "//backend/repository:repositories",
        "@pypi//pydantic",
    ],
)

py_library(
    name = "github_events",
    srcs = ["github_events.py"],
    deps = [
        ":github_counting",
        "//backend/repository:repositories",
    ],
)

py_library(
    name = "github_sync_service",
    srcs = ["github_sync_service.py"],
    deps = [
        ":github_counting",
        ":github_events",
        "//backend/common:activity_window",
        "@pypi//sqlalchemy",
    ],
)

py_library(
    name = "github_sync_controller",
    srcs = ["github_sync_controller.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:permissions",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
    ],
)

py_library(
    name = "code_activity_service",
    srcs = ["code_activity_service.py"],
    deps = [
        ":github_events",
        ":github_sync_service",
        "//backend/common:activity_window",
        "//backend/repository:repositories",
    ],
)

py_library(
    name = "code_activity_controller",
    srcs = ["code_activity_controller.py"],
    deps = [
        "//backend/common:api_endpoints",
        "//backend/common:fast_api_response_wrapper",
        "//backend/common:permissions",
        "//backend/utils:permission_decorators",
        "@pypi//fastapi",
        "@pypi//pydantic",
    ],
)

py_library(
    name = "github_identity_service",
    srcs = ["github_identity_service.py"],
)
