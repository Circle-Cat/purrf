load("@rules_python//python:defs.bzl", "py_test")

py_test(
    name = "github_identity_backfill_test",
    srcs = ["github_identity_backfill_test.py"],
    deps = [
        "//backend/common:github_client",
        "//tools:github_identity_backfill_lib",
    ],
)
