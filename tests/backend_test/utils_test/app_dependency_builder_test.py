from unittest import TestCase, main
from unittest.mock import patch, MagicMock, ANY
from backend.utils.app_dependency_builder import AppDependencyBuilder
from backend.internal_activity_service.activity_query_cache import (
    ActivityQueryCache,
)
from backend.common.communication_enums import ContextType
from backend.communication.inbox_sync_handler import INBOX_CONTEXT_TYPES
from backend.common.environment_constants import (
    JIRA_SERVER,
    JIRA_USER,
    GMAIL_CLIENT_ID,
    GMAIL_CLIENT_SECRET,
    GMAIL_REFRESH_TOKEN,
    GMAIL_SENDER_RECRUITING,
    GMAIL_SENDER_NOTIFICATION,
    GMAIL_WATCH_TOPIC,
    MENTORSHIP_CALENDAR_ID,
    INTERVIEW_CALENDAR_ID,
    ACTIVITY_CALENDAR_IDS,
    NOTIFICATION_TOPIC,
    USER_EMAIL,
    EXPECTED_TEAMS_CHATS,
    EXPECTED_GOOGLE_CHAT_SPACES,
    TEAMS_CHAT_NOTIFICATION_URL,
    GOOGLE_CHAT_EVENTS_TOPIC,
)


