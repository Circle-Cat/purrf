import unittest
from unittest.mock import MagicMock, patch, AsyncMock
from fastapi import FastAPI, APIRouter
from fastapi.testclient import TestClient
from backend.common.api_endpoints import (
    ADMIN_ACCOUNTS_ENDPOINT,
    BLOCK_REQUESTS_ENDPOINT,
    GUIDE_PROGRESS_ENDPOINT,
    GUIDES_PROGRESS_ENDPOINT,
    HEALTH_ENDPOINT,
)
from backend.utils.fast_app_factory import FastAppFactory


class TestFastAppFactory(unittest.TestCase):
    def setUp(self):
        self.mock_controller = MagicMock()
        self.mock_controller.router = APIRouter()
        self.mock_profile_controller = MagicMock()
        self.mock_profile_controller.router = APIRouter()
        self.mock_service = MagicMock()

        self.factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

    def test_factory_initialization(self):
        """Test whether the factory class can be instantiated."""
        self.assertIsInstance(self.factory, FastAppFactory)
        self.assertEqual(self.factory.authentication_controller, self.mock_controller)
        self.assertEqual(self.factory.authentication_service, self.mock_service)
        self.assertEqual(self.factory.notification_controller, self.mock_controller)
        self.assertEqual(self.factory.historical_controller, self.mock_controller)
        self.assertEqual(
            self.factory.internal_activity_controller, self.mock_controller
        )
        self.assertEqual(self.factory.mentorship_controller, self.mock_controller)
        self.assertEqual(self.factory.recruiting_controller, self.mock_controller)
        self.assertEqual(self.factory.application_controller, self.mock_controller)
        self.assertEqual(self.factory.board_controller, self.mock_controller)
        self.assertEqual(self.factory.evaluation_controller, self.mock_controller)
        self.assertEqual(self.factory.audit_controller, self.mock_controller)
        self.assertEqual(self.factory.leave_calendar_controller, self.mock_controller)
        self.assertEqual(self.factory.leave_balance_controller, self.mock_controller)
        self.assertEqual(self.factory.leave_admin_controller, self.mock_controller)
        self.assertEqual(self.factory.leave_job_controller, self.mock_controller)
        self.assertEqual(self.factory.github_sync_controller, self.mock_controller)
        self.assertEqual(self.factory.code_activity_controller, self.mock_controller)
        self.assertEqual(self.factory.leave_request_controller, self.mock_controller)

    def test_create_app_returns_fastapi_instance(self):
        """Test that create_app returns a FastAPI application instance."""
        app = self.factory.create_app()
        self.assertIsInstance(app, FastAPI)

    @patch("backend.utils.fast_app_factory.install_publish_listener")
    def test_create_app_installs_the_publish_listener_once(self, mock_install):
        """create_app() is the app's one-time startup flow (see
        prod_runner.py / fast_app_dev_runner.py, each calling it exactly
        once), so this is where install_publish_listener() belongs -- not
        at each of the many call sites that record a notification.
        """
        self.factory.create_app()
        mock_install.assert_called_once_with(
            self.factory.notification_publisher,
            self.factory.notification_topic_path,
        )

    def test_recruiting_routes_are_mounted(self):
        """The recruiting controller's router is mounted under /api."""
        recruiting = MagicMock()
        router = APIRouter()

        @router.get("/recruiting/ping")
        def _ping():
            return {}

        recruiting.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=recruiting,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn("/api/recruiting/ping", {route.path for route in app.routes})

    def test_inbox_routes_are_mounted(self):
        """The Inbox controller's router is mounted under /api."""
        inbox = MagicMock()
        router = APIRouter()

        @router.get("/inbox/ping")
        def _ping():
            return {}

        inbox.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=inbox,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn("/api/inbox/ping", {route.path for route in app.routes})

    def test_application_routes_are_mounted(self):
        """The application controller's router is mounted under /api."""
        application = MagicMock()
        router = APIRouter()

        @router.get("/recruiting/applications/ping")
        def _ping():
            return {}

        application.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=application,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn(
            "/api/recruiting/applications/ping",
            {route.path for route in app.routes},
        )

    def test_leave_admin_routes_are_mounted(self):
        """The leave admin controller's router is mounted under /api."""
        leave_admin = MagicMock()
        router = APIRouter()

        @router.post("/leave/admin-ping")
        def _ping():
            return {}

        leave_admin.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=leave_admin,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn("/api/leave/admin-ping", {route.path for route in app.routes})

    def test_leave_calendar_routes_are_mounted(self):
        """The leave calendar controller's router is mounted under /api."""
        leave_calendar = MagicMock()
        router = APIRouter()

        @router.get("/leave/ping")
        def _ping():
            return {}

        leave_calendar.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=leave_calendar,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn("/api/leave/ping", {route.path for route in app.routes})

    def test_audit_routes_are_mounted(self):
        """The audit controller's router is mounted under /api."""
        audit = MagicMock()
        router = APIRouter()

        @router.get("/recruiting/audit/ping")
        def _ping():
            return {}

        audit.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            audit_controller=audit,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn(
            "/api/recruiting/audit/ping", {route.path for route in app.routes}
        )

    def test_board_routes_are_mounted(self):
        """The board controller's router is mounted under /api."""
        board = MagicMock()
        router = APIRouter()

        @router.get("/recruiting/board/ping")
        def _ping():
            return {}

        board.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=board,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn(
            "/api/recruiting/board/ping",
            {route.path for route in app.routes},
        )

    def test_evaluation_routes_are_mounted(self):
        """The evaluation controller's router is mounted under /api."""
        evaluation = MagicMock()
        router = APIRouter()

        @router.get("/recruiting/evaluations/ping")
        def _ping():
            return {}

        evaluation.router = router
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=evaluation,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        self.assertIn(
            "/api/recruiting/evaluations/ping",
            {route.path for route in app.routes},
        )

    def test_health_check_answers_without_credentials(self):
        """Kubernetes probes the health check with no credentials, through the
        real auth middleware, and has to get a 200."""
        self.mock_service.authenticate_request.side_effect = ValueError(
            "Missing authentication credentials"
        )
        client = TestClient(self.factory.create_app())

        response = client.get(HEALTH_ENDPOINT)

        self.assertEqual(response.status_code, 200)
        self.mock_service.authenticate_request.assert_not_called()

    def test_notification_delivery_routes_are_mounted_unauthenticated(self):
        """The Pub/Sub push endpoint is mounted under /api and carries no
        auth dependency -- it has no Auth0 session; its guard is the
        Cloudflare Worker + Access Service Auth in front of it.
        """
        from backend.notification_management.delivery_controller import (
            NotificationDeliveryController,
        )

        delivery_controller = NotificationDeliveryController(
            logger=MagicMock(),
            delivery_service=MagicMock(),
            publisher=MagicMock(),
            topic_path="projects/p/topics/t",
            database=MagicMock(),
            auth_service=MagicMock(),
            pusher_subs=frozenset({"111-pusher"}),
        )
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=delivery_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        route = next(r for r in app.routes if r.path == "/api/notifications/deliver")
        # authenticate() wraps its target with functools.wraps, which stamps
        # __wrapped__ onto the wrapper. Its absence here is the signal that
        # this route's endpoint is the controller's bare deliver() method --
        # not the current_user/permission-gated wrapper every other route in
        # this app goes through.
        self.assertFalse(hasattr(route.endpoint, "__wrapped__"))

    def test_applications_mine_resolves_before_board_detail_route(self):
        """GET /recruiting/applications/mine must not be shadowed by the board.

        Starlette matches routes in registration order, so the board's
        GET /recruiting/applications/{application_id} would swallow "/mine"
        (a silent 422 parsing "mine" as an int) if its router were included
        before the application router. This pins the include order in
        FastAppFactory.create_app using the real controllers' routers.
        """
        from backend.recruiting.application_controller import ApplicationController
        from backend.recruiting.board_controller import BoardController

        application_controller = ApplicationController(
            MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        )
        board_controller = BoardController(MagicMock(), MagicMock(), MagicMock())
        factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=application_controller,
            board_controller=board_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        app = factory.create_app()

        paths = [route.path for route in app.routes]
        mine = paths.index("/api/recruiting/applications/mine")
        detail = paths.index("/api/recruiting/applications/{application_id}")
        self.assertLess(
            mine,
            detail,
            "GET /recruiting/applications/mine must be registered before the "
            "board's /recruiting/applications/{application_id} or it 422s",
        )
        draft = paths.index("/api/recruiting/applications/draft")
        self.assertLess(
            draft,
            detail,
            "/recruiting/applications/draft must be registered before the "
            "board's /recruiting/applications/{application_id} or it 422s",
        )

    def test_guide_progress_routes_are_mounted_under_api(self):
        from backend.onboarding_guide.guide_progress_controller import (
            GuideProgressController,
        )

        self.factory.guide_progress_controller = GuideProgressController(
            MagicMock(), MagicMock()
        )

        routes = {
            (route.path, method)
            for route in self.factory.create_app().routes
            for method in getattr(route, "methods", None) or ()
        }

        self.assertIn((f"/api{GUIDES_PROGRESS_ENDPOINT}", "GET"), routes)
        self.assertIn((f"/api{GUIDE_PROGRESS_ENDPOINT}", "PUT"), routes)

    @patch("backend.utils.fast_app_factory.register_exception_handlers")
    def test_exception_handler_registration_called(self, mock_register):
        """
        Test that the exception handler registration function is called
        when the application is created.
        """
        self.factory.create_app()

        # register_exception_handlers should be called exactly once
        mock_register.assert_called_once()

        # It should receive a FastAPI instance
        call_args = mock_register.call_args
        self.assertIsInstance(call_args[0][0], FastAPI)

    def test_auth_middleware_added(self):
        """Test that AuthMiddleware is added to the FastAPI app."""
        app = self.factory.create_app()
        # FastAPI middleware is stored in app.user_middleware
        middleware_classes = [m.cls for m in app.user_middleware]
        from backend.utils.auth_middleware import AuthMiddleware

        self.assertIn(AuthMiddleware, middleware_classes)


