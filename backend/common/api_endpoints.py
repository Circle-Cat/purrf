MY_PERMISSIONS = "/permissions/me"
EMAIL_MANAGEMENT_LIST_ENDPOINT = "/auth/emails"
EMAIL_MANAGEMENT_REMOVE_ENDPOINT = "/auth/emails/{email_id}"
EMAIL_MANAGEMENT_INITIATE_ENDPOINT = "/auth/emails/initiate"
EMAIL_MANAGEMENT_VERIFY_ENDPOINT = "/auth/emails/verify"
EMAIL_MANAGEMENT_SET_PRIMARY_INITIATE_ENDPOINT = (
    "/auth/emails/{email_id}/primary/initiate"
)
EMAIL_MANAGEMENT_SET_PRIMARY_CONFIRM_ENDPOINT = (
    "/auth/emails/{email_id}/primary/confirm"
)
EMAIL_MANAGEMENT_UNLINK_INITIATE_ENDPOINT = (
    "/auth/identities/{identity_id}/unlink/initiate"
)
EMAIL_MANAGEMENT_UNLINK_CONFIRM_ENDPOINT = (
    "/auth/identities/{identity_id}/unlink/confirm"
)
GOOGLE_CHAT_SUBSCRIBE_ENDPOINT = "/google/chat/spaces/subscribe"
MICROSOFT_CHAT_SUBSCRIBE_ENDPOINT = "/microsoft/chat/subscribe"
CHAT_SUBSCRIPTIONS_CHECK_ENDPOINT = "/notifications/chat-subscriptions/check"

MICROSOFT_BACKFILL_LDAPS_ENDPOINT = "/microsoft/backfill/ldaps"
MICROSOFT_BACKFILL_CHAT_MESSAGES_ENDPOINT = "/microsoft/backfill/chat/messages/{chatId}"

JIRA_SYNC_PROJECTS_ENDPOINT = "/jira/project"
JIRA_BACKFILL_ISSUES_ENDPOINT = "/jira/backfill"
JIRA_UPDATE_ISSUES_ENDPOINT = "/jira/update"

GITHUB_SYNC_ENDPOINT = "/github/sync"
LINEAR_SYNC_ENDPOINT = "/linear/sync"

GOOGLE_CALENDAR_PULL_HISTORY_ENDPOINT = "/google/calendar/history/pull"
GOOGLE_CHAT_SYNC_HISTORY_MESSAGES_ENDPOINT = "/google/chat/spaces/messages"

GERRIT_BACKFILL_CHANGES_ENDPOINT = "/gerrit/backfill"
GERRIT_BACKFILL_PROJECTS_ENDPOINT = "/gerrit/projects/backfill"

PUBSUB_PUSH_GOOGLE_CHAT_ENDPOINT = "/pubsub/push/google-chat"
PUBSUB_PUSH_MICROSOFT_CHAT_ENDPOINT = "/pubsub/push/microsoft-chat"
PUBSUB_PUSH_GERRIT_ENDPOINT = "/pubsub/push/gerrit"


MICROSOFT_LDAPS_ENDPOINT = "/microsoft/{status}/ldaps"
MICROSOFT_CHAT_COUNT_ENDPOINT = "/microsoft/chat/count"
MICROSOFT_CHAT_TOPICS_ENDPOINT = "/microsoft/chat/topics"

TASK_PROJECTS_ENDPOINT = "/tasks/projects"
TASK_BRIEF_ENDPOINT = "/tasks/brief"
TASK_DETAIL_BATCH_ENDPOINT = "/tasks/detail/batch"
# The same reads at their old paths, until the frontend calls the ones above.
JIRA_PROJECTS_ENDPOINT = "/jira/projects"
JIRA_BRIEF_ENDPOINT = "/jira/brief"
JIRA_DETAIL_BATCH_ENDPOINT = "/jira/detail/batch"

GOOGLE_CALENDAR_LIST_ENDPOINT = "/calendar/calendars"
GOOGLE_CALENDAR_EVENTS_ENDPOINT = "/calendar/events"

