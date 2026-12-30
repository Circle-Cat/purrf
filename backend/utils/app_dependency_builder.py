import os
from concurrent.futures import ThreadPoolExecutor
from backend.common.logger import get_logger
from backend.utils.retry_utils import RetryUtils
from backend.common.email_sending import email_sending_enabled
from backend.common.redis_client import RedisClient
from backend.common.google_client import GoogleClient
from backend.common.jira_client import JiraClient
from backend.service.google_service import GoogleService
from backend.common.microsoft_graph_service_client import MicrosoftGraphServiceClient
from backend.common.json_schema_validator import JsonSchemaValidator
from backend.common.gerrit_client import GerritClient
from backend.common.matching_job_client import MatchingJobClient
from backend.common.kit_client import KitClient
from backend.service.microsoft_service import MicrosoftService
from backend.notification_management.microsoft_chat_subscription_service import (
    MicrosoftChatSubscriptionService,
)
from backend.notification_management.google_chat_subscription_service import (
    GoogleChatSubscriptionService,
)

from backend.notification_management.chat_subscription_check_service import (
    ChatSubscriptionCheckService,
)
from backend.notification_management.notification_controller import (
    NotificationController,
)
from backend.utils.chat_message_store import ChatMessageStore
from backend.utils.google_chat_message_utils import GoogleChatMessagesUtils
from backend.utils.microsoft_chat_message_util import MicrosoftChatMessageUtil
from backend.utils.date_time_util import DateTimeUtil
from backend.consumers.google_chat_processor_service import GoogleChatProcessorService
from backend.consumers.gerrit_processor_service import GerritProcessorService
from backend.consumers.pubsub_push_controller import PubSubPushController
from backend.consumers.pubsub_push_service import PubSubPushService
from backend.historical_data.historical_controller import HistoricalController
from backend.leave.employment_sync_service import EmploymentSyncService
from backend.historical_data.microsoft_member_sync_service import (
    MicrosoftMemberSyncService,
)
from backend.historical_data.google_calendar_sync_service import (
    GoogleCalendarSyncService,
)
from backend.historical_data.gerrit_sync_service import GerritSyncService
from backend.internal_activity_service.ldap_service import LdapService
from backend.internal_activity_service.task_analytics_service import (
    TaskAnalyticsService,
)
from backend.internal_activity_service.google_calendar_analytics_service import (
    GoogleCalendarAnalyticsService,
)
from backend.internal_activity_service.internal_activity_controller import (
    InternalActivityController,
)
from backend.internal_activity_service.microsoft_chat_analytics_service import (
    MicrosoftChatAnalyticsService,
)
from backend.internal_activity_service.microsoft_meeting_chat_topic_cache_service import (
    MicrosoftMeetingChatTopicCacheService,
)
from backend.historical_data.microsoft_chat_history_sync_service import (
    MicrosoftChatHistorySyncService,
)
from backend.historical_data.jira_history_sync_service import JiraHistorySyncService
from backend.historical_data.jira_weekly_counter import JiraWeeklyCounter
from backend.historical_data.meeting_weekly_counter import MeetingWeeklyCounter
from backend.historical_data.chat_weekly_counter import ChatWeeklyCounter
from backend.repository.chat_weekly_stats_repository import ChatWeeklyStatsRepository
from backend.repository.meeting_weekly_stats_repository import (
    MeetingWeeklyStatsRepository,
)
from backend.repository.issue_weekly_stats_repository import (
    IssueWeeklyStatsRepository,
)
from backend.service.jira_search_service import JiraSearchService
from backend.internal_activity_service.google_chat_analytics_service import (
    GoogleChatAnalyticsService,
)
from backend.internal_activity_service.summary_service import SummaryService
from backend.internal_activity_service.activity_query_cache import (
    ActivityQueryCache,
)
from backend.common.environment_constants import (
    EXPECTED_GOOGLE_CHAT_SPACES,
    EXPECTED_TEAMS_CHATS,
    GOOGLE_CHAT_EVENTS_TOPIC,
    TEAMS_CHAT_NOTIFICATION_URL,
    GMAIL_SENDER_RECRUITING,
    GMAIL_SENDER_NOTIFICATION,
    GMAIL_WATCH_TOPIC,
    JIRA_SERVER,
    JIRA_USER,
    MENTORSHIP_CALENDAR_ID,
    INTERVIEW_CALENDAR_ID,
    ACTIVITY_CALENDAR_IDS,
    MATCHER_JOB_SUBS,
    NOTIFICATION_PUSHER_SUBS,
    NOTIFICATION_TOPIC,
    USER_EMAIL,
)
from backend.historical_data.google_chat_history_sync_service import (
    GoogleChatHistorySyncService,
)
from backend.utils.fast_app_factory import FastAppFactory
from backend.authentication.authentication_controller import AuthenticationController
from backend.authentication.authentication_service import AuthenticationService
from backend.authentication.email_management_service import EmailManagementService
from backend.authentication.email_management_controller import (
    EmailManagementController,
)
from backend.admin.permission_admin_service import PermissionAdminService
from backend.admin.block_controller import BlockController
from backend.admin.block_service import BlockService
from backend.admin.block_user_handler import BlockUserHandler
from backend.admin.permission_admin_controller import PermissionAdminController
from backend.admin.user_account_controller import UserAccountController
from backend.admin.user_account_service import UserAccountService
from backend.repository.job_repository import JobRepository
from backend.repository.event_repository import EventRepository
from backend.repository.notification_repository import NotificationRepository
from backend.repository.application_repository import ApplicationRepository
from backend.repository.application_assignment_repository import (
    ApplicationAssignmentRepository,
)
from backend.repository.application_interview_repository import (
    ApplicationInterviewRepository,
)
from backend.repository.application_comment_repository import (
    ApplicationCommentRepository,
)
from backend.repository.application_comment_mention_repository import (
    ApplicationCommentMentionRepository,
)
from backend.repository.application_submission_repository import (
    ApplicationSubmissionRepository,
)
from backend.repository.evaluation_repository import EvaluationRepository
from backend.repository.application_draft_repository import (
    ApplicationDraftRepository,
)
from backend.recruiting.recruiting_mapper import RecruitingMapper
from backend.recruiting.job_service import JobService
from backend.recruiting.recruiting_controller import RecruitingController
from backend.recruiting.resume_storage import ResumeStorage
from backend.recruiting.application_service import ApplicationService
from backend.recruiting.application_draft_service import ApplicationDraftService
from backend.recruiting.application_controller import ApplicationController
from backend.recruiting.application_access import ApplicationAccess
from backend.recruiting.board_service import BoardService
from backend.recruiting.email_sync_service import EmailSyncService
from backend.recruiting.board_controller import BoardController
from backend.recruiting.interview_scheduling_service import InterviewSchedulingService
from backend.recruiting.evaluation_service import EvaluationService
from backend.recruiting.evaluation_controller import EvaluationController
from backend.recruiting.audit_service import AuditService
from backend.recruiting.audit_controller import AuditController
from backend.repository.leave_holiday_repository import LeaveHolidayRepository
from backend.leave.leave_calendar_service import LeaveCalendarService
from backend.leave.leave_calendar_controller import LeaveCalendarController
from backend.leave.leave_adjustment_service import LeaveAdjustmentService
from backend.leave.leave_admin_controller import LeaveAdminController
from backend.leave.leave_balance_service import LeaveBalanceService
from backend.leave.leave_balance_controller import LeaveBalanceController
from backend.training.content_host import app_origin_set, resolve_content_host
from backend.training.training_admin_controller import TrainingAdminController
from backend.training.training_assignment_service import TrainingAssignmentService
from backend.training.training_audience_service import TrainingAudienceService
from backend.training.training_content_controller import TrainingContentController
from backend.training.training_content_service import TrainingContentService
from backend.training.training_course_service import TrainingCourseService
from backend.training.training_package_service import TrainingPackageService
from backend.training.training_progress_service import TrainingProgressService
from backend.training.training_storage import CONCURRENT_READS, TrainingStorage
from backend.leave.leave_engine_service import LeaveEngineService
from backend.leave.leave_job_controller import LeaveJobController
from backend.code_activity.code_activity_controller import CodeActivityController
from backend.code_activity.code_activity_service import CodeActivityService
from backend.code_activity.github_identity_service import GitHubIdentityService
from backend.code_activity.github_sync_controller import GitHubSyncController
from backend.code_activity.github_sync_service import GitHubSyncService
from backend.common.github_client import GitHubClient
from backend.common.linear_client import LinearClient
from backend.historical_data.linear_issues import LinearIssues
from backend.historical_data.linear_sync_controller import LinearSyncController
from backend.historical_data.linear_sync_service import LinearSyncService
from backend.repository.code_weekly_stats_repository import (
    CodeWeeklyStatsRepository,
)
from backend.leave.annual_allowance import AnnualAllowance
from backend.leave.annual_grant_service import AnnualGrantService
from backend.leave.leave_request_handler import LeaveRequestHandler
from backend.leave.leave_request_service import LeaveRequestService
from backend.leave.leave_request_controller import LeaveRequestController
from backend.repository.leave_request_repository import LeaveRequestRepository
from backend.leave.leave_participants import LeaveParticipantResolver
from backend.repository.leave_ledger_repository import LeaveLedgerRepository
from backend.recruiting.notification_service import RecruitingNotificationService
from backend.recruiting.notification_controller import RecruitingNotificationController
from backend.onboarding_guide.guide_progress_controller import (
    GuideProgressController,
)
from backend.onboarding_guide.guide_progress_service import GuideProgressService
from backend.repository.user_guide_progress_repository import (
    UserGuideProgressRepository,
)
from backend.communication.notification_email_service import NotificationEmailService
from backend.notification_management.notification_teams_service import (
    build_notification_teams_service,
)
from backend.notification_management.notification_event_email_service import (
    NotificationEventEmailService,
)
from backend.recruiting.notification_links import link_for
from backend.notification_management.delivery_service import DeliveryService
from backend.notification_management.delivery_controller import (
    NotificationDeliveryController,
)
from backend.common.environment_constants import (
    CHAT_MESSAGES_BUCKET,
    RESUME_BUCKET,
    APP_ORIGINS,
    MATCHER_JOB_RESOURCE,
    TRAINING_BUCKET,
    TRAINING_CONTENT_HOST,
    TRAINING_TOKEN_SIGNING_KEY,
)
from backend.common.auth0_client import Auth0Client
from backend.repository.users_repository import UsersRepository
from backend.repository.user_identities_repository import UserIdentitiesRepository
from backend.repository.user_emails_repository import UserEmailsRepository
from backend.repository.email_thread_repository import EmailThreadRepository
from backend.repository.email_message_repository import EmailMessageRepository
from backend.common.gmail_client import GmailClient
from backend.communication.email_conversation_service import EmailConversationService
from backend.communication.person_email_service import PersonEmailService
from backend.communication.email_context_registry import EmailContextRegistry
from backend.communication.inbox_aliases import InboxAliases
from backend.communication.inbox_controller import InboxController
from backend.communication.inbox_service import InboxThreadService
from backend.communication.inbox_router import InboxRouter
from backend.communication.inbox_notifier import InboxNotifier
from backend.communication.inbox_sync_handler import (
    INBOX_CONTEXT_TYPES,
    InboxSyncHandler,
)
from backend.communication.thread_service import ThreadServiceResolver
from backend.communication.gmail_push_controller import GmailPushController
from backend.communication.gmail_push_service import GmailPushService
from backend.communication.gmail_maintenance_service import GmailMaintenanceService
from backend.communication.gmail_sync_controller import GmailSyncController
from backend.communication.gmail_sync_service import GmailSyncService
from backend.ops.ops_alert_service import OpsAlertService
from backend.repository.gmail_sync_state_repository import GmailSyncStateRepository
from backend.common.communication_enums import ContextType
from backend.communication.meeting_scheduling_service import MeetingSchedulingService
from backend.repository.approval_request_repository import (
    ApprovalRequestRepository,
)
from backend.repository.mentorship_participant_note_repository import (
    MentorshipParticipantNoteRepository,
)
from backend.approval.approval_service import ApprovalService
from backend.mentorship.publish_matching_handler import PublishMatchingHandler
from backend.mentorship.exempt_matching_handler import ExemptMatchingHandler
from backend.mentorship.end_pair_handler import EndPairHandler
from backend.mentorship.withdraw_participant_handler import (
    WithdrawParticipantHandler,
)
from backend.mentorship.mark_participant_handler import (
    MarkNoShowHandler,
    MarkRedFlagHandler,
)
from backend.mentorship.mentorship_block_service import MentorshipBlockService
from backend.mentorship.open_participation_service import OpenParticipationService
from backend.mentorship.mentorship_approval_service import MentorshipApprovalService
from backend.recruiting.job_review_handler import JobReviewHandler
from backend.repository.user_permissions_repository import UserPermissionsRepository
from backend.repository.experience_repository import ExperienceRepository
from backend.repository.training_course_repository import (
    TrainingCourseRepository,
)
from backend.repository.training_progress_repository import (
    TrainingProgressRepository,
)
from backend.repository.training_course_package_repository import (
    TrainingCoursePackageRepository,
)
from backend.repository.training_audience_repository import (
    TrainingAudienceRepository,
)
from backend.repository.training_repository import TrainingRepository
from backend.repository.mentorship_round_repository import MentorshipRoundRepository
from backend.repository.mentorship_pairs_repository import MentorshipPairsRepository
from backend.repository.mentorship_meeting_repository import (
    MentorshipMeetingRepository,
)
from backend.repository.mentorship_round_participants_repository import (
    MentorshipRoundParticipantsRepository,
)
from backend.repository.preferences_repository import PreferencesRepository
from backend.mentorship.mentorship_mapper import MentorshipMapper
from backend.mentorship.mentorship_controller import MentorshipController
from backend.mentorship.mentorship_admin_service import MentorshipAdminService
from backend.mentorship.matching_payload_service import MatchingPayloadService
from backend.mentorship.matching_run_read_service import MatchingRunReadService
from backend.mentorship.matching_draft_service import MatchingDraftService
from backend.mentorship.matching_run_service import MatchingRunService
from backend.mentorship.matching_eligibility_service import MatchingEligibilityService
from backend.mentorship.matching_run_complete_controller import (
    MatchingRunCompleteController,
)
from backend.mentorship.matching_run_complete_service import (
    MatchingRunCompleteService,
)
from backend.mentorship.matching_storage import MatchingStorage
from backend.mentorship.mentorship_admin_controller import MentorshipAdminController
from backend.mentorship.participant_email_notifier import ParticipantEmailNotifier
from backend.mentorship.participant_email_service import (
    MentorshipParticipantEmailPolicy,
    ParticipantEmailService,
)
from backend.mentorship.mentorship_email_controller import MentorshipEmailController
from backend.mentorship.mentorship_email_service import MentorshipEmailService
from backend.mentorship.mentorship_email_prepare_service import (
    MentorshipEmailPrepareService,
)
from backend.mentorship.notification_mark_service import NotificationMarkService
from backend.repository.mentorship_email_repository import MentorshipEmailRepository
from backend.mentorship.rounds_service import RoundsService
from backend.mentorship.participation_service import ParticipationService
from backend.mentorship.registration_service import RegistrationService
from backend.mentorship.meeting_service import MeetingService
from backend.mentorship.meet_attendance_service import MeetAttendanceService
from backend.mentorship.mentorship_admission_service import (
    MentorshipAdmissionService,
)
from backend.mentorship.onboarding_training_service import OnboardingTrainingService
from backend.profile.profile_query_service import ProfileQueryService
from backend.profile.profile_command_service import ProfileCommandService
from backend.profile.profile_mapper import ProfileMapper
from backend.profile.profile_service import ProfileService
from backend.common.database import Database
from backend.profile.profile_controller import ProfileController
from backend.user_identity.internal_onboarding_training import (
    InternalOnboardingTrainingService,
)
from backend.user_identity.user_identity_service import UserIdentityService
from backend.common.launchdarkly_client import LaunchDarklyClient
from backend.service.launchdarkly_service import LaunchDarklyService


