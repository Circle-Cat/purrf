load("@rules_python//python:defs.bzl", "py_library")

package(default_visibility = ["//visibility:public"])

py_library(
    name = "github_counting",
    srcs = ["github_counting.py"],
    deps = [
        "//backend/common:github_client",
        "//backend/repository:repositories",
        "@pypi//pydantic",
    ],
)