CODE_STATS_ENDPOINT = "/code/stats"
CODE_REPOS_ENDPOINT = "/code/repos"

GOOGLE_CHAT_COUNT_ENDPOINT = "/google/chat/count"
GOOGLE_CHAT_SPACES_ENDPOINT = "/google/chat/spaces"

SUMMARY_ENDPOINT = "/summary"
MY_SUMMARY_ENDPOINT = "/summary/me"

MY_PROFILE_ENDPOINT = "/profiles/me"

MENTORSHIP_ROUNDS_ENDPOINT = "/mentorship/rounds"
MENTORSHIP_ROUND_SLOTS_ENDPOINT = "/mentorship/rounds/slots"
MENTORSHIP_ROUNDS_REGISTRATION_ENDPOINT = "/mentorship/rounds/{round_id}/registration"
MENTORSHIP_MATCH_RESULT_ENDPOINT = "/mentorship/rounds/{round_id}/matches"
MENTORSHIP_PARTNERS_ENDPOINT = "/mentorship/partners/me"
MENTORSHIP_MEETINGS_ENDPOINT = "/mentorship/v1/meetings"
MENTORSHIP_MEETING_V2_ENDPOINT = "/mentorship/v2/meetings"
MENTORSHIP_MEETING_V2_SINGLE_ENDPOINT = "/mentorship/v2/meetings/{meeting_id}"
MENTORSHIP_MEETING_V2_BATCH_DELETE_ENDPOINT = "/mentorship/v2/meetings/batch-delete"
MEET_ATTENDANCE_SYNC_ENDPOINT = "/mentorship/v2/meetings/attendance/sync"
MENTORSHIP_ROUNDS_FEEDBACK_ENDPOINT = "/mentorship/rounds/{round_id}/feedback"
MENTORSHIP_ADMIN_PARTICIPANTS = "/mentorship/admin/participants"
MENTORSHIP_ADMIN_PAIRS_MEETINGS = "/mentorship/admin/pairs/{pair_id}/meetings"
MENTORSHIP_ADMIN_MATCH_RUNS = "/mentorship/admin/match-runs"
MENTORSHIP_ADMIN_MATCH_RUN = "/mentorship/admin/match-runs/{round_id}"
MENTORSHIP_ADMIN_MATCH_RUN_RESULTS = "/mentorship/admin/match-runs/{round_id}/results"
MENTORSHIP_ADMIN_MATCH_RUN_UNMATCHED = (
    "/mentorship/admin/match-runs/{round_id}/unmatched"
)
MENTORSHIP_ADMIN_MATCH_RUN_EDIT_LOCK = (
    "/mentorship/admin/match-runs/{round_id}/edit-lock"
)
MENTORSHIP_ADMIN_MATCH_RUN_DRAFT = "/mentorship/admin/match-runs/{round_id}/draft"
MENTORSHIP_ADMIN_MATCH_RUN_PUBLISH_REQUEST = (
    "/mentorship/admin/match-runs/{round_id}/publish-request"
)
MENTORSHIP_ADMIN_EXEMPTION_REQUEST = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/exemption-request"
)
MENTORSHIP_ADMIN_WITHDRAW_REQUEST = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/withdraw-request"
)
MENTORSHIP_ADMIN_MARK_REQUEST = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/mark-request"
)
MENTORSHIP_ADMIN_END_PAIR_REQUEST = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/end-pair-request"
)
MENTORSHIP_ADMIN_PARTICIPANT_DETAIL = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}"
)
MENTORSHIP_ADMIN_PARTICIPANT_NOTES = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/notes"
)
MENTORSHIP_ADMIN_PARTICIPANT_EMAILS = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/emails"
)
MENTORSHIP_ADMIN_PARTICIPANT_EMAIL_REPLY = "/mentorship/admin/rounds/{round_id}/participants/{user_id}/emails/{thread_id}/reply"
MENTORSHIP_ADMIN_PARTICIPANT_EMAILS_REFRESH = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/emails/refresh"
)
MENTORSHIP_ADMIN_PARTICIPANT_EMAIL_ATTACHMENT = (
    "/mentorship/admin/rounds/{round_id}/participants/{user_id}/emails"
    "/messages/{message_id}/attachments/{index}"
)
MENTORSHIP_ADMIN_APPROVERS = "/mentorship/admin/approvals/approvers"
MENTORSHIP_ADMIN_APPROVALS_MINE = "/mentorship/admin/approvals/mine"
MENTORSHIP_ADMIN_APPROVAL_REASSIGN = "/mentorship/admin/approvals/{request_id}/reassign"
MENTORSHIP_ADMIN_APPROVAL_DECIDE = "/mentorship/admin/approvals/{request_id}/decide"
MENTORSHIP_ADMIN_APPROVAL_WITHDRAW = "/mentorship/admin/approvals/{request_id}/withdraw"
MENTORSHIP_ADMIN_ROUND_FEEDBACK = "/mentorship/admin/rounds/{round_id}/feedback"
MENTORSHIP_ADMIN_ROUND_UNREGISTERED = "/mentorship/admin/rounds/{round_id}/unregistered"
# Called by the matcher job, through the gateway Worker. Not under
# /admin: the caller is a service account, not a signed-in administrator.
MENTORSHIP_MATCH_RUN_COMPLETE = "/mentorship/match-runs/complete"