@patch("backend.utils.app_dependency_builder.MentorshipAdminController")
@patch("backend.utils.app_dependency_builder.MentorshipAdminService")
@patch("backend.utils.app_dependency_builder.PermissionAdminController")
@patch("backend.utils.app_dependency_builder.PermissionAdminService")
@patch("backend.utils.app_dependency_builder.EmailManagementController")
@patch("backend.utils.app_dependency_builder.EmailManagementService")
@patch("backend.utils.app_dependency_builder.Auth0Client")
@patch("backend.utils.app_dependency_builder.LaunchDarklyService")
@patch("backend.utils.app_dependency_builder.LaunchDarklyClient")
@patch("backend.utils.app_dependency_builder.UserIdentityService")
@patch("backend.utils.app_dependency_builder.MentorshipController")
@patch("backend.utils.app_dependency_builder.MeetAttendanceService")
@patch("backend.utils.app_dependency_builder.MeetingSchedulingService")
@patch("backend.utils.app_dependency_builder.MeetingService")
@patch("backend.utils.app_dependency_builder.RegistrationService")
@patch("backend.utils.app_dependency_builder.ParticipationService")
@patch("backend.utils.app_dependency_builder.RoundsService")
@patch("backend.utils.app_dependency_builder.PreferencesRepository")
@patch("backend.utils.app_dependency_builder.MentorshipMeetingRepository")
@patch("backend.utils.app_dependency_builder.MentorshipPairsRepository")
@patch("backend.utils.app_dependency_builder.MentorshipRoundRepository")
@patch("backend.utils.app_dependency_builder.MentorshipRoundParticipantsRepository")
@patch("backend.utils.app_dependency_builder.MentorshipMapper")
@patch("backend.utils.app_dependency_builder.Database")
@patch("backend.utils.app_dependency_builder.ProfileController")
@patch("backend.utils.app_dependency_builder.ProfileService")
@patch("backend.utils.app_dependency_builder.ProfileCommandService")
@patch("backend.utils.app_dependency_builder.ProfileQueryService")
@patch("backend.utils.app_dependency_builder.ProfileMapper")
@patch("backend.utils.app_dependency_builder.TrainingRepository")
@patch("backend.utils.app_dependency_builder.ExperienceRepository")
@patch("backend.utils.app_dependency_builder.UserEmailsRepository")
@patch("backend.utils.app_dependency_builder.UserIdentitiesRepository")
@patch("backend.utils.app_dependency_builder.UserPermissionsRepository")
@patch("backend.utils.app_dependency_builder.UsersRepository")
@patch("backend.utils.app_dependency_builder.AuthenticationController")
@patch("backend.utils.app_dependency_builder.AuthenticationService")
@patch("backend.utils.app_dependency_builder.FastAppFactory")
@patch("backend.utils.app_dependency_builder.SummaryService")
@patch("backend.utils.app_dependency_builder.GoogleChatHistorySyncService")
@patch("backend.utils.app_dependency_builder.GoogleChatAnalyticsService")
@patch("backend.utils.app_dependency_builder.GerritProcessorService")
@patch("backend.utils.app_dependency_builder.GerritSyncService")
@patch("backend.utils.app_dependency_builder.GerritClient")
@patch("backend.utils.app_dependency_builder.JsonSchemaValidator")
@patch("backend.utils.app_dependency_builder.GoogleCalendarSyncService")
@patch("backend.utils.app_dependency_builder.GoogleChatProcessorService")
@patch("backend.utils.app_dependency_builder.GoogleService")
@patch("backend.utils.app_dependency_builder.GoogleChatMessagesUtils")
@patch("backend.utils.app_dependency_builder.GoogleCalendarAnalyticsService")
@patch("backend.utils.app_dependency_builder.TaskAnalyticsService")
@patch("backend.utils.app_dependency_builder.MicrosoftChatHistorySyncService")
@patch("backend.utils.app_dependency_builder.JiraSearchService")
@patch("backend.utils.app_dependency_builder.MicrosoftMeetingChatTopicCacheService")
@patch("backend.utils.app_dependency_builder.MicrosoftChatAnalyticsService")
@patch("backend.utils.app_dependency_builder.LdapService")
@patch("backend.utils.app_dependency_builder.InternalActivityController")
@patch("backend.utils.app_dependency_builder.EmploymentSyncService")
@patch("backend.utils.app_dependency_builder.MicrosoftMemberSyncService")
@patch("backend.utils.app_dependency_builder.HistoricalController")
@patch("backend.utils.app_dependency_builder.MicrosoftChatMessageUtil")
@patch("backend.utils.app_dependency_builder.DateTimeUtil")
@patch("backend.utils.app_dependency_builder.NotificationController")
@patch("backend.utils.app_dependency_builder.GoogleChatSubscriptionService")
@patch("backend.utils.app_dependency_builder.MicrosoftChatSubscriptionService")
@patch("backend.utils.app_dependency_builder.MicrosoftService")
@patch("backend.utils.app_dependency_builder.GoogleClient")
@patch("backend.utils.app_dependency_builder.MicrosoftGraphServiceClient")
@patch("backend.utils.app_dependency_builder.RedisClient")
@patch("backend.utils.app_dependency_builder.get_logger")
@patch("backend.utils.app_dependency_builder.RetryUtils")
@patch("backend.utils.app_dependency_builder.JiraClient")
@patch("backend.utils.app_dependency_builder.JiraHistorySyncService")
@patch("os.getenv")
class TestAppDependencyBuilder(TestCase):
    def test_dependencies_are_wired_correctly(
        self,
        mock_os_getenv,
        mock_jira_history_cls,
        mock_jira_client_cls,
        mock_retry_utils_cls,
        mock_get_logger,
        mock_redis_client_cls,
        mock_graph_service_client_cls,
        mock_google_client_cls,
        mock_microsoft_service,
        mock_microsoft_chat_subscription_service,
        mock_google_chat_subscription_service,
        mock_notification_controller,
        mock_date_time_util_cls,
        mock_microsoft_chat_message_util_cls,
        mock_historical_controller_cls,
        mock_microsoft_member_sync_service_cls,
        mock_employment_sync_service_cls,
        mock_internal_activity_controller_cls,
        mock_ldap_service_cls,
        mock_microsoft_chat_analytics_service_cls,
        mock_microsoft_meeting_chat_topic_cache_service_cls,
        mock_jira_search_service_cls,
        mock_microsoft_chat_history_sync_service_cls,
        mock_task_analytics_service_cls,
        mock_google_calendar_analytics_service_cls,
        mock_google_chat_messages_utils,
        mock_google_service,
        mock_google_chat_processor_service,
        mock_google_calendar_sync_service_cls,
        mock_json_schema_validator_cls,
        mock_gerrit_client_cls,
        mock_gerrit_sync_service_cls,
        mock_gerrit_processor_service_cls,
        mock_google_chat_analytics_service_cls,
        mock_google_chat_history_sync_service_cls,
        mock_summary_service_cls,
        mock_fast_app_factory_cls,
        mock_authentication_service_cls,
        mock_authentication_controller_cls,
        mock_users_repo_cls,
        mock_user_permissions_repo_cls,
        mock_user_identities_repo_cls,
        mock_user_emails_repo_cls,
        mock_experience_repo_cls,
        mock_training_repo_cls,
        mock_profile_mapper_cls,
        mock_profile_query_service_cls,
        mock_profile_command_service_cls,
        mock_profile_service_cls,
        mock_profile_controller_cls,
        mock_database_cls,
        mock_mentorship_mapper_cls,
        mock_mentorship_round_participants_repo_cls,
        mock_mentorship_round_repository_cls,
        mock_mentorship_pairs_repo_cls,
        mock_mentorship_meeting_repo_cls,
        mock_preferences_repo_cls,
        mock_rounds_service_cls,
        mock_participation_service_cls,
        mock_registration_service_cls,
        mock_meeting_service_cls,
        mock_meeting_scheduling_service_cls,
        mock_meet_attendance_service_cls,
        mock_mentorship_controller_cls,
        mock_user_identity_service_cls,
        mock_launchdarkly_client_cls,
        mock_launchdarkly_service_cls,
        mock_auth0_client_cls,
        mock_email_management_service_cls,
        mock_email_management_controller_cls,
        mock_permission_admin_service_cls,
        mock_permission_admin_controller_cls,
        mock_mentorship_admin_service_cls,
        mock_mentorship_admin_controller_cls,
    ):
        """
        Tests that the AppDependencyBuilder correctly instantiates and wires all its dependencies.
        """
        # Arrange: Setup mock return values for all factories and constructors
        mock_logger = MagicMock()
        mock_get_logger.return_value = mock_logger
        mock_redis_client = MagicMock()
        mock_redis_client_instance = MagicMock()
        mock_redis_client_instance.get_redis_client.return_value = mock_redis_client
        mock_redis_client_cls.return_value = mock_redis_client_instance
        mock_graph_client = MagicMock()
        mock_graph_service_client_instance = MagicMock()
        mock_graph_service_client_instance.get_graph_service_client = mock_graph_client
        mock_graph_service_client_cls.return_value = mock_graph_service_client_instance
        mock_google_workspaceevents_client = MagicMock()
        mock_google_client_instance = MagicMock()
        mock_google_chat_client = MagicMock()
        mock_google_people_client = MagicMock()
        mock_notification_publisher_client = MagicMock()
        mock_google_client_instance.create_publisher_client.return_value = (
            mock_notification_publisher_client
        )
        mock_google_client_instance.create_workspaceevents_client.return_value = (
            mock_google_workspaceevents_client
        )
        mock_google_client_instance.create_chat_client.return_value = (
            mock_google_chat_client
        )
        mock_google_client_instance.create_people_client.return_value = (
            mock_google_people_client
        )
        mock_google_calendar_client = MagicMock()
        mock_google_client_instance.create_calendar_client.return_value = (
            mock_google_calendar_client
        )
        mock_meet_spaces_client = MagicMock()
        mock_google_client_instance.create_meet_spaces_client.return_value = (
            mock_meet_spaces_client
        )
        mock_meet_conference_records_client = MagicMock()
        mock_google_client_instance.create_meet_conference_records_client.return_value = mock_meet_conference_records_client
        mock_google_reports_client = MagicMock()
        mock_google_client_instance.create_reports_client.return_value = (
            mock_google_reports_client
        )
        mock_google_client_cls.return_value = mock_google_client_instance
        mock_google_client_cls.return_value = mock_google_client_instance
        mock_retry_utils_instance = MagicMock()
        mock_retry_utils_cls.return_value = mock_retry_utils_instance
        # The builder wires the client itself, not a connection: opening one is
        # left to the first service call that needs Jira.
        mock_jira_client = mock_jira_client_cls.return_value
        mock_jira_history_service = mock_jira_history_cls.return_value
        mock_json_schema_validator_instance = MagicMock()
        mock_json_schema_validator_cls.return_value = (
            mock_json_schema_validator_instance
        )

        # Configure os.getenv mock for JiraClient
        JIRA_SERVER_VAL = "https://test-jira.com"
        JIRA_USER_VAL = "testuser"

        mock_os_getenv.side_effect = lambda key: {
            JIRA_SERVER: JIRA_SERVER_VAL,
            JIRA_USER: JIRA_USER_VAL,
            GMAIL_CLIENT_ID: "gmail-client-id",
            GMAIL_CLIENT_SECRET: "gmail-client-secret",
            GMAIL_REFRESH_TOKEN: "gmail-refresh-token",
            GMAIL_SENDER_RECRUITING: "recruiting@circlecat.org",
            GMAIL_SENDER_NOTIFICATION: "notification@circlecat.org",
            GMAIL_WATCH_TOPIC: "projects/p/topics/gmail",
            # Both scenario calendars must be configured for the app to build:
            # the builder raises on a missing one rather than letting a service
            # fall back to the impersonated account's primary calendar.
            #
            # There is no InterviewSchedulingService assertion further down on
            # purpose -- that class is not patched in this test, so the builder
            # forgetting to pass the id is a TypeError right here.
            MENTORSHIP_CALENDAR_ID: "cal-mentorship",
            INTERVIEW_CALENDAR_ID: "cal-interview",
            ACTIVITY_CALENDAR_IDS: "c_one@group.calendar.google.com, c_two@group.calendar.google.com,",
            NOTIFICATION_TOPIC: "projects/test-project/topics/notifications",
            USER_EMAIL: "purrf@circlecat.org",
            EXPECTED_TEAMS_CHATS: "19:a@thread.v2, 19:b@thread.v2,",
            EXPECTED_GOOGLE_CHAT_SPACES: "spaces/C",
            TEAMS_CHAT_NOTIFICATION_URL: "https://cf.example/teams",
            GOOGLE_CHAT_EVENTS_TOPIC: "projects/p/topics/chat-events",
        }.get(key)

        mock_gerrit_client = mock_gerrit_client_cls.return_value
        mock_gerrit_sync_service = mock_gerrit_sync_service_cls.return_value
        mock_google_chat_history_sync_service = (
            mock_google_chat_history_sync_service_cls.return_value
        )

        # Act: Instantiate the builder, which should trigger all dependency creation
        builder = AppDependencyBuilder()

        # Assert: Verify that all factories and constructors were called correctly
        mock_get_logger.assert_called_once()
        mock_redis_client_cls.assert_called_once()
        mock_redis_client_instance.get_redis_client.assert_called_once()
        mock_graph_service_client_cls.assert_called_once()
        mock_google_client_cls.assert_called_once()
        mock_google_client_instance.create_workspaceevents_client.assert_called_once()
        mock_google_client_instance.create_calendar_client.assert_called_once()
        mock_google_client_instance.create_reports_client.assert_called_once()
        mock_google_client_instance.create_meet_spaces_client.assert_called_once()
        mock_google_client_instance.create_meet_conference_records_client.assert_called_once()
        mock_google_client_instance.create_publisher_client.assert_called_once()
        mock_retry_utils_cls.assert_called_once()
        mock_gerrit_client_cls.assert_called_once()
        mock_jira_client_cls.assert_called_once()

        mock_microsoft_service.assert_called_once_with(
            logger=mock_logger,
            graph_service_client=mock_graph_client,
            retry_utils=mock_retry_utils_instance,
        )
        mock_microsoft_chat_subscription_service.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            microsoft_service=mock_microsoft_service.return_value,
        )
        mock_google_chat_subscription_service.assert_called_once_with(
            logger=mock_logger,
            google_workspaceevents_client=mock_google_workspaceevents_client,
            retry_utils=mock_retry_utils_instance,
        )
        mock_notification_controller.assert_called_once_with(
            microsoft_chat_subscription_service=mock_microsoft_chat_subscription_service.return_value,
            google_chat_subscription_service=mock_google_chat_subscription_service.return_value,
            chat_subscription_check_service=builder.chat_subscription_check_service,
        )
        check_service = builder.chat_subscription_check_service
        self.assertEqual(
            check_service.expected_teams_chats, ["19:a@thread.v2", "19:b@thread.v2"]
        )
        self.assertEqual(check_service.expected_google_chat_spaces, ["spaces/C"])
        self.assertEqual(
            check_service.teams_notification_url, "https://cf.example/teams"
        )
        self.assertEqual(
            check_service.google_chat_events_topic, "projects/p/topics/chat-events"
        )
        self.assertIs(
            check_service.microsoft_service, mock_microsoft_service.return_value
        )
        mock_date_time_util_cls.assert_called_once_with(logger=mock_logger)

        mock_microsoft_chat_message_util_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            microsoft_service=mock_microsoft_service.return_value,
            date_time_util=mock_date_time_util_cls.return_value,
            retry_utils=mock_retry_utils_instance,
            chat_message_store=builder.chat_message_store,
        )

        mock_gerrit_processor_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
            date_time_util=mock_date_time_util_cls.return_value,
            gerrit_client=mock_gerrit_client,
        )

        mock_microsoft_member_sync_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            microsoft_service=mock_microsoft_service.return_value,
            retry_utils=mock_retry_utils_instance,
        )
        mock_employment_sync_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            microsoft_service=mock_microsoft_service.return_value,
            retry_utils=mock_retry_utils_instance,
            database=mock_database_cls.return_value,
            leave_ledger_repository=ANY,
            participant_resolver=ANY,
            user_permissions_repository=mock_user_permissions_repo_cls.return_value,
            leave_request_repository=ANY,
            annual_grant_service=ANY,
        )
        mock_microsoft_chat_history_sync_service_cls.assert_called_once_with(
            logger=mock_logger,
            microsoft_service=mock_microsoft_service.return_value,
            microsoft_chat_message_util=mock_microsoft_chat_message_util_cls.return_value,
        )
        mock_jira_search_service_cls.assert_called_once_with(
            logger=mock_logger,
            jira_client=mock_jira_client,
            retry_utils=mock_retry_utils_instance,
        )
        mock_jira_history_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            jira_client=mock_jira_client,
            jira_search_service=mock_jira_search_service_cls.return_value,
            date_time_util=mock_date_time_util_cls.return_value,
            retry_utils=mock_retry_utils_instance,
        )
        mock_google_calendar_sync_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            google_calendar_client=mock_google_calendar_client,
            google_reports_client=mock_google_reports_client,
            retry_utils=mock_retry_utils_instance,
            google_service=mock_google_service.return_value,
            bot_account_email="purrf@circlecat.org",
            activity_calendar_ids=[
                "c_one@group.calendar.google.com",
                "c_two@group.calendar.google.com",
            ],
        )
        mock_gerrit_sync_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            gerrit_client=mock_gerrit_client,
            retry_utils=mock_retry_utils_instance,
            date_time_util=mock_date_time_util_cls.return_value,
        )
        mock_google_chat_history_sync_service_cls.assert_called_once_with(
            logger=mock_logger,
            google_service=mock_google_service.return_value,
            google_chat_message_utils=mock_google_chat_messages_utils.return_value,
        )
        activity_query_cache = builder.activity_query_cache
        self.assertIsInstance(activity_query_cache, ActivityQueryCache)
        self.assertIs(
            builder.pubsub_push_service.activity_query_cache, activity_query_cache
        )
        mock_historical_controller_cls.assert_called_once_with(
            logger=mock_logger,
            microsoft_member_sync_service=mock_microsoft_member_sync_service_cls.return_value,
            microsoft_chat_history_sync_service=mock_microsoft_chat_history_sync_service_cls.return_value,
            jira_history_sync_service=mock_jira_history_service,
            google_calendar_sync_service=mock_google_calendar_sync_service_cls.return_value,
            date_time_utils=mock_date_time_util_cls.return_value,
            gerrit_sync_service=mock_gerrit_sync_service,
            google_chat_history_sync_service=mock_google_chat_history_sync_service,
            employment_sync_service=mock_employment_sync_service_cls.return_value,
            activity_query_cache=activity_query_cache,
            jira_weekly_counter=builder.jira_weekly_counter,
            meeting_weekly_counter=builder.meeting_weekly_counter,
            chat_weekly_counter=builder.chat_weekly_counter,
            database=mock_database_cls.return_value,
        )
        self.assertIs(builder.jira_weekly_counter.redis_client, mock_redis_client)
        self.assertIs(builder.meeting_weekly_counter.redis_client, mock_redis_client)
        self.assertIs(
            builder.meeting_weekly_counter.meeting_weekly_stats_repository,
            builder.meeting_weekly_stats_repository,
        )
        self.assertIs(builder.chat_weekly_counter.redis_client, mock_redis_client)
        self.assertIs(
            builder.chat_weekly_counter.chat_weekly_stats_repository,
            builder.chat_weekly_stats_repository,
        )
        mock_ldap_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
        )
        mock_microsoft_chat_analytics_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            date_time_util=mock_date_time_util_cls.return_value,
            ldap_service=mock_ldap_service_cls.return_value,
            retry_utils=mock_retry_utils_instance,
            activity_query_cache=activity_query_cache,
            chat_weekly_stats_repository=builder.chat_weekly_stats_repository,
        )
        mock_microsoft_meeting_chat_topic_cache_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            microsoft_service=mock_microsoft_service.return_value,
            retry_utils=mock_retry_utils_instance,
        )
        mock_task_analytics_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
            date_time_util=mock_date_time_util_cls.return_value,
            ldap_service=mock_ldap_service_cls.return_value,
            activity_query_cache=activity_query_cache,
            issue_weekly_stats_repository=builder.issue_weekly_stats_repository,
            linear_issues=ANY,
        )
        linear_issues = mock_task_analytics_service_cls.call_args.kwargs[
            "linear_issues"
        ]
        self.assertIs(linear_issues.redis_client, mock_redis_client)
        self.assertIs(linear_issues.retry_utils, mock_retry_utils_instance)
        self.assertIs(
            builder.jira_weekly_counter.issue_weekly_stats_repository,
            builder.issue_weekly_stats_repository,
        )
        mock_google_calendar_analytics_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
            ldap_service=mock_ldap_service_cls.return_value,
            activity_query_cache=activity_query_cache,
            meeting_weekly_stats_repository=builder.meeting_weekly_stats_repository,
        )
        mock_google_chat_analytics_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
            date_time_util=mock_date_time_util_cls.return_value,
            google_service=mock_google_service.return_value,
            ldap_service=mock_ldap_service_cls.return_value,
            activity_query_cache=activity_query_cache,
            chat_weekly_stats_repository=builder.chat_weekly_stats_repository,
        )
        mock_summary_service_cls.assert_called_once_with(
            ldap_service=mock_ldap_service_cls.return_value,
            microsoft_chat_analytics_service=mock_microsoft_chat_analytics_service_cls.return_value,
            google_calendar_analytics_service=mock_google_calendar_analytics_service_cls.return_value,
            google_chat_analytics_service=mock_google_chat_analytics_service_cls.return_value,
            task_analytics_service=mock_task_analytics_service_cls.return_value,
            code_activity_service=ANY,
            date_time_util=mock_date_time_util_cls.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
        )
        mock_launchdarkly_service_cls.assert_called_once_with(
            logger=mock_logger,
            launchdarkly_client=mock_launchdarkly_client_cls.return_value,
        )

        mock_authentication_service_cls.assert_called_once_with(logger=mock_logger)
        mock_authentication_controller_cls.assert_called_once()

        mock_users_repo_cls.assert_called_once()
        mock_user_permissions_repo_cls.assert_called_once()
        mock_mentorship_pairs_repo_cls.assert_called_once()
        mock_experience_repo_cls.assert_called_once()
        mock_training_repo_cls.assert_called_once()
        mock_mentorship_mapper_cls.assert_called_once()
        mock_database_cls.assert_called_once()
        mock_profile_query_service_cls.assert_called_once_with(
            users_repository=mock_users_repo_cls.return_value,
            experience_repository=mock_experience_repo_cls.return_value,
            training_repository=mock_training_repo_cls.return_value,
            profile_mapper=mock_profile_mapper_cls.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
        )
        mock_profile_command_service_cls.assert_called_once_with(
            users_repository=mock_users_repo_cls.return_value,
            experience_repository=mock_experience_repo_cls.return_value,
            logger=mock_logger,
        )
        mock_user_identity_service_cls.assert_called_once_with(
            logger=mock_logger,
            users_repository=mock_users_repo_cls.return_value,
            user_identities_repository=mock_user_identities_repo_cls.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
            user_permissions_repository=mock_user_permissions_repo_cls.return_value,
            internal_onboarding_training_service=(
                builder.internal_onboarding_training_service
            ),
        )
        # Reads the Azure snapshot the daily cron leaves in Redis, and creates
        # the rows through the same service every other onboarding path uses.
        self.assertIs(
            builder.internal_onboarding_training_service.redis_client,
            mock_redis_client_cls.return_value.get_redis_client.return_value,
        )
        self.assertIs(
            builder.internal_onboarding_training_service.onboarding_training_service,
            builder.onboarding_training_service,
        )
        mock_profile_service_cls.assert_called_once_with(
            query_service=mock_profile_query_service_cls.return_value,
            command_service=mock_profile_command_service_cls.return_value,
            users_repository=mock_users_repo_cls.return_value,
            github_identity_service=ANY,
            internal_onboarding_training_service=builder.internal_onboarding_training_service,
        )
        mock_profile_controller_cls.assert_called_once_with(
            profile_service=mock_profile_service_cls.return_value,
            database=mock_database_cls.return_value,
        )
        mock_meet_attendance_service_cls.assert_called_once_with(
            logger=mock_logger,
            google_service=mock_google_service.return_value,
            mentorship_pairs_repository=mock_mentorship_pairs_repo_cls.return_value,
            mentorship_round_repository=mock_mentorship_round_repository_cls.return_value,
            users_repository=mock_users_repo_cls.return_value,
            user_identities_repository=mock_user_identities_repo_cls.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
            mentorship_meeting_repository=mock_mentorship_meeting_repo_cls.return_value,
        )
        mock_mentorship_controller_cls.assert_called_once_with(
            rounds_service=mock_rounds_service_cls.return_value,
            participation_service=mock_participation_service_cls.return_value,
            registration_service=mock_registration_service_cls.return_value,
            meeting_service=mock_meeting_service_cls.return_value,
            launchdarkly_service=mock_launchdarkly_service_cls.return_value,
            database=mock_database_cls.return_value,
            meet_attendance_sync_service=mock_meet_attendance_service_cls.return_value,
        )
        mock_mentorship_admin_service_cls.assert_called_once_with(
            users_repository=mock_users_repo_cls.return_value,
            participants_repository=mock_mentorship_round_participants_repo_cls.return_value,
            rounds_repository=mock_mentorship_round_repository_cls.return_value,
            training_repository=mock_training_repo_cls.return_value,
            pairs_repository=mock_mentorship_pairs_repo_cls.return_value,
            mentorship_mapper=mock_mentorship_mapper_cls.return_value,
            logger=mock_logger,
            mentorship_meeting_repository=mock_mentorship_meeting_repo_cls.return_value,
            application_repository=builder.application_repository,
            matching_eligibility_service=builder.matching_eligibility_service,
            mentorship_approval_service=builder.mentorship_approval_service,
            note_repository=builder.mentorship_participant_note_repository,
            approval_service=builder.approval_service,
            mentorship_email_service=builder.mentorship_email_service,
            meeting_service=mock_meeting_service_cls.return_value,
        )
        # Eligibility reads the exemptions the exemption handler writes, and
        # the handler asks the same service who needs one.
        self.assertIs(
            builder.matching_eligibility_service.note_repository,
            builder.exempt_matching_handler.note_repository,
        )
        self.assertIs(
            builder.approval_service.handler_for("exempt_matching"),
            builder.exempt_matching_handler,
        )
        self.assertIs(
            builder.exempt_matching_handler.matching_eligibility_service,
            builder.matching_eligibility_service,
        )
        self.assertIs(
            builder.exempt_matching_handler.participants_repository,
            mock_mentorship_round_participants_repo_cls.return_value,
        )
        self.assertIs(
            builder.approval_service.handler_for("withdraw_participant"),
            builder.withdraw_participant_handler,
        )
        self.assertIs(
            builder.withdraw_participant_handler.meeting_service,
            mock_meeting_service_cls.return_value,
        )
        self.assertIs(
            builder.approval_service.handler_for("end_pair"),
            builder.end_pair_handler,
        )
        self.assertIs(
            builder.end_pair_handler.meeting_service,
            mock_meeting_service_cls.return_value,
        )
        self.assertIs(
            builder.mentorship_approval_service.pairs_repository,
            mock_mentorship_pairs_repo_cls.return_value,
        )
        for action, handler in (
            ("mark_no_show", builder.mark_no_show_handler),
            ("mark_red_flag", builder.mark_red_flag_handler),
        ):
            self.assertIs(builder.approval_service.handler_for(action), handler)
            self.assertIs(
                handler.note_repository,
                builder.mentorship_participant_note_repository,
            )
            self.assertIs(
                handler.pairs_repository,
                mock_mentorship_pairs_repo_cls.return_value,
            )
        self.assertIs(
            builder.mentorship_email_controller.mark_service,
            builder.notification_mark_service,
        )
        self.assertIs(
            builder.notification_mark_service.note_repository,
            builder.mentorship_participant_note_repository,
        )
        self.assertIs(
            builder.notification_mark_service.email_repository,
            builder.mentorship_email_repository,
        )
        self.assertIs(
            builder.matching_run_service.matching_eligibility_service,
            builder.matching_eligibility_service,
        )
        mock_mentorship_admin_controller_cls.assert_called_once_with(
            mentorship_admin_service=mock_mentorship_admin_service_cls.return_value,
            matching_run_service=builder.matching_run_service,
            matching_run_read_service=builder.matching_run_read_service,
            matching_draft_service=builder.matching_draft_service,
            mentorship_approval_service=builder.mentorship_approval_service,
            launchdarkly_service=builder.launchdarkly_service,
            participant_email_service=builder.participant_email_service,
            database=mock_database_cls.return_value,
        )
        # One approval service, holding the publish handler, is what locks
        # editing, a new run and the overview to the same pending request.
        self.assertIs(
            builder.matching_run_service.approval_service, builder.approval_service
        )
        self.assertIs(
            builder.matching_draft_service.approval_service, builder.approval_service
        )
        self.assertIs(
            builder.matching_run_read_service.approval_service,
            builder.approval_service,
        )
        self.assertIs(
            builder.approval_service.handler_for("publish_matching"),
            builder.publish_matching_handler,
        )
        self.assertIs(
            builder.publish_matching_handler.matching_eligibility_service,
            builder.matching_eligibility_service,
        )
        # One approval service serves recruiting too.
        self.assertIs(
            builder.approval_service.handler_for("job_review"),
            builder.job_review_handler,
        )
        self.assertIs(builder.job_service.approval_service, builder.approval_service)
        mock_rounds_service_cls.assert_called_once_with(
            mentorship_round_repository=mock_mentorship_round_repository_cls.return_value,
            mentorship_mapper=mock_mentorship_mapper_cls.return_value,
            mentorship_pairs_repository=mock_mentorship_pairs_repo_cls.return_value,
            mentorship_round_participants_repository=mock_mentorship_round_participants_repo_cls.return_value,
        )
        mock_participation_service_cls.assert_called_once_with(
            logger=mock_logger,
            users_repository=mock_users_repo_cls.return_value,
            mentorship_pairs_repository=mock_mentorship_pairs_repo_cls.return_value,
            mentorship_round_participants_repo=mock_mentorship_round_participants_repo_cls.return_value,
            mentorship_round_repository=mock_mentorship_round_repository_cls.return_value,
            mentorship_mapper=mock_mentorship_mapper_cls.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
        )
        mock_registration_service_cls.assert_called_once_with(
            logger=mock_logger,
            preferences_repository=mock_preferences_repo_cls.return_value,
            mentorship_round_repository=mock_mentorship_round_repository_cls.return_value,
            mentorship_round_participants_repository=mock_mentorship_round_participants_repo_cls.return_value,
            participation_service=mock_participation_service_cls.return_value,
            mentorship_mapper=mock_mentorship_mapper_cls.return_value,
            onboarding_training_service=builder.onboarding_training_service,
            application_repository=builder.application_repository,
            users_repository=mock_users_repo_cls.return_value,
        )
        mock_meeting_scheduling_service_cls.assert_called_once_with(
            logger=mock_logger,
            google_service=mock_google_service.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
        )
        mock_meeting_service_cls.assert_called_once_with(
            logger=mock_logger,
            mentorship_pairs_repository=mock_mentorship_pairs_repo_cls.return_value,
            mentorship_mapper=mock_mentorship_mapper_cls.return_value,
            users_repository=mock_users_repo_cls.return_value,
            meeting_scheduling_service=mock_meeting_scheduling_service_cls.return_value,
            mentorship_calendar_id="cal-mentorship",
            mentorship_meeting_repository=mock_mentorship_meeting_repo_cls.return_value,
            mentorship_round_repository=mock_mentorship_round_repository_cls.return_value,
        )

        mock_fast_app_factory_cls.assert_called_once_with(
            authentication_controller=mock_authentication_controller_cls.return_value,
            authentication_service=mock_authentication_service_cls.return_value,
            user_identity_service=mock_user_identity_service_cls.return_value,
            user_permissions_repository=mock_user_permissions_repo_cls.return_value,
            notification_controller=mock_notification_controller.return_value,
            historical_controller=mock_historical_controller_cls.return_value,
            internal_activity_controller=mock_internal_activity_controller_cls.return_value,
            profile_controller=mock_profile_controller_cls.return_value,
            mentorship_controller=mock_mentorship_controller_cls.return_value,
            mentorship_admin_controller=mock_mentorship_admin_controller_cls.return_value,
            mentorship_email_controller=builder.mentorship_email_controller,
            matching_run_complete_controller=builder.matching_run_complete_controller,
            email_management_controller=mock_email_management_controller_cls.return_value,
            permission_admin_controller=mock_permission_admin_controller_cls.return_value,
            user_account_controller=ANY,
            block_controller=ANY,
            recruiting_controller=ANY,
            application_controller=ANY,
            board_controller=ANY,
            evaluation_controller=ANY,
            audit_controller=ANY,
            recruiting_notification_controller=ANY,
            guide_progress_controller=builder.guide_progress_controller,
            leave_admin_controller=ANY,
            training_admin_controller=ANY,
            training_content_controller=ANY,
            training_content_host=ANY,
            leave_job_controller=ANY,
            github_sync_controller=ANY,
            linear_sync_controller=ANY,
            code_activity_controller=ANY,
            leave_request_controller=ANY,
            leave_calendar_controller=ANY,
            leave_balance_controller=ANY,
            notification_delivery_controller=ANY,
            gmail_push_controller=ANY,
            gmail_sync_controller=ANY,
            inbox_controller=builder.inbox_controller,
            pubsub_push_controller=ANY,
            notification_publisher=mock_notification_publisher_client,
            notification_topic_path="projects/test-project/topics/notifications",
            launchdarkly_client=mock_launchdarkly_client_cls.return_value,
            database=mock_database_cls.return_value,
            logger=mock_logger,
        )

        inbox = builder.inbox_thread_service
        self.assertIs(builder.inbox_controller.inbox_thread_service, inbox)
        self.assertIs(inbox._applications, builder.application_repository)
        self.assertIs(inbox._person_email, builder.person_email_service)
        person_email = builder.person_email_service
        self.assertIs(person_email._gmail, builder.gmail_client)
        self.assertIs(person_email._conversation, builder.email_conversation_service)
        self.assertIs(person_email._registry, builder.email_context_registry)
        self.assertIs(person_email._threads, builder.email_thread_repository)
        self.assertIs(person_email._messages, builder.email_message_repository)
        self.assertIs(inbox._participants, builder.mentorship_round_participants_repo)
        self.assertIs(inbox._rounds_service, builder.rounds_service)
        self.assertIs(inbox._rounds, builder.mentorship_round_repository)
        self.assertIs(
            builder.board_service.person_email_service, builder.person_email_service
        )
        self.assertIs(
            builder.guide_progress_controller.guide_progress_service,
            builder.guide_progress_service,
        )
        self.assertIs(
            builder.guide_progress_service.user_guide_progress_repository,
            builder.user_guide_progress_repository,
        )
        self.assertIs(
            builder.guide_progress_controller.database,
            mock_database_cls.return_value,
        )
        self.assertIs(
            builder.code_activity_controller.database,
            mock_database_cls.return_value,
        )

        # Assert that the builder's internal attributes are the created mock instances
        mock_google_client_instance.create_chat_client.assert_called_once()
        mock_google_client_instance.create_people_client.assert_called_once()

        mock_google_chat_messages_utils.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
            chat_message_store=builder.chat_message_store,
        )

        mock_google_service.assert_called_once_with(
            logger=mock_logger,
            google_chat_client=mock_google_chat_client,
            google_people_client=mock_google_people_client,
            google_workspaceevents_client=mock_google_workspaceevents_client,
            retry_utils=mock_retry_utils_instance,
            google_calendar_client=mock_google_calendar_client,
            meet_spaces_client=mock_meet_spaces_client,
            meet_conference_records_client=mock_meet_conference_records_client,
        )

        mock_google_chat_processor_service.assert_called_once_with(
            logger=mock_logger,
            google_chat_messages_utils=mock_google_chat_messages_utils.return_value,
            google_service=mock_google_service.return_value,
        )

        mock_google_chat_analytics_service_cls.assert_called_once_with(
            logger=mock_logger,
            redis_client=mock_redis_client,
            retry_utils=mock_retry_utils_instance,
            date_time_util=mock_date_time_util_cls.return_value,
            google_service=mock_google_service.return_value,
            ldap_service=mock_ldap_service_cls.return_value,
            activity_query_cache=activity_query_cache,
            chat_weekly_stats_repository=builder.chat_weekly_stats_repository,
        )

        mock_internal_activity_controller_cls.assert_called_once_with(
            ldap_service=mock_ldap_service_cls.return_value,
            microsoft_chat_analytics_service=mock_microsoft_chat_analytics_service_cls.return_value,
            microsoft_meeting_chat_topic_cache_service=mock_microsoft_meeting_chat_topic_cache_service_cls.return_value,
            task_analytics_service=mock_task_analytics_service_cls.return_value,
            google_calendar_analytics_service=mock_google_calendar_analytics_service_cls.return_value,
            date_time_util=mock_date_time_util_cls.return_value,
            google_chat_analytics_service=mock_google_chat_analytics_service_cls.return_value,
            summary_service=mock_summary_service_cls.return_value,
            launchdarkly_service=mock_launchdarkly_service_cls.return_value,
            database=mock_database_cls.return_value,
        )
        mock_users_repo_cls.assert_called_once()
        mock_experience_repo_cls.assert_called_once()
        mock_training_repo_cls.assert_called_once()
        mock_profile_mapper_cls.assert_called_once()

        mock_profile_query_service_cls.assert_called_once_with(
            users_repository=mock_users_repo_cls.return_value,
            experience_repository=mock_experience_repo_cls.return_value,
            training_repository=mock_training_repo_cls.return_value,
            profile_mapper=mock_profile_mapper_cls.return_value,
            user_emails_repository=mock_user_emails_repo_cls.return_value,
        )
        # Assert that the builder's internal attributes are the created mock instances
        self.assertEqual(builder.users_repository, mock_users_repo_cls.return_value)
        self.assertEqual(
            builder.experience_repository, mock_experience_repo_cls.return_value
        )
        self.assertEqual(
            builder.training_repository, mock_training_repo_cls.return_value
        )
        self.assertEqual(builder.profile_mapper, mock_profile_mapper_cls.return_value)
        self.assertEqual(
            builder.profile_query_service, mock_profile_query_service_cls.return_value
        )
        self.assertEqual(builder.logger, mock_logger)
        self.assertEqual(builder.redis_client, mock_redis_client)
        self.assertEqual(builder.gerrit_client, mock_gerrit_client)
        self.assertEqual(builder.graph_client, mock_graph_client)
        self.assertEqual(
            builder.google_workspaceevents_client, mock_google_workspaceevents_client
        )
        self.assertEqual(builder.retry_utils, mock_retry_utils_instance)
        self.assertEqual(
            builder.json_schema_validator, mock_json_schema_validator_instance
        )
        self.assertEqual(builder.microsoft_service, mock_microsoft_service.return_value)
        self.assertEqual(
            builder.microsoft_chat_subscription_service,
            mock_microsoft_chat_subscription_service.return_value,
        )
        self.assertEqual(builder.google_client, mock_google_client_instance)
        self.assertEqual(
            builder.google_workspaceevents_client, mock_google_workspaceevents_client
        )
        self.assertEqual(builder.google_chat_client, mock_google_chat_client)
        self.assertEqual(builder.google_people_client, mock_google_people_client)
        self.assertEqual(
            builder.google_chat_messages_utils,
            mock_google_chat_messages_utils.return_value,
        )
        self.assertEqual(
            builder.google_chat_processor_service,
            mock_google_chat_processor_service.return_value,
        )
        self.assertEqual(builder.google_service, mock_google_service.return_value)
        self.assertEqual(
            builder.google_chat_subscription_service,
            mock_google_chat_subscription_service.return_value,
        )
        self.assertEqual(
            builder.notification_controller, mock_notification_controller.return_value
        )
        self.assertEqual(builder.date_time_util, mock_date_time_util_cls.return_value)
        self.assertEqual(
            builder.microsoft_chat_message_util,
            mock_microsoft_chat_message_util_cls.return_value,
        )
        self.assertEqual(
            builder.gerrit_processor_service,
            mock_gerrit_processor_service_cls.return_value,
        )
        self.assertEqual(
            builder.microsoft_member_sync_service,
            mock_microsoft_member_sync_service_cls.return_value,
        )
        self.assertEqual(
            builder.employment_sync_service,
            mock_employment_sync_service_cls.return_value,
        )
        self.assertEqual(
            builder.microsoft_chat_history_sync_service,
            mock_microsoft_chat_history_sync_service_cls.return_value,
        )
        self.assertEqual(
            builder.google_calendar_sync_service,
            mock_google_calendar_sync_service_cls.return_value,
        )
        self.assertEqual(
            builder.historical_controller, mock_historical_controller_cls.return_value
        )
        self.assertEqual(
            builder.ldap_service,
            mock_ldap_service_cls.return_value,
        )
        self.assertEqual(
            builder.microsoft_chat_analytics_service,
            mock_microsoft_chat_analytics_service_cls.return_value,
        )
        self.assertEqual(
            builder.task_analytics_service,
            mock_task_analytics_service_cls.return_value,
        )
        self.assertEqual(
            builder.google_calendar_analytics_service,
            mock_google_calendar_analytics_service_cls.return_value,
        )
        self.assertEqual(
            builder.google_chat_analytics_service,
            mock_google_chat_analytics_service_cls.return_value,
        )
        self.assertEqual(builder.summary_service, mock_summary_service_cls.return_value)
        self.assertEqual(
            builder.internal_activity_controller,
            mock_internal_activity_controller_cls.return_value,
        )
        self.assertEqual(
            builder.microsoft_meeting_chat_topic_cache_service,
            mock_microsoft_meeting_chat_topic_cache_service_cls.return_value,
        )
        self.assertEqual(builder.jira_client, mock_jira_client)
        self.assertEqual(builder.jira_history_sync_service, mock_jira_history_service)
        self.assertEqual(
            builder.authentication_service, mock_authentication_service_cls.return_value
        )
        self.assertEqual(
            builder.authentication_controller,
            mock_authentication_controller_cls.return_value,
        )
        self.assertEqual(builder.users_repository, mock_users_repo_cls.return_value)
        self.assertEqual(
            builder.user_permissions_repository,
            mock_user_permissions_repo_cls.return_value,
        )
        self.assertEqual(
            builder.experience_repository, mock_experience_repo_cls.return_value
        )
        self.assertEqual(
            builder.training_repository, mock_training_repo_cls.return_value
        )
        self.assertEqual(
            builder.profile_query_service, mock_profile_query_service_cls.return_value
        )
        self.assertEqual(
            builder.profile_command_service,
            mock_profile_command_service_cls.return_value,
        )
        self.assertEqual(
            builder.profile_service,
            mock_profile_service_cls.return_value,
        )
        self.assertEqual(builder.database, mock_database_cls.return_value)
        self.assertEqual(
            builder.profile_controller, mock_profile_controller_cls.return_value
        )
        self.assertEqual(
            builder.mentorship_controller, mock_mentorship_controller_cls.return_value
        )
        # Neither GmailClient nor EmailConversationService is patched here, so
        # forgetting to pass the recruiting sender is a TypeError at build time.
        # These two assert it is the *right* variable: the client must own the
        # address it is asked to send as, and the conversation service must send
        # as that same address.
        self.assertTrue(builder.gmail_client.owns_address("recruiting@circlecat.org"))
        self.assertEqual(
            builder.email_conversation_service.sender_address,
            "recruiting@circlecat.org",
        )
        # One mailbox, two Send-As identities: the client must own both, or a
        # send from the notification address is silently rewritten by Gmail to
        # the mailbox owner and reported as success.
        self.assertTrue(builder.gmail_client.owns_address("notification@circlecat.org"))
        self.assertEqual(
            builder.notification_sender_address, "notification@circlecat.org"
        )
        # The notification email service must be constructed with the
        # notification address, not the recruiting one -- GmailClient.owns_address
        # cannot catch a mixup since the recruiting address is owned too.
        self.assertEqual(
            builder.notification_email_service.sender_address,
            "notification@circlecat.org",
        )
        self.assertNotEqual(
            builder.notification_email_service.sender_address,
            "recruiting@circlecat.org",
        )
        # The three services must receive the dispatcher, not the repository:
        # their own tests inject a dispatcher double, so a builder that passes
        # the repository instead fails nowhere until the first real
        # notification write.
        self.assertIs(
            builder.job_service.notification_repository,
            builder.notification_repository,
        )
        self.assertIs(
            builder.application_service.notification_repository,
            builder.notification_repository,
        )
        self.assertIs(
            builder.board_service.notification_repository,
            builder.notification_repository,
        )
        # One evaluator-eligibility rule: submit's default-assignee check and
        # the board's manual-assignment validation must read the same object,
        # so ApplicationAccess has to exist before ApplicationService is built.
        self.assertIs(
            builder.application_service.application_access,
            builder.application_access,
        )
        self.assertIs(
            builder.board_service.application_access,
            builder.application_access,
        )

        # The account console. BlockService is built after
        # interview_scheduling_service, not next to the permission controller:
        # it needs that service, and a builder reading a not-yet-assigned
        # attribute fails at startup, where no test would be looking.
        self.assertIsNotNone(builder.user_account_controller)
        self.assertIsNotNone(builder.block_controller)
        self.assertIs(
            builder.block_service._interview_scheduling,
            builder.interview_scheduling_service,
        )
        # Block requests run through the shared approval service; the
        # handler is registered late because it needs the scheduling service.
        self.assertIs(builder.block_service._approvals, builder.approval_service)
        self.assertIs(builder.user_account_service._approvals, builder.approval_service)
        self.assertIs(
            builder.approval_service.handler_for("block_user"),
            builder.block_user_handler,
        )
        self.assertIs(
            builder.block_user_handler._interview_scheduling,
            builder.interview_scheduling_service,
        )
        self.assertIs(
            builder.block_service._mentorship, builder.mentorship_block_service
        )
        self.assertIs(
            builder.block_user_handler._mentorship, builder.mentorship_block_service
        )
        self.assertIs(
            builder.mentorship_block_service.meeting_service, builder.meeting_service
        )

        # Inbox threads: one sweeping handler, the other Inbox contexts only sync.
        registry = builder.email_context_registry
        self.assertIs(
            registry.get(ContextType.MENTORSHIP_INBOX), builder.inbox_sync_handler
        )
        self.assertIs(registry.get(ContextType.APPLICATION), builder.email_sync_service)
        for context_type in (ContextType.RECRUITING_INBOX, ContextType.INQUIRIES_INBOX):
            alias = registry.get(context_type)
            self.assertIs(alias._handler, builder.inbox_sync_handler)
        self.assertIs(builder.inbox_sync_handler._notifier, builder.inbox_notifier)
        self.assertIs(builder.inbox_notifier._services, builder.thread_service_resolver)
        # A person's round threads tell mentorship, not the Inbox.
        self.assertNotIn(ContextType.ACTIVITY, INBOX_CONTEXT_TYPES)
        self.assertIsNot(registry.get(ContextType.ACTIVITY), builder.inbox_sync_handler)
        self.assertIs(
            registry.get(ContextType.ACTIVITY), builder.participant_email_sync_handler
        )
        self.assertIs(
            builder.participant_email_sync_handler._notifier,
            builder.participant_email_notifier,
        )
        self.assertEqual(
            builder.participant_email_sync_handler._context_types,
            [ContextType.ACTIVITY],
        )
        self.assertIs(
            builder.participant_email_service._person_email,
            builder.person_email_service,
        )


if __name__ == "__main__":
    main()
