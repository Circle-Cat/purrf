from unittest import TestCase, main
from unittest.mock import patch
from http import HTTPStatus
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator, model_validator

from backend.common.exceptions import (
    ActivityDataUnavailableError,
    ConflictError,
    NotFoundError,
    RateLimitedError,
)
from backend.common.fast_api_error_handler import register_exception_handlers

# Constant definitions
VALUE_ERROR_MSG = "Invalid input"
PERMISSION_ERROR_MSG = (
    "This feature is not yet available. Only internal users can access this feature."
)
CONFLICT_ERROR_MSG = "Email already verified by another account"
RATE_LIMITED_ERROR_MSG = "Too many OTP attempts; try again later"
RUNTIME_ERROR_MSG = "Service unavailable"
UNEXPECTED_ERROR_MSG = "Unexpected fatal error"
GENERIC_SERVER_ERROR_MSG = "Internal Server Error. Please contact support."
ERROR_KEY = "message"


class TestFastAPIExceptionHandler(TestCase):
    def setUp(self):
        # Create a FastAPI instance
        self.app = FastAPI()

        # Register global exception handlers
        register_exception_handlers(self.app)

        # Initialize TestClient (ignore server exceptions so we can inspect API responses)
        self.client = TestClient(self.app, raise_server_exceptions=False)

        # Patch the logger used in the exception handler
        self.logger_patcher = patch("backend.common.fast_api_error_handler.logger")
        self.mock_logger = self.logger_patcher.start()

    def tearDown(self):
        self.logger_patcher.stop()

    def test_handle_value_error(self):
        """400 Client Error (ValueError): the raw error message should be shown and logged as warning."""
        route = "/api/test/value_error"

        @self.app.get(route)
        def trigger_error():
            raise ValueError(VALUE_ERROR_MSG)

        response = self.client.get(route)

        # Status should be 400 Bad Request
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)

        # Response should contain the original error message
        self.assertEqual(response.json().get(ERROR_KEY), VALUE_ERROR_MSG)

        # Logger should use warning instead of error
        self.mock_logger.warning.assert_called_once()
        self.mock_logger.error.assert_not_called()

        # Platform extraction check: route is /api/test/value_error -> platform = "test"
        args, _ = self.mock_logger.warning.call_args
        self.assertIn("test", args)

    def test_handle_request_validation_error(self):
        """400 Validation Error: should return a formatted validation message."""
        route = "/api/test/validation"

        class Item(BaseModel):
            price: int

        @self.app.post(route)
        def trigger_validation(item: Item):
            return item

        # Trigger validation error (string instead of int)
        response = self.client.post(route, json={"price": "not_an_int"})

        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)

        data = response.json()

        # Should return formatted validation message
        self.assertTrue(data.get(ERROR_KEY).startswith("Validation Error"))
        self.assertIn("price", data.get(ERROR_KEY))

        # Should log as warning
        self.mock_logger.warning.assert_called_once()

    def test_a_field_validators_own_message_is_shown_as_is(self):
        route = "/api/test/field_validator"

        class Item(BaseModel):
            name: str

            @field_validator("name")
            @classmethod
            def not_blank(cls, value):
                if not value.strip():
                    raise ValueError("Name cannot be blank.")
                return value

        @self.app.post(route)
        def trigger_validation(item: Item):
            return item

        response = self.client.post(route, json={"name": "  "})

        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(response.json().get(ERROR_KEY), "Name cannot be blank.")

    def test_a_model_validators_own_message_is_shown_as_is(self):
        route = "/api/test/model_validator"

        class Span(BaseModel):
            start: int
            end: int

            @model_validator(mode="after")
            def ordered(self):
                if self.end < self.start:
                    raise ValueError("End cannot be before start.")
                return self

        @self.app.post(route)
        def trigger_validation(span: Span):
            return span

        response = self.client.post(route, json={"start": 5, "end": 1})

        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(response.json().get(ERROR_KEY), "End cannot be before start.")

    def test_handle_permission_error(self):
        """403 Forbidden: the raw error message should be shown and logged as warning."""
        route = "/api/test/permission_error"

        @self.app.get(route)
        def trigger_error():
            raise PermissionError(PERMISSION_ERROR_MSG)

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(response.json().get(ERROR_KEY), PERMISSION_ERROR_MSG)
        self.mock_logger.warning.assert_called_once()
        self.mock_logger.error.assert_not_called()

    def test_handle_conflict_error(self):
        """409 Conflict: the raw error message should be shown and logged as warning."""
        route = "/api/auth/conflict"

        @self.app.get(route)
        def trigger_error():
            raise ConflictError(CONFLICT_ERROR_MSG)

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(response.json().get(ERROR_KEY), CONFLICT_ERROR_MSG)
        self.mock_logger.warning.assert_called_once()
        self.mock_logger.error.assert_not_called()

    def test_handle_not_found_error(self):
        """404 Not Found: the raw error message should be shown and logged as warning."""
        route = "/api/mentorship/not_found"

        @self.app.get(route)
        def trigger_error():
            raise NotFoundError("User 42 does not exist.")

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
        self.assertEqual(response.json().get(ERROR_KEY), "User 42 does not exist.")
        self.mock_logger.warning.assert_called_once()
        self.mock_logger.error.assert_not_called()

    def test_a_conflict_with_a_code_carries_it_in_data(self):
        """The message is prose for a person; the code is what a page branches on."""
        route = "/api/training/conflict_code"

        @self.app.get(route)
        def trigger_error():
            raise ConflictError(CONFLICT_ERROR_MSG, code="some_conflict")

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(response.json().get(ERROR_KEY), CONFLICT_ERROR_MSG)
        self.assertEqual(response.json().get("data"), {"code": "some_conflict"})

    def test_a_conflict_without_a_code_carries_no_data(self):
        route = "/api/auth/conflict_no_code"

        @self.app.get(route)
        def trigger_error():
            raise ConflictError(CONFLICT_ERROR_MSG)

        response = self.client.get(route)

        self.assertIsNone(response.json().get("data"))

    def test_handle_rate_limited_error(self):
        """429 Too Many Requests: the raw error message should be shown and logged as warning."""
        route = "/api/auth/rate_limited"

        @self.app.get(route)
        def trigger_error():
            raise RateLimitedError(RATE_LIMITED_ERROR_MSG)

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.TOO_MANY_REQUESTS)
        self.assertEqual(response.json().get(ERROR_KEY), RATE_LIMITED_ERROR_MSG)
        self.mock_logger.warning.assert_called_once()
        self.mock_logger.error.assert_not_called()

    def test_handle_runtime_error(self):
        """503 Service Unavailable: error message should be masked; log should be error level."""
        route = "/api/chat/pull"

        @self.app.get(route)
        def trigger_error():
            raise RuntimeError(RUNTIME_ERROR_MSG)

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.SERVICE_UNAVAILABLE)

        # Server errors must not expose real details to the client
        self.assertEqual(response.json().get(ERROR_KEY), GENERIC_SERVER_ERROR_MSG)

        # Logger must use error level
        self.mock_logger.error.assert_called_once()
        args, kwargs = self.mock_logger.error.call_args

        # Log should include real platform and real error message
        self.assertIn("chat", args)
        self.assertIn(RUNTIME_ERROR_MSG, args)

        # Stack trace must be included for server errors
        self.assertTrue(kwargs.get("exc_info"))

    def test_handle_unexpected_error(self):
        """500 Internal Server Error: message should be masked; log should contain real details."""
        route = "/api/jira/search"

        @self.app.get(route)
        def trigger_error():
            raise Exception(UNEXPECTED_ERROR_MSG)

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.INTERNAL_SERVER_ERROR)

        # Client should see masked error
        self.assertEqual(response.json().get(ERROR_KEY), GENERIC_SERVER_ERROR_MSG)

        # Log real details
        self.mock_logger.error.assert_called_once()
        args, _ = self.mock_logger.error.call_args

        self.assertIn("jira", args)
        self.assertIn(UNEXPECTED_ERROR_MSG, args)

    def test_platform_extraction_root(self):
        """If the path has no second segment, platform should default to 'unknown'."""
        route = "/unknown_route"

        @self.app.get(route)
        def trigger_error():
            raise ValueError("Test")

        self.client.get(route)

        args, _ = self.mock_logger.warning.call_args

        # Platform should be "unknown"
        self.assertIn("unknown", args)

    def test_handle_activity_data_unavailable(self):
        """503 with a message the page can show; the detail is only logged."""
        route = "/api/summary"

        @self.app.get(route)
        def trigger_error():
            raise ActivityDataUnavailableError("pipeline returned 2 of 3")

        response = self.client.get(route)

        self.assertEqual(response.status_code, HTTPStatus.SERVICE_UNAVAILABLE)
        self.assertEqual(
            response.json().get(ERROR_KEY),
            "Activity data is temporarily unavailable.",
        )
        self.mock_logger.error.assert_called_once()
        args, _ = self.mock_logger.error.call_args
        self.assertIn("pipeline returned 2 of 3", args)