# Not under /api. Kubernetes probes it with no credentials, so the auth
# middleware exempts it.
HEALTH_ENDPOINT = "/fastapi/health"

ADMIN_PERMISSIONS_ENDPOINT = "/admin/permissions"
ADMIN_USERS_ENDPOINT = "/admin/users"
ADMIN_USER_PERMISSIONS_ENDPOINT = "/admin/users/{user_id}/permissions"
ADMIN_AUDIT_PERMISSION_CHANGES_ENDPOINT = "/admin/audit/permission-changes"
ADMIN_USER_GRANT_PERMISSIONS_ENDPOINT = "/admin/users/{user_id}/permissions/grant"
ADMIN_USER_REVOKE_PERMISSIONS_ENDPOINT = "/admin/users/{user_id}/permissions/revoke"
ADMIN_USER_SUPER_ADMIN_ENDPOINT = "/admin/users/{user_id}/super-admin"

# The account console. Separate from the permission routes above on purpose:
# the two pages coexist, and USER_ADMIN gates these without touching those.
# The three writes are single-verb POSTs rather than noun POST/DELETE pairs --
# they are one-way state transitions with no resource to create or destroy.
ADMIN_ACCOUNTS_ENDPOINT = "/admin/accounts"
ADMIN_ACCOUNT_SIGN_IN_METHODS_ENDPOINT = "/admin/accounts/{user_id}/sign-in-methods"
ADMIN_ACCOUNT_DEACTIVATE_ENDPOINT = "/admin/accounts/{user_id}/deactivate"
ADMIN_ACCOUNT_DEACTIVATE_PREFLIGHT_ENDPOINT = (
    "/admin/accounts/{user_id}/deactivate-preflight"
)
ADMIN_ACCOUNT_REACTIVATE_ENDPOINT = "/admin/accounts/{user_id}/reactivate"
ADMIN_ACCOUNT_UNBLOCK_ENDPOINT = "/admin/accounts/{user_id}/unblock"
ADMIN_ACCOUNT_BLOCK_ENDPOINT = "/admin/accounts/{user_id}/block"
ADMIN_ACCOUNT_BLOCK_REQUESTS_ENDPOINT = "/admin/accounts/{user_id}/block-requests"