class TestFastAppFactoryLifespan(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mock_controller = MagicMock()
        self.mock_controller.router = APIRouter()
        self.mock_profile_controller = MagicMock()
        self.mock_profile_controller.router = APIRouter()
        self.mock_service = MagicMock()
        self.mock_launchdarkly_client = MagicMock()

        self.mock_database = MagicMock()
        self.mock_database.close = AsyncMock()

        self.factory = FastAppFactory(
            authentication_controller=self.mock_controller,
            authentication_service=self.mock_service,
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=self.mock_controller,
            historical_controller=self.mock_controller,
            internal_activity_controller=self.mock_controller,
            profile_controller=self.mock_profile_controller,
            mentorship_controller=self.mock_controller,
            mentorship_admin_controller=self.mock_controller,
            mentorship_email_controller=self.mock_controller,
            matching_run_complete_controller=self.mock_controller,
            email_management_controller=self.mock_controller,
            permission_admin_controller=self.mock_controller,
            user_account_controller=self.mock_controller,
            block_controller=self.mock_controller,
            recruiting_controller=self.mock_controller,
            application_controller=self.mock_controller,
            board_controller=self.mock_controller,
            audit_controller=self.mock_controller,
            evaluation_controller=self.mock_controller,
            recruiting_notification_controller=self.mock_controller,
            guide_progress_controller=self.mock_controller,
            leave_admin_controller=self.mock_controller,
            training_admin_controller=self.mock_controller,
            training_content_controller=self.mock_controller,
            training_content_host="test-training-content.purrf.io",
            leave_job_controller=self.mock_controller,
            github_sync_controller=self.mock_controller,
            linear_sync_controller=self.mock_controller,
            code_activity_controller=self.mock_controller,
            leave_request_controller=self.mock_controller,
            leave_calendar_controller=self.mock_controller,
            leave_balance_controller=self.mock_controller,
            notification_delivery_controller=self.mock_controller,
            gmail_push_controller=self.mock_controller,
            gmail_sync_controller=self.mock_controller,
            inbox_controller=self.mock_controller,
            pubsub_push_controller=self.mock_controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=self.mock_launchdarkly_client,
            database=self.mock_database,
            logger=MagicMock(),
        )

    async def test_lifespan_closes_database_on_shutdown(self):
        """Test that database.close is awaited during FastAPI lifespan shutdown."""
        app = self.factory.create_app()

        async with app.router.lifespan_context(app):
            pass

        self.mock_database.close.assert_awaited_once()


class TestAccountConsoleRoutes(unittest.TestCase):
    """The console's routers reach the app under /api, or the whole thing is
    unreachable while every unit test stays green."""

    def test_account_console_routers_are_mounted(self):
        controller = MagicMock()
        controller.router = APIRouter()

        account_router = APIRouter()

        @account_router.get(ADMIN_ACCOUNTS_ENDPOINT)
        async def _accounts():  # pragma: no cover - route shape only
            return None

        block_router = APIRouter()

        @block_router.get(BLOCK_REQUESTS_ENDPOINT)
        async def _requests():  # pragma: no cover - route shape only
            return None

        account_controller = MagicMock()
        account_controller.router = account_router
        block_controller = MagicMock()
        block_controller.router = block_router

        factory = FastAppFactory(
            authentication_controller=controller,
            authentication_service=MagicMock(),
            user_identity_service=MagicMock(),
            user_permissions_repository=MagicMock(),
            notification_controller=controller,
            historical_controller=controller,
            internal_activity_controller=controller,
            profile_controller=controller,
            mentorship_controller=controller,
            mentorship_admin_controller=controller,
            mentorship_email_controller=controller,
            email_management_controller=controller,
            permission_admin_controller=controller,
            user_account_controller=account_controller,
            block_controller=block_controller,
            recruiting_controller=controller,
            application_controller=controller,
            board_controller=controller,
            evaluation_controller=controller,
            audit_controller=controller,
            recruiting_notification_controller=controller,
            guide_progress_controller=controller,
            leave_admin_controller=controller,
            training_admin_controller=controller,
            training_content_controller=controller,
            training_content_host=None,
            leave_job_controller=controller,
            github_sync_controller=controller,
            linear_sync_controller=controller,
            code_activity_controller=controller,
            leave_request_controller=controller,
            leave_calendar_controller=controller,
            leave_balance_controller=controller,
            notification_delivery_controller=controller,
            gmail_push_controller=controller,
            gmail_sync_controller=controller,
            inbox_controller=controller,
            pubsub_push_controller=controller,
            matching_run_complete_controller=controller,
            notification_publisher=MagicMock(),
            notification_topic_path="projects/p/topics/t",
            launchdarkly_client=MagicMock(),
            database=MagicMock(),
            logger=MagicMock(),
        )

        paths = {route.path for route in factory.create_app().routes}

        self.assertIn(f"/api{ADMIN_ACCOUNTS_ENDPOINT}", paths)
        self.assertIn(f"/api{BLOCK_REQUESTS_ENDPOINT}", paths)


if __name__ == "__main__":
    unittest.main()