class TestClientErrorsEndAtTheHandler(TestCase):
    """A refusal answered with a 4xx must not reach the server as an exception.

    Starlette re-raises whatever its outermost middleware handled, and uvicorn
    logs that as an ERROR with a stack trace. A TestClient that raises server
    exceptions sees exactly what uvicorn would.
    """

    def setUp(self):
        self.app = FastAPI()
        register_exception_handlers(self.app)
        self.client = TestClient(self.app)
        self.logger_patcher = patch("backend.common.fast_api_error_handler.logger")
        self.logger_patcher.start()

    def tearDown(self):
        self.logger_patcher.stop()

    def test_client_errors_are_not_reraised(self):
        cases = [
            (ValueError("bad"), HTTPStatus.BAD_REQUEST),
            (PermissionError("no"), HTTPStatus.FORBIDDEN),
            (NotFoundError("gone"), HTTPStatus.NOT_FOUND),
            (ConflictError("stale"), HTTPStatus.CONFLICT),
            (RateLimitedError("slow down"), HTTPStatus.TOO_MANY_REQUESTS),
        ]
        for index, (exc, status) in enumerate(cases):
            route = f"/api/test/{index}"

            @self.app.get(route)
            def trigger_error(exc=exc):
                raise exc

            with self.subTest(type(exc).__name__):
                response = self.client.get(route)
                self.assertEqual(response.status_code, status)

    def test_validation_error_is_not_reraised(self):
        route = "/api/test/validation"

        class Item(BaseModel):
            price: int

        @self.app.post(route)
        def trigger_validation(item: Item):
            return item

        response = self.client.post(route, json={"price": "x"})

        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)

    def test_unexpected_error_still_reaches_the_server(self):
        route = "/api/test/boom"

        @self.app.get(route)
        def trigger_error():
            raise Exception(UNEXPECTED_ERROR_MSG)

        with self.assertRaisesRegex(Exception, UNEXPECTED_ERROR_MSG):
            self.client.get(route)


if __name__ == "__main__":
    main()