# Blocking as a request someone else decides. Not under /admin: the raiser is
# standing on a domain page and holds no console permission at all.
BLOCK_PREFLIGHT_ENDPOINT = "/block-preflight/{user_id}"
BLOCK_REQUESTS_ENDPOINT = "/block-requests"
# What the caller raised and is still waiting on. A separate path rather than a
# filter on the line above: that one is the reviewer's queue and its gate says
# so, and the two are read by people holding different permissions.
BLOCK_REQUESTS_RAISED_ENDPOINT = "/block-requests/raised"
BLOCK_REQUESTS_RAISED_DECIDED_ENDPOINT = "/block-requests/raised/{user_id}/decided"
BLOCK_REQUEST_REASSIGN_ENDPOINT = "/block-requests/{request_id}/reassign"
BLOCK_REQUEST_DECIDE_ENDPOINT = "/block-requests/{request_id}/decide"
BLOCK_REQUEST_WITHDRAW_ENDPOINT = "/block-requests/{request_id}/withdraw"
# The reviewer picker for a raise. Named for its use, and outside /admin like
# the rest of this group, because a raiser holds no console permission.
BLOCK_REQUEST_REVIEWERS_ENDPOINT = "/block-request-reviewers"
RECRUITING_JOBS_ENDPOINT = "/recruiting/jobs"
RECRUITING_JOB_ENDPOINT = "/recruiting/jobs/{job_id}"
RECRUITING_JOB_SUBMIT_ENDPOINT = "/recruiting/jobs/{job_id}/submit"
RECRUITING_JOB_REQUEST_CLOSE_ENDPOINT = "/recruiting/jobs/{job_id}/request-close"
RECRUITING_JOB_REQUEST_REOPEN_ENDPOINT = "/recruiting/jobs/{job_id}/request-reopen"
RECRUITING_JOB_DISCARD_PENDING_EDIT_ENDPOINT = (
    "/recruiting/jobs/{job_id}/discard-pending-edit"
)
RECRUITING_APPROVERS_ENDPOINT = "/recruiting/approvers"
RECRUITING_REVIEWS_ENDPOINT = "/recruiting/reviews"
RECRUITING_REVIEW_ENDPOINT = "/recruiting/reviews/{review_id}"
RECRUITING_INTERVIEW_POOL_ENDPOINT = "/recruiting/interview-pool"
RECRUITING_JOB_OWNERS_ENDPOINT = "/recruiting/job-owners"
RECRUITING_JOB_REVIEW_REVIEWER_ENDPOINT = "/recruiting/jobs/{job_id}/review/reviewer"
RECRUITING_JOB_REVIEW_WITHDRAW_ENDPOINT = "/recruiting/jobs/{job_id}/review/withdraw"
RECRUITING_JOB_ACTIVITY_ENDPOINT = "/recruiting/jobs/{job_id}/activity"
RECRUITING_PUBLIC_JOB_ENDPOINT = "/recruiting/public/jobs/{job_id}"
RECRUITING_PUBLIC_JOBS_ENDPOINT = "/recruiting/public/jobs"
RECRUITING_ANONYMOUS_JOBS_ENDPOINT = "/recruiting/anonymous/jobs"
RECRUITING_RESUMES_ENDPOINT = "/recruiting/resumes"
RECRUITING_APPLICATIONS_ENDPOINT = "/recruiting/applications"
RECRUITING_APPLICATION_ENDPOINT = "/recruiting/applications/{application_id}"
RECRUITING_APPLICATIONS_MINE_ENDPOINT = "/recruiting/applications/mine"
RECRUITING_APPLICATION_DRAFT_ENDPOINT = "/recruiting/applications/draft"
RECRUITING_MY_APPLICATIONS_ENDPOINT = "/recruiting/my-applications"
RECRUITING_MY_LATEST_PROFILE_ENDPOINT = "/recruiting/my-latest-profile"
RECRUITING_BOARD_JOBS_ENDPOINT = "/recruiting/board/jobs"
RECRUITING_BOARD_APPLICANTS_ENDPOINT = "/recruiting/board/applicants"
RECRUITING_JOB_BOARD_ENDPOINT = "/recruiting/jobs/{job_id}/board"
RECRUITING_JOB_BOARD_STAGE_ENDPOINT = "/recruiting/jobs/{job_id}/board/applications"
RECRUITING_APPLICATION_STAGE_ENDPOINT = (
    "/recruiting/applications/{application_id}/stage"
)
RECRUITING_APPLICATION_SUB_STATUS_ENDPOINT = (
    "/recruiting/applications/{application_id}/sub-status"
)
RECRUITING_APPLICATION_ASSIGNMENT_ENDPOINT = (
    "/recruiting/applications/{application_id}/assignment"
)
RECRUITING_APPLICATION_ROUND_ENDPOINT = (
    "/recruiting/applications/{application_id}/round"
)
RECRUITING_APPLICATION_INTERVIEW_ENDPOINT = (
    "/recruiting/applications/{application_id}/interview"
)
RECRUITING_APPLICATION_RESUME_ENDPOINT = (
    "/recruiting/applications/{application_id}/resume"
)
RECRUITING_APPLICATION_EVALUATION_ENDPOINT = (
    "/recruiting/applications/{application_id}/evaluation"
)
RECRUITING_EVALUATIONS_MINE_ENDPOINT = "/recruiting/evaluations/mine"
RECRUITING_APPLICATION_EVALUATIONS_ENDPOINT = (
    "/recruiting/applications/{application_id}/evaluations"
)
RECRUITING_APPLICATION_ACTIVITY_ENDPOINT = (
    "/recruiting/applications/{application_id}/activity"
)
RECRUITING_APPLICATION_EMAILS_ENDPOINT = (
    "/recruiting/applications/{application_id}/emails"
)
RECRUITING_APPLICATION_EMAIL_TEMPLATES_ENDPOINT = (
    "/recruiting/applications/{application_id}/email-templates"
)
RECRUITING_APPLICATION_EMAIL_ATTACHMENT_ENDPOINT = (
    "/recruiting/applications/{application_id}/emails"
    "/messages/{message_id}/attachments/{index}"
)
RECRUITING_APPLICATION_OTHER_APPLICATIONS_ENDPOINT = (
    "/recruiting/applications/{application_id}/other-applications"
)
RECRUITING_APPLICATION_COMMENTS_ENDPOINT = (
    "/recruiting/applications/{application_id}/comments"
)
RECRUITING_AUDIT_OVERVIEW_ENDPOINT = "/recruiting/audit/overview"
RECRUITING_APPLICATION_MENTIONABLE_USERS_ENDPOINT = (
    "/recruiting/applications/{application_id}/mentionable-users"
)
RECRUITING_NOTIFICATIONS_ENDPOINT = "/recruiting/notifications"
RECRUITING_NOTIFICATIONS_READ_ENDPOINT = "/recruiting/notifications/read"
RECRUITING_NOTIFICATIONS_READ_ALL_ENDPOINT = "/recruiting/notifications/read-all"
RECRUITING_NOTIFICATION_ENDPOINT = "/recruiting/notifications/{notification_id}"
NOTIFICATION_DELIVER_ENDPOINT = "/notifications/deliver"
GUIDES_PROGRESS_ENDPOINT = "/guides/progress"
GUIDE_PROGRESS_ENDPOINT = "/guides/progress/{guide_key}"
GMAIL_PUSH_ENDPOINT = "/email/gmail/push"
GMAIL_WATCH_MAINTAIN_ENDPOINT = "/email/gmail/maintain"
GMAIL_FULL_RESYNC_ENDPOINT = "/email/gmail/resync"
LEAVE_HOLIDAYS_YEAR_ENDPOINT = "/leave/holidays/{year}"
LEAVE_HOLIDAY_YEARS_ENDPOINT = "/leave/holiday-years"
LEAVE_POLICY_ENDPOINT = "/leave/policy"
LEAVE_BALANCES_ENDPOINT = "/leave/balances"
LEAVE_LEDGER_ENDPOINT = "/leave/ledger"
LEAVE_ADJUSTMENTS_ENDPOINT = "/leave/adjustments"
LEAVE_WEEKLY_ACCRUAL_JOB_ENDPOINT = "/leave/jobs/weekly-accrual"
LEAVE_ANNUAL_CLOSE_JOB_ENDPOINT = "/leave/jobs/annual-close"
LEAVE_ME_ENDPOINT = "/leave/me"
LEAVE_REQUESTS_ENDPOINT = "/leave/requests"
LEAVE_REQUESTS_APPROVALS_ENDPOINT = "/leave/requests/approvals"
LEAVE_REQUESTS_PREVIEW_ENDPOINT = "/leave/requests/preview"
LEAVE_REQUEST_WITHDRAW_ENDPOINT = "/leave/requests/{request_id}/withdraw"
LEAVE_REQUEST_DECISION_ENDPOINT = "/leave/requests/{request_id}/decision"
LEAVE_ME_LEDGER_ENDPOINT = "/leave/me/ledger"