class AppDependencyBuilder:
    """
    A builder class responsible for constructing all service and controller dependencies
    used throughout the application.

    This class acts as a centralized place for wiring together core infrastructure such as:
    - Logging
    - Redis client
    - Microsoft Graph client
    - Business services (e.g. MicrosoftService, MicrosoftChatService)
    - HTTP API controllers (e.g. HistoryController, InternalActivityController)

    Example:
        builder = AppDependencyBuilder()
        app = create_app(notification_controller = builder.notification_controller)
    """

    def __init__(self):
        jira_server = os.getenv(JIRA_SERVER)
        jira_user = os.getenv(JIRA_USER)

        # Each scenario writes to its own per-environment Calendar container.
        # Missing values fail here, at startup: a service falling back to the
        # impersonated account's primary calendar is exactly what lets one
        # environment's delete or reschedule reach another environment's event.
        mentorship_calendar_id = os.getenv(MENTORSHIP_CALENDAR_ID)
        if not mentorship_calendar_id:
            raise ValueError(f"Missing environment variable: {MENTORSHIP_CALENDAR_ID}")
        interview_calendar_id = os.getenv(INTERVIEW_CALENDAR_ID)
        if not interview_calendar_id:
            raise ValueError(f"Missing environment variable: {INTERVIEW_CALENDAR_ID}")

        # The fully qualified Pub/Sub topic publish_on_commit publishes to.
        # Missing this must fail at startup, not silently no-op every publish
        # for the life of the process.
        notification_topic_path = os.getenv(NOTIFICATION_TOPIC)
        if not notification_topic_path:
            raise ValueError(f"Missing environment variable: {NOTIFICATION_TOPIC}")

        notification_pusher_subs = frozenset(
            sub.strip()
            for sub in (os.getenv(NOTIFICATION_PUSHER_SUBS) or "").split(",")
            if sub.strip()
        )
        matcher_job_subs = frozenset(
            sub.strip()
            for sub in (os.getenv(MATCHER_JOB_SUBS) or "").split(",")
            if sub.strip()
        )

        # No presence check here: GoogleClient already validates USER_EMAIL and
        # raises before this point, so repeating it would just be noise.
        user_email = os.getenv(USER_EMAIL)

        self.logger = get_logger()

        # False on test and staging: no email leaves them. Unset (prod) is on.
        self.email_sending_enabled = email_sending_enabled()
        self.retry_utils = RetryUtils()

        self.launchdarkly_client = LaunchDarklyClient(logger=self.logger)
        self.launchdarkly_service = LaunchDarklyService(
            logger=self.logger,
            launchdarkly_client=self.launchdarkly_client,
        )

        # The Gerrit server is gone. Without its settings the client is absent;
        # collection stays off there, so nothing asks for it.
        try:
            self.gerrit_client = GerritClient()
        except ValueError as error:
            self.logger.warning("Gerrit client disabled: %s", error)
            self.gerrit_client = None
        # Without GitHub App credentials the client is absent and the sync
        # endpoint answers 503 instead of the whole app failing to start.
        try:
            self.github_client = GitHubClient(logger=self.logger)
        except ValueError as error:
            self.logger.warning("GitHub disabled: %s", error)
            self.github_client = None
        # Likewise for Linear.
        try:
            self.linear_client = LinearClient(logger=self.logger)
        except ValueError as error:
            self.logger.warning("Linear disabled: %s", error)
            self.linear_client = None
        self.redis_client = RedisClient(
            logger=self.logger,
            retry_utils=self.retry_utils,
        ).get_redis_client()
        self.graph_client = MicrosoftGraphServiceClient().get_graph_service_client
        self.google_client = GoogleClient(
            logger=self.logger,
            retry_utils=self.retry_utils,
        )
        self.json_schema_validator = JsonSchemaValidator(logger=self.logger)
        self.google_workspaceevents_client = (
            self.google_client.create_workspaceevents_client()
        )
        self.notification_publisher_client = (
            self.google_client.create_publisher_client()
        )
        self.notification_topic_path = notification_topic_path
        self.notification_pusher_subs = notification_pusher_subs
        self.google_chat_client = self.google_client.create_chat_client()
        self.google_people_client = self.google_client.create_people_client()
        # Constructed, not connected: the services below open the connection on
        # the first call that needs Jira. Missing configuration still fails
        # here, at startup.
        self.jira_client = JiraClient(
            jira_server=jira_server,
            jira_user=jira_user,
            logger=self.logger,
            retry_utils=self.retry_utils,
        )
        self.google_calendar_client = self.google_client.create_calendar_client()
        self.google_reports_client = self.google_client.create_reports_client()
        self.meet_spaces_client = self.google_client.create_meet_spaces_client()
        self.meet_conference_records_client = (
            self.google_client.create_meet_conference_records_client()
        )

        self.microsoft_service = MicrosoftService(
            logger=self.logger,
            graph_service_client=self.graph_client,
            retry_utils=self.retry_utils,
        )
        self.microsoft_chat_subscription_service = MicrosoftChatSubscriptionService(
            logger=self.logger,
            redis_client=self.redis_client,
            microsoft_service=self.microsoft_service,
        )
        self.google_chat_subscription_service = GoogleChatSubscriptionService(
            logger=self.logger,
            retry_utils=self.retry_utils,
            google_workspaceevents_client=self.google_workspaceevents_client,
        )
        self.chat_subscription_check_service = ChatSubscriptionCheckService(
            logger=self.logger,
            microsoft_service=self.microsoft_service,
            google_workspaceevents_client=self.google_workspaceevents_client,
            retry_utils=self.retry_utils,
            expected_teams_chats=[
                chat.strip()
                for chat in (os.getenv(EXPECTED_TEAMS_CHATS) or "").split(",")
                if chat.strip()
            ],
            expected_google_chat_spaces=[
                space.strip()
                for space in (os.getenv(EXPECTED_GOOGLE_CHAT_SPACES) or "").split(",")
                if space.strip()
            ],
            teams_notification_url=os.getenv(TEAMS_CHAT_NOTIFICATION_URL) or "",
            google_chat_events_topic=os.getenv(GOOGLE_CHAT_EVENTS_TOPIC) or "",
        )
        self.notification_controller = NotificationController(
            microsoft_chat_subscription_service=self.microsoft_chat_subscription_service,
            google_chat_subscription_service=self.google_chat_subscription_service,
            chat_subscription_check_service=self.chat_subscription_check_service,
        )
        self.date_time_util = DateTimeUtil(logger=self.logger)
        self.chat_message_store = ChatMessageStore(os.getenv(CHAT_MESSAGES_BUCKET))
        self.microsoft_chat_message_util = MicrosoftChatMessageUtil(
            logger=self.logger,
            redis_client=self.redis_client,
            microsoft_service=self.microsoft_service,
            date_time_util=self.date_time_util,
            retry_utils=self.retry_utils,
            chat_message_store=self.chat_message_store,
        )
        self.gerrit_sync_service = GerritSyncService(
            logger=self.logger,
            redis_client=self.redis_client,
            gerrit_client=self.gerrit_client,
            retry_utils=self.retry_utils,
            date_time_util=self.date_time_util,
        )
        self.google_chat_messages_utils = GoogleChatMessagesUtils(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            chat_message_store=self.chat_message_store,
        )
        self.google_service = GoogleService(
            logger=self.logger,
            google_chat_client=self.google_chat_client,
            google_people_client=self.google_people_client,
            google_workspaceevents_client=self.google_workspaceevents_client,
            retry_utils=self.retry_utils,
            google_calendar_client=self.google_calendar_client,
            meet_spaces_client=self.meet_spaces_client,
            meet_conference_records_client=self.meet_conference_records_client,
        )
        self.google_chat_processor_service = GoogleChatProcessorService(
            logger=self.logger,
            google_chat_messages_utils=self.google_chat_messages_utils,
            google_service=self.google_service,
        )
        self.gerrit_processor_service = GerritProcessorService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            date_time_util=self.date_time_util,
            gerrit_client=self.gerrit_client,
        )

        self.microsoft_member_sync_service = MicrosoftMemberSyncService(
            logger=self.logger,
            redis_client=self.redis_client,
            microsoft_service=self.microsoft_service,
            retry_utils=self.retry_utils,
        )
        # Hoisted above the employment sync, which records a level change on
        # the ledger and so needs both a session and a way to resolve an ldap to
        # an account. Database() validates the URL and builds the engine;
        # connections are opened lazily, so its position here costs nothing, and
        # the repositories are stateless.
        self.database = Database(echo=False)
        self.users_repository = UsersRepository()
        self.user_emails_repository = UserEmailsRepository()
        self.leave_ledger_repository = LeaveLedgerRepository()
        self.leave_request_repository = LeaveRequestRepository()
        self.user_permissions_repository = UserPermissionsRepository()
        self.leave_participant_resolver = LeaveParticipantResolver(
            logger=self.logger,
            user_emails_repository=self.user_emails_repository,
            users_repository=self.users_repository,
        )
        self.annual_grant_service = AnnualGrantService(
            logger=self.logger,
            database=self.database,
            leave_ledger_repository=self.leave_ledger_repository,
            leave_request_repository=self.leave_request_repository,
            participant_resolver=self.leave_participant_resolver,
        )
        self.employment_sync_service = EmploymentSyncService(
            logger=self.logger,
            redis_client=self.redis_client,
            microsoft_service=self.microsoft_service,
            retry_utils=self.retry_utils,
            database=self.database,
            leave_ledger_repository=self.leave_ledger_repository,
            participant_resolver=self.leave_participant_resolver,
            user_permissions_repository=self.user_permissions_repository,
            leave_request_repository=self.leave_request_repository,
            annual_grant_service=self.annual_grant_service,
        )
        self.microsoft_chat_history_sync_service = MicrosoftChatHistorySyncService(
            logger=self.logger,
            microsoft_service=self.microsoft_service,
            microsoft_chat_message_util=self.microsoft_chat_message_util,
        )
        self.jira_search_service = JiraSearchService(
            logger=self.logger,
            jira_client=self.jira_client,
            retry_utils=self.retry_utils,
        )
        self.jira_history_sync_service = JiraHistorySyncService(
            logger=self.logger,
            redis_client=self.redis_client,
            jira_client=self.jira_client,
            jira_search_service=self.jira_search_service,
            date_time_util=self.date_time_util,
            retry_utils=self.retry_utils,
        )
        self.issue_weekly_stats_repository = IssueWeeklyStatsRepository()
        self.jira_weekly_counter = JiraWeeklyCounter(
            logger=self.logger,
            redis_client=self.redis_client,
            issue_weekly_stats_repository=self.issue_weekly_stats_repository,
            date_time_util=self.date_time_util,
        )
        self.meeting_weekly_stats_repository = MeetingWeeklyStatsRepository()
        self.meeting_weekly_counter = MeetingWeeklyCounter(
            logger=self.logger,
            redis_client=self.redis_client,
            meeting_weekly_stats_repository=self.meeting_weekly_stats_repository,
        )
        self.chat_weekly_stats_repository = ChatWeeklyStatsRepository()
        self.chat_weekly_counter = ChatWeeklyCounter(
            logger=self.logger,
            redis_client=self.redis_client,
            chat_weekly_stats_repository=self.chat_weekly_stats_repository,
        )
        self.ldap_service = LdapService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
        )
        self.google_calendar_sync_service = GoogleCalendarSyncService(
            logger=self.logger,
            redis_client=self.redis_client,
            google_calendar_client=self.google_calendar_client,
            google_reports_client=self.google_reports_client,
            retry_utils=self.retry_utils,
            google_service=self.google_service,
            bot_account_email=user_email,
            activity_calendar_ids=[
                calendar_id.strip()
                for calendar_id in (os.getenv(ACTIVITY_CALENDAR_IDS) or "").split(",")
                if calendar_id.strip()
            ],
        )
        self.google_chat_history_sync_service = GoogleChatHistorySyncService(
            logger=self.logger,
            google_service=self.google_service,
            google_chat_message_utils=self.google_chat_messages_utils,
        )
        self.activity_query_cache = ActivityQueryCache(logger=self.logger)
        self.historical_controller = HistoricalController(
            logger=self.logger,
            microsoft_member_sync_service=self.microsoft_member_sync_service,
            microsoft_chat_history_sync_service=self.microsoft_chat_history_sync_service,
            jira_history_sync_service=self.jira_history_sync_service,
            google_calendar_sync_service=self.google_calendar_sync_service,
            date_time_utils=self.date_time_util,
            gerrit_sync_service=self.gerrit_sync_service,
            google_chat_history_sync_service=self.google_chat_history_sync_service,
            employment_sync_service=self.employment_sync_service,
            activity_query_cache=self.activity_query_cache,
            jira_weekly_counter=self.jira_weekly_counter,
            meeting_weekly_counter=self.meeting_weekly_counter,
            chat_weekly_counter=self.chat_weekly_counter,
            database=self.database,
        )
        self.microsoft_chat_analytics_service = MicrosoftChatAnalyticsService(
            logger=self.logger,
            redis_client=self.redis_client,
            date_time_util=self.date_time_util,
            ldap_service=self.ldap_service,
            retry_utils=self.retry_utils,
            activity_query_cache=self.activity_query_cache,
            chat_weekly_stats_repository=self.chat_weekly_stats_repository,
        )
        self.microsoft_meeting_chat_topic_cache_service = (
            MicrosoftMeetingChatTopicCacheService(
                logger=self.logger,
                redis_client=self.redis_client,
                microsoft_service=self.microsoft_service,
                retry_utils=self.retry_utils,
            )
        )
        self.task_analytics_service = TaskAnalyticsService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            date_time_util=self.date_time_util,
            ldap_service=self.ldap_service,
            activity_query_cache=self.activity_query_cache,
            issue_weekly_stats_repository=self.issue_weekly_stats_repository,
            linear_issues=LinearIssues(self.redis_client, self.retry_utils),
        )
        self.google_calendar_analytics_service = GoogleCalendarAnalyticsService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            ldap_service=self.ldap_service,
            activity_query_cache=self.activity_query_cache,
            meeting_weekly_stats_repository=self.meeting_weekly_stats_repository,
        )
        self.google_chat_analytics_service = GoogleChatAnalyticsService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            date_time_util=self.date_time_util,
            google_service=self.google_service,
            ldap_service=self.ldap_service,
            activity_query_cache=self.activity_query_cache,
            chat_weekly_stats_repository=self.chat_weekly_stats_repository,
        )
        self.code_weekly_stats_repository = CodeWeeklyStatsRepository()
        self.code_activity_service = CodeActivityService(
            logger=self.logger,
            code_weekly_stats_repository=self.code_weekly_stats_repository,
            redis_client=self.redis_client,
            ldap_service=self.ldap_service,
            date_time_util=self.date_time_util,
        )
        self.code_activity_controller = CodeActivityController(
            code_activity_service=self.code_activity_service,
            database=self.database,
        )
        self.summary_service = SummaryService(
            ldap_service=self.ldap_service,
            microsoft_chat_analytics_service=self.microsoft_chat_analytics_service,
            google_calendar_analytics_service=self.google_calendar_analytics_service,
            google_chat_analytics_service=self.google_chat_analytics_service,
            task_analytics_service=self.task_analytics_service,
            code_activity_service=self.code_activity_service,
            date_time_util=self.date_time_util,
            user_emails_repository=self.user_emails_repository,
        )
        self.internal_activity_controller = InternalActivityController(
            ldap_service=self.ldap_service,
            microsoft_chat_analytics_service=self.microsoft_chat_analytics_service,
            microsoft_meeting_chat_topic_cache_service=self.microsoft_meeting_chat_topic_cache_service,
            task_analytics_service=self.task_analytics_service,
            google_calendar_analytics_service=self.google_calendar_analytics_service,
            date_time_util=self.date_time_util,
            google_chat_analytics_service=self.google_chat_analytics_service,
            summary_service=self.summary_service,
            launchdarkly_service=self.launchdarkly_service,
            database=self.database,
        )
        self.user_identities_repository = UserIdentitiesRepository()
        self.training_repository = TrainingRepository()
        self.training_course_repository = TrainingCourseRepository()
        self.training_course_package_repository = TrainingCoursePackageRepository()
        self.training_audience_repository = TrainingAudienceRepository()
        # Built here, next to its repositories, because both ApplicationService
        # and BoardService take it and are constructed further down.
        self.onboarding_training_service = OnboardingTrainingService(
            logger=self.logger,
            training_repository=self.training_repository,
            training_course_repository=self.training_course_repository,
            training_course_package_repository=self.training_course_package_repository,
        )
        # Every route into "this person is now an employee" runs the shared
        # absorb hook, so the courses employment owes are assigned there too.
        self.internal_onboarding_training_service = InternalOnboardingTrainingService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            onboarding_training_service=self.onboarding_training_service,
        )
        self.user_identity_service = UserIdentityService(
            logger=self.logger,
            users_repository=self.users_repository,
            user_identities_repository=self.user_identities_repository,
            user_emails_repository=self.user_emails_repository,
            user_permissions_repository=self.user_permissions_repository,
            internal_onboarding_training_service=(
                self.internal_onboarding_training_service
            ),
        )
        self.authentication_service = AuthenticationService(logger=self.logger)
        self.authentication_controller = AuthenticationController(
            user_emails_repository=self.user_emails_repository,
            database=self.database,
        )
        self.auth0_client = Auth0Client(logger=self.logger)
        self.email_management_service = EmailManagementService(
            auth0_client=self.auth0_client,
            user_emails_repository=self.user_emails_repository,
            user_identities_repository=self.user_identities_repository,
            user_permissions_repository=self.user_permissions_repository,
            users_repository=self.users_repository,
            internal_onboarding_training_service=(
                self.internal_onboarding_training_service
            ),
            logger=self.logger,
        )
        self.mentorship_round_repository = MentorshipRoundRepository()
        # Recruiting's three admission sites call this rather than the
        # training service directly, so that "what an admission means" --
        # training for both roles, an email for mentors -- lives in one place
        # instead of three mentor-only conditions inside recruiting.
        self.mentorship_admission_service = MentorshipAdmissionService(
            logger=self.logger,
            onboarding_training_service=self.onboarding_training_service,
            mentorship_round_repository=self.mentorship_round_repository,
        )
        self.mentorship_pairs_repository = MentorshipPairsRepository()
        self.mentorship_meeting_repository = MentorshipMeetingRepository()
        self.mentorship_round_participants_repo = (
            MentorshipRoundParticipantsRepository()
        )
        self.preferences_repository = PreferencesRepository()
        self.job_repository = JobRepository()
        self.application_repository = ApplicationRepository()
        self.mentorship_mapper = MentorshipMapper()
        self.rounds_service = RoundsService(
            mentorship_round_repository=self.mentorship_round_repository,
            mentorship_mapper=self.mentorship_mapper,
            mentorship_pairs_repository=self.mentorship_pairs_repository,
            mentorship_round_participants_repository=self.mentorship_round_participants_repo,
        )
        self.participation_service = ParticipationService(
            logger=self.logger,
            users_repository=self.users_repository,
            mentorship_pairs_repository=self.mentorship_pairs_repository,
            mentorship_round_participants_repo=self.mentorship_round_participants_repo,
            mentorship_round_repository=self.mentorship_round_repository,
            mentorship_mapper=self.mentorship_mapper,
            user_emails_repository=self.user_emails_repository,
        )
        self.registration_service = RegistrationService(
            logger=self.logger,
            preferences_repository=self.preferences_repository,
            mentorship_round_repository=self.mentorship_round_repository,
            mentorship_round_participants_repository=self.mentorship_round_participants_repo,
            participation_service=self.participation_service,
            mentorship_mapper=self.mentorship_mapper,
            onboarding_training_service=self.onboarding_training_service,
            application_repository=self.application_repository,
            users_repository=self.users_repository,
        )
        self.meeting_scheduling_service = MeetingSchedulingService(
            logger=self.logger,
            google_service=self.google_service,
            user_emails_repository=self.user_emails_repository,
        )
        self.meeting_service = MeetingService(
            logger=self.logger,
            mentorship_pairs_repository=self.mentorship_pairs_repository,
            mentorship_mapper=self.mentorship_mapper,
            users_repository=self.users_repository,
            meeting_scheduling_service=self.meeting_scheduling_service,
            mentorship_calendar_id=mentorship_calendar_id,
            mentorship_meeting_repository=self.mentorship_meeting_repository,
            mentorship_round_repository=self.mentorship_round_repository,
        )
        self.meet_attendance_service = MeetAttendanceService(
            logger=self.logger,
            google_service=self.google_service,
            mentorship_pairs_repository=self.mentorship_pairs_repository,
            mentorship_round_repository=self.mentorship_round_repository,
            users_repository=self.users_repository,
            user_identities_repository=self.user_identities_repository,
            user_emails_repository=self.user_emails_repository,
            mentorship_meeting_repository=self.mentorship_meeting_repository,
        )
        self.mentorship_controller = MentorshipController(
            rounds_service=self.rounds_service,
            participation_service=self.participation_service,
            registration_service=self.registration_service,
            meeting_service=self.meeting_service,
            launchdarkly_service=self.launchdarkly_service,
            database=self.database,
            meet_attendance_sync_service=self.meet_attendance_service,
        )
        self.mentorship_participant_note_repository = (
            MentorshipParticipantNoteRepository()
        )
        self.matching_eligibility_service = MatchingEligibilityService(
            participants_repository=self.mentorship_round_participants_repo,
            pairs_repository=self.mentorship_pairs_repository,
            rounds_repository=self.mentorship_round_repository,
            training_repository=self.training_repository,
            note_repository=self.mentorship_participant_note_repository,
            logger=self.logger,
        )
        # Nothing here needs self.database, so it is safe this early; the
        # matching run service takes a session per call like the rest.
        self.matching_payload_service = MatchingPayloadService(
            mentorship_round_participants_repository=self.mentorship_round_participants_repo,
            mentorship_pairs_repository=self.mentorship_pairs_repository,
            logger=self.logger,
        )
        self.matching_storage = MatchingStorage(
            redis_client=self.redis_client, logger=self.logger
        )
        self.matching_job_client = MatchingJobClient(
            os.getenv(MATCHER_JOB_RESOURCE), logger=self.logger
        )
        self.approval_request_repository = ApprovalRequestRepository()
        self.job_review_handler = JobReviewHandler(
            job_repository=self.job_repository,
            user_permissions_repository=self.user_permissions_repository,
        )
        self.publish_matching_handler = PublishMatchingHandler(
            matching_storage=self.matching_storage,
            pairs_repository=self.mentorship_pairs_repository,
            participants_repository=self.mentorship_round_participants_repo,
            note_repository=self.mentorship_participant_note_repository,
            users_repository=self.users_repository,
            rounds_repository=self.mentorship_round_repository,
            logger=self.logger,
            matching_eligibility_service=self.matching_eligibility_service,
        )
        self.exempt_matching_handler = ExemptMatchingHandler(
            matching_eligibility_service=self.matching_eligibility_service,
            rounds_repository=self.mentorship_round_repository,
            note_repository=self.mentorship_participant_note_repository,
            users_repository=self.users_repository,
            logger=self.logger,
            participants_repository=self.mentorship_round_participants_repo,
        )
        self.withdraw_participant_handler = WithdrawParticipantHandler(
            participants_repository=self.mentorship_round_participants_repo,
            pairs_repository=self.mentorship_pairs_repository,
            meeting_service=self.meeting_service,
            rounds_repository=self.mentorship_round_repository,
            note_repository=self.mentorship_participant_note_repository,
            users_repository=self.users_repository,
            logger=self.logger,
        )
        self.end_pair_handler = EndPairHandler(
            participants_repository=self.mentorship_round_participants_repo,
            pairs_repository=self.mentorship_pairs_repository,
            meeting_service=self.meeting_service,
            rounds_repository=self.mentorship_round_repository,
            note_repository=self.mentorship_participant_note_repository,
            users_repository=self.users_repository,
            logger=self.logger,
        )
        mark_dependencies = dict(
            participants_repository=self.mentorship_round_participants_repo,
            pairs_repository=self.mentorship_pairs_repository,
            rounds_repository=self.mentorship_round_repository,
            note_repository=self.mentorship_participant_note_repository,
            users_repository=self.users_repository,
            logger=self.logger,
        )
        self.mark_no_show_handler = MarkNoShowHandler(**mark_dependencies)
        self.mark_red_flag_handler = MarkRedFlagHandler(**mark_dependencies)
        self.approval_service = ApprovalService(
            approval_request_repository=self.approval_request_repository,
            user_permissions_repository=self.user_permissions_repository,
            users_repository=self.users_repository,
            logger=self.logger,
            handlers=[
                self.publish_matching_handler,
                self.exempt_matching_handler,
                self.withdraw_participant_handler,
                self.mark_no_show_handler,
                self.mark_red_flag_handler,
                self.end_pair_handler,
                self.job_review_handler,
            ],
        )
        self.mentorship_approval_service = MentorshipApprovalService(
            approval_service=self.approval_service,
            matching_storage=self.matching_storage,
            users_repository=self.users_repository,
            rounds_repository=self.mentorship_round_repository,
            pairs_repository=self.mentorship_pairs_repository,
            logger=self.logger,
        )
        self.kit_client = KitClient(logger=self.logger)
        self.mentorship_email_repository = MentorshipEmailRepository()
        self.mentorship_email_service = MentorshipEmailService(
            mentorship_email_repository=self.mentorship_email_repository,
            user_emails_repository=self.user_emails_repository,
            mentorship_round_repository=self.mentorship_round_repository,
            kit_client=self.kit_client,
            sender_address=os.getenv(GMAIL_SENDER_NOTIFICATION),
            logger=self.logger,
        )
        self.mentorship_admin_service = MentorshipAdminService(
            users_repository=self.users_repository,
            participants_repository=self.mentorship_round_participants_repo,
            rounds_repository=self.mentorship_round_repository,
            training_repository=self.training_repository,
            pairs_repository=self.mentorship_pairs_repository,
            mentorship_mapper=self.mentorship_mapper,
            logger=self.logger,
            mentorship_meeting_repository=self.mentorship_meeting_repository,
            application_repository=self.application_repository,
            matching_eligibility_service=self.matching_eligibility_service,
            mentorship_approval_service=self.mentorship_approval_service,
            note_repository=self.mentorship_participant_note_repository,
            approval_service=self.approval_service,
            mentorship_email_service=self.mentorship_email_service,
            meeting_service=self.meeting_service,
        )
        self.matching_run_service = MatchingRunService(
            matching_payload_service=self.matching_payload_service,
            matching_storage=self.matching_storage,
            matching_job_client=self.matching_job_client,
            matching_eligibility_service=self.matching_eligibility_service,
            approval_service=self.approval_service,
            users_repository=self.users_repository,
            logger=self.logger,
        )
        self.matching_run_read_service = MatchingRunReadService(
            matching_storage=self.matching_storage,
            users_repository=self.users_repository,
            approval_service=self.approval_service,
            logger=self.logger,
        )
        self.matching_draft_service = MatchingDraftService(
            matching_storage=self.matching_storage,
            users_repository=self.users_repository,
            approval_service=self.approval_service,
            logger=self.logger,
        )
        self.matching_run_complete_service = MatchingRunCompleteService(
            logger=self.logger,
            auth_service=self.authentication_service,
            matcher_job_subs=matcher_job_subs,
            matching_storage=self.matching_storage,
            mentorship_round_repository=self.mentorship_round_repository,
        )
        self.matching_run_complete_controller = MatchingRunCompleteController(
            matching_run_complete_service=self.matching_run_complete_service,
            database=self.database,
        )
        self.mentorship_email_prepare_service = MentorshipEmailPrepareService(
            database=self.database,
            mentorship_email_repository=self.mentorship_email_repository,
            mentorship_round_repository=self.mentorship_round_repository,
            kit_client=self.kit_client,
            logger=self.logger,
        )
        self.notification_mark_service = NotificationMarkService(
            note_repository=self.mentorship_participant_note_repository,
            participants_repository=self.mentorship_round_participants_repo,
            rounds_repository=self.mentorship_round_repository,
            users_repository=self.users_repository,
            mentorship_email_repository=self.mentorship_email_repository,
            logger=self.logger,
        )
        self.mentorship_email_controller = MentorshipEmailController(
            mentorship_email_service=self.mentorship_email_service,
            mentorship_email_prepare_service=self.mentorship_email_prepare_service,
            notification_mark_service=self.notification_mark_service,
            launchdarkly_service=self.launchdarkly_service,
            database=self.database,
        )
        self.experience_repository = ExperienceRepository()
        self.profile_mapper = ProfileMapper()
        self.profile_query_service = ProfileQueryService(
            users_repository=self.users_repository,
            experience_repository=self.experience_repository,
            training_repository=self.training_repository,
            profile_mapper=self.profile_mapper,
            user_emails_repository=self.user_emails_repository,
        )
        self.profile_command_service = ProfileCommandService(
            users_repository=self.users_repository,
            experience_repository=self.experience_repository,
            logger=self.logger,
        )
        self.github_identity_service = GitHubIdentityService(
            logger=self.logger,
            github_client=self.github_client,
            redis_client=self.redis_client,
        )
        self.profile_service = ProfileService(
            query_service=self.profile_query_service,
            command_service=self.profile_command_service,
            users_repository=self.users_repository,
            github_identity_service=self.github_identity_service,
            internal_onboarding_training_service=self.internal_onboarding_training_service,
        )
        self.profile_controller = ProfileController(
            profile_service=self.profile_service,
            database=self.database,
        )
        self.email_management_controller = EmailManagementController(
            email_management_service=self.email_management_service,
            database=self.database,
        )
        self.permission_admin_service = PermissionAdminService(
            self.users_repository,
            self.user_permissions_repository,
            self.user_emails_repository,
        )
        self.permission_admin_controller = PermissionAdminController(
            self.permission_admin_service,
            database=self.database,
        )
        self.notification_repository = NotificationRepository()
        self.event_repository = EventRepository()
        self.recruiting_mapper = RecruitingMapper()
        # Person-anchored email transport, needed by the notification email
        # channel below. GmailClient reads the GMAIL_* credentials from the
        # env itself (use placeholder values locally -- real secrets are only
        # needed to actually send/read mail).
        #
        # The From addresses are read here instead: one per sending service,
        # so the transport stays unaware of which services exist. Recruiting
        # and notifications each get their own. Missing is fatal at startup
        # rather than defaulted -- an unowned From is silently rewritten by
        # Gmail, so a wrong or absent value would surface as mail from the
        # wrong identity, not as an error.
        recruiting_sender = os.getenv(GMAIL_SENDER_RECRUITING)
        if not recruiting_sender:
            raise ValueError(f"Missing environment variable: {GMAIL_SENDER_RECRUITING}")
        self.notification_sender_address = os.getenv(GMAIL_SENDER_NOTIFICATION)
        if not self.notification_sender_address:
            raise ValueError(
                f"Missing environment variable: {GMAIL_SENDER_NOTIFICATION}"
            )
        self.inbox_aliases = InboxAliases.from_env()
        self.gmail_client = GmailClient(
            logger=self.logger,
            retry_utils=self.retry_utils,
            sender_addresses=[
                recruiting_sender,
                self.notification_sender_address,
                *self.inbox_aliases.addresses(),
            ],
            sending_enabled=self.email_sending_enabled,
        )
        self.application_submission_repository = ApplicationSubmissionRepository()
        self.recruiting_notification_service = RecruitingNotificationService(
            self.notification_repository,
            self.application_repository,
            self.job_repository,
            self.users_repository,
            self.event_repository,
            self.application_submission_repository,
        )
        self.notification_email_service = NotificationEmailService(
            gmail_client=self.gmail_client,
            logger=self.logger,
            sender_address=self.notification_sender_address,
        )
        # The delivery pipeline for the new event-based notification rows:
        # NotificationEventEmailService renders (by event_type, via
        # notification_renderers's registrations) and resolves the
        # recipient's address, then hands off to notification_email_service
        # above for the actual Gmail send. DeliveryService wraps that in the
        # claim/settle state machine; NotificationDeliveryController is the
        # Pub/Sub push endpoint that drives it.
        self.notification_event_email_service = NotificationEventEmailService(
            user_emails_repository=self.user_emails_repository,
            email_service=self.notification_email_service,
            event_repository=self.event_repository,
            link=link_for,
            # The first origin is the app itself; the rest serve its API.
            app_origin=(os.getenv(APP_ORIGINS) or "").split(",")[0].strip() or None,
        )
        self.delivery_service = DeliveryService(
            logger=self.logger,
            email_service=self.notification_event_email_service,
            notification_repository=self.notification_repository,
            teams_service=build_notification_teams_service(
                logger=self.logger,
                user_emails_repository=self.user_emails_repository,
                redis_client=self.redis_client,
                ldap_service=self.ldap_service,
                compose=self.notification_event_email_service.compose,
            ),
        )
        self.notification_delivery_controller = NotificationDeliveryController(
            logger=self.logger,
            delivery_service=self.delivery_service,
            publisher=self.notification_publisher_client,
            topic_path=self.notification_topic_path,
            database=self.database,
            auth_service=self.authentication_service,
            pusher_subs=self.notification_pusher_subs,
        )
        self.job_service = JobService(
            self.job_repository,
            self.recruiting_mapper,
            self.user_permissions_repository,
            self.notification_repository,
            self.users_repository,
            self.user_emails_repository,
            self.event_repository,
            approval_service=self.approval_service,
        )
        self.application_assignment_repository = ApplicationAssignmentRepository()
        self.application_interview_repository = ApplicationInterviewRepository()
        self.application_comment_repository = ApplicationCommentRepository()
        self.application_comment_mention_repository = (
            ApplicationCommentMentionRepository()
        )
        self.resume_storage = ResumeStorage(os.getenv(RESUME_BUCKET))
        self.evaluation_repository = EvaluationRepository()
        # Shared owner/assignee gating + interview-evaluator validation, used
        # by ApplicationService (default-assignee eligibility), BoardService
        # (via its thin delegating methods) and InterviewSchedulingService.
        self.application_access = ApplicationAccess(
            self.application_repository,
            self.job_repository,
            self.application_assignment_repository,
            self.user_permissions_repository,
        )
        self.application_draft_repository = ApplicationDraftRepository()
        self.application_service = ApplicationService(
            self.application_repository,
            self.application_submission_repository,
            self.job_repository,
            self.users_repository,
            self.recruiting_mapper,
            self.application_assignment_repository,
            self.notification_repository,
            self.user_emails_repository,
            self.mentorship_admission_service,
            self.application_access,
            self.application_draft_repository,
        )
        self.application_draft_service = ApplicationDraftService(
            self.application_draft_repository,
            self.application_repository,
            self.job_repository,
            self.recruiting_mapper,
        )
        self.application_controller = ApplicationController(
            self.application_service,
            self.job_service,
            self.resume_storage,
            self.database,
            self.application_draft_service,
        )
        # Person-anchored email (recruiting Emails tab). self.gmail_client and
        # recruiting_sender were constructed earlier, alongside the
        # notification email channel, since JobService/ApplicationService
        # need self.notification_repository before they are built above.
        self.email_thread_repository = EmailThreadRepository()
        self.email_message_repository = EmailMessageRepository()
        self.email_conversation_service = EmailConversationService(
            gmail_client=self.gmail_client,
            thread_repository=self.email_thread_repository,
            message_repository=self.email_message_repository,
            sender_address=recruiting_sender,
        )
        self.email_sync_service = EmailSyncService(
            email_conversation_service=self.email_conversation_service,
            application_repository=self.application_repository,
            logger=self.logger,
        )
        self.email_context_registry = EmailContextRegistry()
        self.email_context_registry.register(
            ContextType.APPLICATION, self.email_sync_service
        )
        self.thread_service_resolver = ThreadServiceResolver(
            job_repository=self.job_repository
        )
        self.inbox_notifier = InboxNotifier(
            message_repository=self.email_message_repository,
            thread_service_resolver=self.thread_service_resolver,
        )
        self.inbox_sync_handler = InboxSyncHandler(
            conversation_service=self.email_conversation_service,
            thread_repository=self.email_thread_repository,
            notifier=self.inbox_notifier,
            logger=self.logger,
            context_types=INBOX_CONTEXT_TYPES,
        )
        # A full resync calls resync_all once per registered context; only
        # MENTORSHIP_INBOX gets the sweeping handler.
        self.email_context_registry.register(
            ContextType.MENTORSHIP_INBOX, self.inbox_sync_handler
        )
        for context_type in (
            ContextType.RECRUITING_INBOX,
            ContextType.INQUIRIES_INBOX,
            ContextType.UNSORTED_INBOX,
        ):
            self.email_context_registry.register(
                context_type, self.inbox_sync_handler.alias_without_resync()
            )
        # A person's round threads are read on their participant page; new
        # mail there tells mentorship, not the Inbox.
        self.participant_email_notifier = ParticipantEmailNotifier(
            message_repository=self.email_message_repository,
            users_repository=self.users_repository,
            round_repository=self.mentorship_round_repository,
        )
        self.participant_email_sync_handler = InboxSyncHandler(
            conversation_service=self.email_conversation_service,
            thread_repository=self.email_thread_repository,
            notifier=self.participant_email_notifier,
            logger=self.logger,
            context_types=[ContextType.ACTIVITY],
        )
        self.email_context_registry.register(
            ContextType.ACTIVITY, self.participant_email_sync_handler
        )
        self.person_email_service = PersonEmailService(
            conversation_service=self.email_conversation_service,
            thread_repository=self.email_thread_repository,
            message_repository=self.email_message_repository,
            users_repository=self.users_repository,
            user_emails_repository=self.user_emails_repository,
            context_registry=self.email_context_registry,
            gmail_client=self.gmail_client,
        )
        self.participant_email_service = ParticipantEmailService(
            policy=MentorshipParticipantEmailPolicy(
                rounds_repository=self.mentorship_round_repository,
                users_repository=self.users_repository,
                person_email_service=self.person_email_service,
                aliases=self.inbox_aliases,
            ),
            person_email_service=self.person_email_service,
        )
        self.mentorship_admin_controller = MentorshipAdminController(
            mentorship_admin_service=self.mentorship_admin_service,
            matching_run_service=self.matching_run_service,
            matching_run_read_service=self.matching_run_read_service,
            matching_draft_service=self.matching_draft_service,
            mentorship_approval_service=self.mentorship_approval_service,
            launchdarkly_service=self.launchdarkly_service,
            participant_email_service=self.participant_email_service,
            database=self.database,
        )
        # Optional: an environment whose mailbox has no watch yet boots
        # normally and the daily job reports it as skipped.
        gmail_watch_topic = os.getenv(GMAIL_WATCH_TOPIC) or None
        self.gmail_sync_state_repository = GmailSyncStateRepository()
        self.ops_alert_service = OpsAlertService(logger=self.logger)
        self.inbox_router = InboxRouter(
            gmail_client=self.gmail_client,
            thread_repository=self.email_thread_repository,
            aliases=self.inbox_aliases,
            logger=self.logger,
        )
        self.gmail_sync_service = GmailSyncService(
            gmail_client=self.gmail_client,
            state_repository=self.gmail_sync_state_repository,
            thread_repository=self.email_thread_repository,
            context_registry=self.email_context_registry,
            ops_alerts=self.ops_alert_service,
            watch_topic=gmail_watch_topic,
            database=self.database,
            logger=self.logger,
            inbox_router=self.inbox_router,
        )
        # Pub/Sub pushes for Gmail use the same service account as the
        # notification pushes, so the allowlist is shared.
        self.gmail_push_service = GmailPushService(
            logger=self.logger,
            gmail_sync_service=self.gmail_sync_service,
            auth_service=self.authentication_service,
            pusher_subs=self.notification_pusher_subs,
            database=self.database,
        )
        # Google Chat, Microsoft Teams and Gerrit pushes are signed by the same
        # account too.
        self.pubsub_push_service = PubSubPushService(
            logger=self.logger,
            auth_service=self.authentication_service,
            pusher_subs=self.notification_pusher_subs,
            google_chat_processor_service=self.google_chat_processor_service,
            gerrit_processor_service=self.gerrit_processor_service,
            microsoft_chat_message_util=self.microsoft_chat_message_util,
            activity_query_cache=self.activity_query_cache,
        )
        self.pubsub_push_controller = PubSubPushController(
            pubsub_push_service=self.pubsub_push_service,
        )
        self.gmail_maintenance_service = GmailMaintenanceService(
            logger=self.logger,
            gmail_sync_service=self.gmail_sync_service,
            database=self.database,
        )
        self.gmail_push_controller = GmailPushController(
            gmail_push_service=self.gmail_push_service,
            database=self.database,
        )
        self.gmail_sync_controller = GmailSyncController(
            gmail_maintenance_service=self.gmail_maintenance_service,
            database=self.database,
        )
        self.inbox_thread_service = InboxThreadService(
            thread_repository=self.email_thread_repository,
            message_repository=self.email_message_repository,
            user_emails_repository=self.user_emails_repository,
            users_repository=self.users_repository,
            application_repository=self.application_repository,
            round_repository=self.mentorship_round_repository,
            event_repository=self.event_repository,
            thread_service_resolver=self.thread_service_resolver,
            aliases=self.inbox_aliases,
            person_email_service=self.person_email_service,
            round_participants_repository=self.mentorship_round_participants_repo,
            rounds_service=self.rounds_service,
            gmail_client=self.gmail_client,
            logger=self.logger,
        )
        self.inbox_controller = InboxController(
            inbox_thread_service=self.inbox_thread_service,
            database=self.database,
        )
        self.recruiting_controller = RecruitingController(
            job_service=self.job_service,
            database=self.database,
        )

        # Built before BoardService, which delegates its ghost-meeting cleanup
        # (change_stage/set_round's `cancelInterview`) here. The dependency is
        # one-way: this service never calls back into BoardService.
        self.interview_scheduling_service = InterviewSchedulingService(
            self.logger,
            self.application_access,
            self.application_repository,
            self.application_assignment_repository,
            self.application_interview_repository,
            self.users_repository,
            self.user_emails_repository,
            self.meeting_scheduling_service,
            self.recruiting_mapper,
            interview_calendar_id,
            self.evaluation_repository,
        )
        self.board_service = BoardService(
            self.job_repository,
            self.application_repository,
            self.application_submission_repository,
            self.users_repository,
            self.recruiting_mapper,
            self.resume_storage,
            self.application_assignment_repository,
            self.user_permissions_repository,
            self.event_repository,
            self.application_comment_repository,
            self.application_comment_mention_repository,
            self.evaluation_repository,
            self.notification_repository,
            self.user_emails_repository,
            self.person_email_service,
            self.application_interview_repository,
            self.application_access,
            self.interview_scheduling_service,
            self.mentorship_admission_service,
            self.approval_service,
        )
        self.board_controller = BoardController(
            self.board_service,
            self.database,
            self.interview_scheduling_service,
        )
        self.user_account_service = UserAccountService(
            self.users_repository,
            self.user_emails_repository,
            self.user_identities_repository,
            self.user_permissions_repository,
            self.approval_service,
            application_repository=self.application_repository,
            application_interview_repository=self.application_interview_repository,
            open_participation_service=OpenParticipationService(
                participants_repository=self.mentorship_round_participants_repo,
                pairs_repository=self.mentorship_pairs_repository,
                approval_service=self.approval_service,
                logger=self.logger,
            ),
            logger=self.logger,
        )
        self.mentorship_block_service = MentorshipBlockService(
            participants_repository=self.mentorship_round_participants_repo,
            pairs_repository=self.mentorship_pairs_repository,
            meeting_service=self.meeting_service,
            note_repository=self.mentorship_participant_note_repository,
            users_repository=self.users_repository,
            logger=self.logger,
        )
        # Registered here rather than with the other handlers: approving a
        # block cancels interviews, and the scheduling service is built late.
        self.block_user_handler = BlockUserHandler(
            self.users_repository,
            self.application_repository,
            self.application_interview_repository,
            self.interview_scheduling_service,
            self.mentorship_block_service,
            self.user_permissions_repository,
        )
        self.approval_service.register(self.block_user_handler)
        self.block_service = BlockService(
            self.users_repository,
            self.application_repository,
            self.application_interview_repository,
            self.interview_scheduling_service,
            self.approval_service,
            self.user_permissions_repository,
            mentorship_block_service=self.mentorship_block_service,
            logger=self.logger,
        )
        self.user_account_controller = UserAccountController(
            self.user_account_service,
            self.block_service,
            self.database,
        )
        self.block_controller = BlockController(
            self.block_service,
            self.database,
        )
        self.evaluation_service = EvaluationService(
            self.application_repository,
            self.application_assignment_repository,
            self.evaluation_repository,
            self.job_repository,
            self.users_repository,
            self.application_submission_repository,
            self.application_interview_repository,
        )
        self.evaluation_controller = EvaluationController(
            self.evaluation_service,
            self.database,
        )
        self.audit_service = AuditService(
            self.job_repository,
            self.application_repository,
        )
        self.audit_controller = AuditController(
            self.audit_service,
            self.database,
        )
        self.recruiting_notification_controller = RecruitingNotificationController(
            self.recruiting_notification_service,
            self.database,
        )
        self.user_guide_progress_repository = UserGuideProgressRepository()
        self.guide_progress_service = GuideProgressService(
            self.user_guide_progress_repository
        )
        self.guide_progress_controller = GuideProgressController(
            self.guide_progress_service,
            self.database,
        )
        self.leave_holiday_repository = LeaveHolidayRepository()
        self.annual_allowance = AnnualAllowance(
            leave_ledger_repository=self.leave_ledger_repository,
            leave_request_repository=self.leave_request_repository,
            leave_holiday_repository=self.leave_holiday_repository,
        )
        self.leave_calendar_service = LeaveCalendarService(
            logger=self.logger,
            leave_holiday_repository=self.leave_holiday_repository,
        )
        self.leave_calendar_controller = LeaveCalendarController(
            self.leave_calendar_service,
            self.database,
        )
        # Built before the admin controller, which reads the population this
        # service walks so that the overview cannot disagree with what the
        # accrual actually pays.
        self.leave_engine_service = LeaveEngineService(
            logger=self.logger,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            participant_resolver=self.leave_participant_resolver,
            leave_ledger_repository=self.leave_ledger_repository,
            users_repository=self.users_repository,
            leave_request_repository=self.leave_request_repository,
            annual_allowance=self.annual_allowance,
        )
        self.leave_job_controller = LeaveJobController(
            self.leave_engine_service,
            self.database,
        )
        self.github_sync_service = GitHubSyncService(
            logger=self.logger,
            github_client=self.github_client,
            redis_client=self.redis_client,
            code_weekly_stats_repository=self.code_weekly_stats_repository,
        )
        self.github_sync_controller = GitHubSyncController(
            github_sync_service=self.github_sync_service,
            database=self.database,
            activity_query_cache=self.activity_query_cache,
        )
        self.linear_sync_service = LinearSyncService(
            logger=self.logger,
            linear_client=self.linear_client,
            redis_client=self.redis_client,
            issue_weekly_stats_repository=self.issue_weekly_stats_repository,
        )
        self.linear_sync_controller = LinearSyncController(
            linear_sync_service=self.linear_sync_service,
            database=self.database,
            activity_query_cache=self.activity_query_cache,
        )
        self.training_course_service = TrainingCourseService(
            logger=self.logger,
            training_course_repository=self.training_course_repository,
            training_course_package_repository=self.training_course_package_repository,
            users_repository=self.users_repository,
        )
        self.training_assignment_service = TrainingAssignmentService(
            logger=self.logger,
            training_course_repository=self.training_course_repository,
            training_repository=self.training_repository,
            training_course_package_repository=self.training_course_package_repository,
        )
        self.training_progress_repository = TrainingProgressRepository()
        self.training_storage = TrainingStorage(
            os.getenv(TRAINING_BUCKET), logger=self.logger
        )
        # Nothing downstream can tell a content host apart from the app's own
        # host: set them equal and every request still succeeds, with course
        # JavaScript same-origin with the API. A host that cannot be shown to
        # differ resolves to None, which disables the exemption and the route
        # together rather than taking the whole app down over one feature.
        self.training_content_host = resolve_content_host(
            os.getenv(TRAINING_CONTENT_HOST), os.getenv(APP_ORIGINS), self.logger
        )
        self.training_package_service = TrainingPackageService(
            logger=self.logger,
            training_course_repository=self.training_course_repository,
            training_progress_repository=self.training_progress_repository,
            training_course_package_repository=self.training_course_package_repository,
            training_storage=self.training_storage,
        )
        self.training_content_service = TrainingContentService(
            logger=self.logger,
            signing_key=os.getenv(TRAINING_TOKEN_SIGNING_KEY),
            content_host=self.training_content_host,
            training_repository=self.training_repository,
            training_course_repository=self.training_course_repository,
            training_course_package_repository=self.training_course_package_repository,
            training_progress_repository=self.training_progress_repository,
            training_storage=self.training_storage,
            storage_executor=ThreadPoolExecutor(
                max_workers=CONCURRENT_READS, thread_name_prefix="training-content"
            ),
        )
        self.training_progress_service = TrainingProgressService(
            logger=self.logger,
            signing_key=os.getenv(TRAINING_TOKEN_SIGNING_KEY),
            training_repository=self.training_repository,
            training_progress_repository=self.training_progress_repository,
            training_course_package_repository=self.training_course_package_repository,
        )
        self.training_audience_service = TrainingAudienceService(
            logger=self.logger,
            training_audience_repository=self.training_audience_repository,
            user_emails_repository=self.user_emails_repository,
            ldap_service=self.ldap_service,
            training_repository=self.training_repository,
            training_progress_repository=self.training_progress_repository,
        )
        self.training_admin_controller = TrainingAdminController(
            self.training_course_service,
            self.training_assignment_service,
            self.training_package_service,
            self.training_content_service,
            self.training_progress_service,
            self.training_audience_service,
            self.database,
        )
        self.training_content_controller = TrainingContentController(
            self.training_content_service,
            self.training_content_host,
            self.database,
            self.logger,
            app_origins=app_origin_set(os.getenv(APP_ORIGINS)),
        )

        self.leave_request_handler = LeaveRequestHandler(
            leave_request_repository=self.leave_request_repository,
            leave_ledger_repository=self.leave_ledger_repository,
            leave_holiday_repository=self.leave_holiday_repository,
            users_repository=self.users_repository,
            annual_allowance=self.annual_allowance,
        )
        self.approval_service.register(self.leave_request_handler)
        self.leave_request_service = LeaveRequestService(
            logger=self.logger,
            leave_request_repository=self.leave_request_repository,
            leave_ledger_repository=self.leave_ledger_repository,
            leave_holiday_repository=self.leave_holiday_repository,
            user_emails_repository=self.user_emails_repository,
            users_repository=self.users_repository,
            redis_client=self.redis_client,
            retry_utils=self.retry_utils,
            participant_resolver=self.leave_participant_resolver,
            approval_service=self.approval_service,
            ldap_service=self.ldap_service,
            user_permissions_repository=self.user_permissions_repository,
            annual_allowance=self.annual_allowance,
        )
        self.leave_request_controller = LeaveRequestController(
            self.leave_request_service,
            self.database,
        )
        self.leave_adjustment_service = LeaveAdjustmentService(
            logger=self.logger,
            leave_ledger_repository=self.leave_ledger_repository,
            users_repository=self.users_repository,
            leave_request_service=self.leave_request_service,
        )
        self.leave_balance_service = LeaveBalanceService(
            logger=self.logger,
            leave_ledger_repository=self.leave_ledger_repository,
            users_repository=self.users_repository,
            user_emails_repository=self.user_emails_repository,
            ldap_service=self.ldap_service,
            leave_request_service=self.leave_request_service,
        )
        self.leave_balance_controller = LeaveBalanceController(
            leave_balance_service=self.leave_balance_service,
            database=self.database,
        )
        self.leave_admin_controller = LeaveAdminController(
            self.leave_adjustment_service,
            self.leave_engine_service,
            self.leave_balance_service,
            self.database,
        )
        self.fast_app_factory = FastAppFactory(
            authentication_controller=self.authentication_controller,
            authentication_service=self.authentication_service,
            user_identity_service=self.user_identity_service,
            user_permissions_repository=self.user_permissions_repository,
            notification_controller=self.notification_controller,
            historical_controller=self.historical_controller,
            internal_activity_controller=self.internal_activity_controller,
            profile_controller=self.profile_controller,
            mentorship_controller=self.mentorship_controller,
            mentorship_admin_controller=self.mentorship_admin_controller,
            mentorship_email_controller=self.mentorship_email_controller,
            matching_run_complete_controller=self.matching_run_complete_controller,
            email_management_controller=self.email_management_controller,
            permission_admin_controller=self.permission_admin_controller,
            user_account_controller=self.user_account_controller,
            block_controller=self.block_controller,
            recruiting_controller=self.recruiting_controller,
            application_controller=self.application_controller,
            board_controller=self.board_controller,
            evaluation_controller=self.evaluation_controller,
            audit_controller=self.audit_controller,
            recruiting_notification_controller=self.recruiting_notification_controller,
            guide_progress_controller=self.guide_progress_controller,
            leave_admin_controller=self.leave_admin_controller,
            training_admin_controller=self.training_admin_controller,
            training_content_controller=self.training_content_controller,
            training_content_host=self.training_content_host,
            leave_job_controller=self.leave_job_controller,
            github_sync_controller=self.github_sync_controller,
            linear_sync_controller=self.linear_sync_controller,
            code_activity_controller=self.code_activity_controller,
            leave_request_controller=self.leave_request_controller,
            leave_calendar_controller=self.leave_calendar_controller,
            leave_balance_controller=self.leave_balance_controller,
            notification_delivery_controller=self.notification_delivery_controller,
            gmail_push_controller=self.gmail_push_controller,
            gmail_sync_controller=self.gmail_sync_controller,
            inbox_controller=self.inbox_controller,
            pubsub_push_controller=self.pubsub_push_controller,
            notification_publisher=self.notification_publisher_client,
            notification_topic_path=self.notification_topic_path,
            launchdarkly_client=self.launchdarkly_client,
            database=self.database,
            logger=self.logger,
        )