TRAINING_COURSES_ENDPOINT = "/training/courses"
TRAINING_COURSE_ENDPOINT = "/training/courses/{course_id}"
TRAINING_ASSIGNMENTS_BULK_ENDPOINT = "/training/assignments/bulk"
TRAINING_ASSIGNMENTS_AUDIENCE_ENDPOINT = "/training/assignments/audience"
TRAINING_ASSIGNMENTS_AUDIENCE_IDS_ENDPOINT = "/training/assignments/audience/ids"
TRAINING_USER_ASSIGNMENTS_ENDPOINT = "/training/users/{user_id}/assignments"
TRAINING_COURSE_PACKAGE_ENDPOINT = "/training/courses/{course_id}/package"
TRAINING_COURSE_PUBLISH_ENDPOINT = "/training/courses/{course_id}/package/publish"
TRAINING_COURSE_TRIAL_ENDPOINT = "/training/courses/{course_id}/trial"
TRAINING_COURSE_PREVIEW_SESSION_ENDPOINT = (
    "/training/courses/{course_id}/preview-session"
)
TRAINING_SESSION_ENDPOINT = "/training/{training_id}/session"
TRAINING_TRIAL_SESSION_ENDPOINT = "/training/{training_id}/trial-session"
TRAINING_PROGRESS_ENDPOINT = "/training/{training_id}/progress"
TRAINING_CONTENT_ENDPOINT = "/p/{token}/{asset_path:path}"

INBOX_THREADS_ENDPOINT = "/inbox/threads"
INBOX_THREADS_DELETE_ENDPOINT = "/inbox/threads/delete"
INBOX_COUNT_ENDPOINT = "/inbox/count"
INBOX_THREAD_ENDPOINT = "/inbox/threads/{thread_id}"
INBOX_THREAD_REPLY_ENDPOINT = "/inbox/threads/{thread_id}/reply"
INBOX_THREAD_ARCHIVE_ENDPOINT = "/inbox/threads/{thread_id}/archive"
INBOX_THREAD_UNARCHIVE_ENDPOINT = "/inbox/threads/{thread_id}/unarchive"
INBOX_THREAD_ASSIGNMENT_ENDPOINT = "/inbox/threads/{thread_id}/assignment"
INBOX_THREAD_MOVE_ENDPOINT = "/inbox/threads/{thread_id}/move"
INBOX_THREAD_ASSIGN_OPTIONS_ENDPOINT = "/inbox/threads/{thread_id}/assign-options"
INBOX_PEOPLE_ENDPOINT = "/inbox/people"
INBOX_ATTACHMENT_ENDPOINT = (
    "/inbox/threads/{thread_id}/messages/{message_id}/attachments/{attachment_id}"
)
MENTORSHIP_ADMIN_KIT_DRAFTS = "/mentorship/admin/kit-drafts"
MENTORSHIP_ADMIN_EMAIL_SENDS = "/mentorship/admin/email-sends"
MENTORSHIP_ADMIN_EMAIL_SENDS_NOTIFIED = "/mentorship/admin/email-sends/notified"
MENTORSHIP_ADMIN_EMAIL_SENDS_PERSON = "/mentorship/admin/email-sends/person"
MENTORSHIP_ADMIN_EMAIL_SEND_PREVIEW = "/mentorship/admin/email-sends/{send_id}/preview"
MENTORSHIP_ADMIN_EMAIL_SEND_CONFIRM = "/mentorship/admin/email-sends/{send_id}/confirm"
MENTORSHIP_ADMIN_EMAIL_SEND_CANCEL = "/mentorship/admin/email-sends/{send_id}/cancel"
MENTORSHIP_ADMIN_NOTIFICATIONS_MARK = (
    "/mentorship/admin/rounds/{round_id}/notifications/mark"
)
