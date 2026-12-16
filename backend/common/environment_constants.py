import os

LOG_LEVEL = "LOG_LEVEL"
USER_EMAIL = "USER_EMAIL"
SERVICE_ACCOUNT_EMAIL = "SERVICE_ACCOUNT_EMAIL"
ADMIN_EMAIL = "ADMIN_EMAIL"
REDIS_HOST = "REDIS_HOST"
REDIS_PORT = "REDIS_PORT"
REDIS_PASSWORD = "REDIS_PASSWORD"

# Used to initialize the Gerrit client.
GERRIT_URL = "GERRIT_URL"
GERRIT_USER = "GERRIT_USER"
GERRIT_HTTP_PASS = "GERRIT_HTTP_PASS"

# Used to create gerrit webhooks
GERRIT_WEBHOOK_REMOTE_NAME = "GERRIT_WEBHOOK_REMOTE_NAME"
GERRIT_WEBHOOK_TARGET_URL = "GERRIT_WEBHOOK_TARGET_URL"
GERRIT_WEBHOOK_EVENTS = "GERRIT_WEBHOOK_EVENTS"
GERRIT_WEBHOOK_PROJECT = "GERRIT_WEBHOOK_PROJECT"

# Master switch for Gerrit data collection. Off unless the value is exactly
# "true". It gates the Pub/Sub push endpoint, both Gerrit backfill endpoints,
# and the webhook-registration script.
GERRIT_COLLECTION_ENABLED = "GERRIT_COLLECTION_ENABLED"

AZURE_CLIENT_ID = "AZURE_CLIENT_ID"
AZURE_CLIENT_SECRET = "AZURE_CLIENT_SECRET"
AZURE_TENANT_ID = "AZURE_TENANT_ID"
# Application id of the Teams bot; unset means no Teams copies.
TEAMS_BOT_APP_ID = "TEAMS_BOT_APP_ID"

JIRA_SERVER = "JIRA_SERVER"
JIRA_USER = "JIRA_USER"
JIRA_PASSWORD = "JIRA_PASSWORD"

# The read-only GitHub App that counts code activity in the organization.
GITHUB_APP_ID = "GITHUB_APP_ID"
GITHUB_APP_INSTALLATION_ID = "GITHUB_APP_INSTALLATION_ID"
GITHUB_APP_PRIVATE_KEY = "GITHUB_APP_PRIVATE_KEY"
# The read-only Linear OAuth app that counts finished issues.
LINEAR_CLIENT_ID = "LINEAR_CLIENT_ID"
LINEAR_CLIENT_SECRET = "LINEAR_CLIENT_SECRET"

MICROSOFT_ADMIN_LDAP = "MICROSOFT_ADMIN_LDAP"
MICROSOFT_USER_LDAP = "MICROSOFT_USER_LDAP"

LAUNCHDARKLY_SDK_KEY = "LAUNCHDARKLY_SDK_KEY"

DATABASE_URL = os.getenv("DATABASE_URL")

CF_TEAM_DOMAIN = os.getenv("CF_TEAM_DOMAIN")
CF_AUD_TAG = os.getenv("CF_AUD_TAG")
GOOGLE_AUDIENCE = os.getenv("GOOGLE_AUDIENCE")

# Comma-separated `unique_id`s of the service accounts allowed to authenticate
# with a Google identity token. Unset or empty parses to an empty set, which
# _verify_google refuses rather than falling back to the audience-only check.
GOOGLE_SERVICE_ACCOUNT_SUBS = frozenset(
    s.strip()
    for s in (os.getenv("GOOGLE_SERVICE_ACCOUNT_SUBS") or "").split(",")
    if s.strip()
)

TAILSCALE_PROXY = "TAILSCALE_PROXY"

MENTORSHIP_MENTOR_ONBOARDING_LINK = "MENTORSHIP_MENTOR_ONBOARDING_LINK"
MENTORSHIP_MENTEE_ONBOARDING_LINK = "MENTORSHIP_MENTEE_ONBOARDING_LINK"

RESUME_BUCKET = "RESUME_BUCKET"

# The bucket the text of Google Chat and Teams messages is kept in. Absent in
# local development, where storing a chat message raises.
CHAT_MESSAGES_BUCKET = "CHAT_MESSAGES_BUCKET"

# Google Calendar containers that app-created meetings live on, one per
# scenario. Each environment points at its own secondary calendar under
# USER_EMAIL, so a delete or a reschedule driven by one environment's data
# cannot reach another environment's events -- Calendar event ids are scoped
# per calendar, not globally.
#
# There is deliberately NO default and NO fallback to "primary": a missing
# value must fail at startup, because silently writing to the account's primary
# calendar is exactly the behaviour these variables exist to eliminate.
MENTORSHIP_CALENDAR_ID = "MENTORSHIP_CALENDAR_ID"
INTERVIEW_CALENDAR_ID = "INTERVIEW_CALENDAR_ID"

# Comma-separated IDs of the shared calendars work activity counts meetings
# from, beside members' own calendars, which always count. Unset means only
# members' own calendars count.
ACTIVITY_CALENDAR_IDS = "ACTIVITY_CALENDAR_IDS"

# Auth0 multi-IdP email OTP / account-link flow.
# Passwordless app drives the OTP send + verify; the M2M app holds Management
# API credentials for identity linking and app_metadata writes.
AUTH0_TENANT_DOMAIN = "AUTH0_TENANT_DOMAIN"
AUTH0_PASSWORDLESS_CLIENT_ID = "AUTH0_PASSWORDLESS_CLIENT_ID"
AUTH0_PASSWORDLESS_CLIENT_SECRET = "AUTH0_PASSWORDLESS_CLIENT_SECRET"
AUTH0_M2M_CLIENT_ID = "AUTH0_M2M_CLIENT_ID"
AUTH0_M2M_CLIENT_SECRET = "AUTH0_M2M_CLIENT_SECRET"
AUTH0_M2M_AUDIENCE = "AUTH0_M2M_AUDIENCE"

# HMAC secret signing the short-lived state JWT that ties an OTP verify back to
# the session that initiated it (CSRF guard).
EMAIL_OTP_STATE_JWT_SECRET = "EMAIL_OTP_STATE_JWT_SECRET"

# Company-wide Gmail account used to send and read candidate email, authorized
# once via OAuth2 refresh token (no in-app OAuth flow). The refresh token must
# carry the gmail.send and gmail.readonly scopes.
#
# The From address is per sending service, not per mailbox: one mailbox can send
# as several verified Send-As addresses, so each service gets its own variable
# (GMAIL_SENDER_RECRUITING today; a notification one when that feature sends
# mail). Each must be a real, receivable address (e.g. recruiting@circlecat.org)
# — never noreply@ — and must be registered and verified as a Send-As on the
# mailbox the refresh token belongs to, or Gmail silently rewrites the From to
# the mailbox owner. Every environment sets its own value so a test mail is
# recognisable as one; the code never knows which environment it is in.
#
# GmailClient is built eagerly at startup, so these must be set for the app to
# boot — but for LOCAL development you can use any placeholder values (e.g.
# "x"): they are only validated for presence and no network call is made until
# an email is actually sent or read. Real secrets live in the deployed secret
# store; you only need them locally if you are exercising the email feature.
GMAIL_CLIENT_ID = "GMAIL_CLIENT_ID"
GMAIL_CLIENT_SECRET = "GMAIL_CLIENT_SECRET"
GMAIL_REFRESH_TOKEN = "GMAIL_REFRESH_TOKEN"
GMAIL_SENDER_RECRUITING = "GMAIL_SENDER_RECRUITING"

# Per-service, per-environment From addresses. One mailbox, several Send-As
# aliases: recruiting correspondence and system notifications must be
# distinguishable in a recipient's inbox, and each environment sends from its
# own alias so a non-prod message can never look like a prod one.
GMAIL_SENDER_NOTIFICATION = "GMAIL_SENDER_NOTIFICATION"

# From addresses of the Inbox-only services. Optional: a service without one
# has no Inbox in this environment.
GMAIL_SENDER_MENTORSHIP = "GMAIL_SENDER_MENTORSHIP"
GMAIL_SENDER_INQUIRIES = "GMAIL_SENDER_INQUIRIES"

# "true" makes this environment claim new mail sent to the mentorship,
# recruiting and inquiries senders for its Inbox. Environments sharing a
# mailbox and its aliases must not both turn it on, or each would file the
# same mail.
GMAIL_INBOX_ENABLED = "GMAIL_INBOX_ENABLED"

# "true", together with GMAIL_INBOX_ENABLED, makes this environment claim new
# mail sent to no Send-As alias at all (straight to the mailbox) for its
# Unsorted inbox. Every environment on a mailbox sees that mail, whatever its
# aliases, so only one of them may turn it on.
GMAIL_INBOX_UNSORTED_ENABLED = "GMAIL_INBOX_UNSORTED_ENABLED"

# Fully qualified Pub/Sub topic that Gmail users.watch publishes this
# mailbox's changes to. One topic per mailbox: environments sharing a mailbox
# must pass the same topic, or each watch call replaces the other's.
GMAIL_WATCH_TOPIC = "GMAIL_WATCH_TOPIC"

# Fully qualified Pub/Sub topic (``projects/<p>/topics/<t>``) that
# publish_on_commit.install_publish_listener() publishes to once a
# notification-creating transaction commits. Holds the whole path, not just
# a bare topic id, so the app never has to know which project it is in. A
# single call site consumes it as a complete path.
NOTIFICATION_TOPIC = "NOTIFICATION_TOPIC"

# Comma-separated `sub` claims of the service accounts allowed to POST the
# notification delivery route. Absent does not raise at startup the way
# NOTIFICATION_TOPIC does: the route refuses every request instead, rather than
# crash-looping the whole API over one variable.
NOTIFICATION_PUSHER_SUBS = "NOTIFICATION_PUSHER_SUBS"
# Numeric unique_id of the matcher job's service account. Its token is what
# the completion callback carries; an email can be recycled onto a new
# account, a unique_id cannot.
MATCHER_JOB_SUBS = "MATCHER_JOB_SUBS"


# Every origin the app itself answers on, comma-separated, e.g.
# "https://purrf.io,https://api.purrf.io" -- the same values the Cloudflare
# ruleset allows as CORS origins. Read at startup only, to assert that course
# content is served from a hostname that is none of them; a course served from
# an app origin would be same-origin with the API and the Access cookie.
APP_ORIGINS = "APP_ORIGINS"

# SCORM training. The bucket holding course packages, the hostname they are
# served from, and the HMAC key signing the tokens in their URLs. All three are
# absent in local development; the code that needs them raises when used rather
# than at startup, so the app still boots.
TRAINING_BUCKET = "TRAINING_BUCKET"

# The whole resource name -- projects/<p>/locations/<l>/jobs/<j> -- rather than
# three variables that only mean anything together.
MATCHER_JOB_RESOURCE = "MATCHER_JOB_RESOURCE"
TRAINING_CONTENT_HOST = "TRAINING_CONTENT_HOST"
TRAINING_TOKEN_SIGNING_KEY = "TRAINING_TOKEN_SIGNING_KEY"
KIT_API_KEY = "KIT_API_KEY"

# "false" switches off every email sent through Gmail. Unset means on, which is
# how prod runs; test and staging set it so real colleagues are not emailed.
EMAIL_SENDING_ENABLED = "EMAIL_SENDING_ENABLED"

# The chat subscriptions this environment should hold, for the subscription
# check: comma-separated Teams chat ids and Google Chat space names
# (spaces/<id>), plus where this environment's own subscriptions deliver, so a
# subscription another environment made on the same chat is not counted. Unset
# means nothing is checked.
EXPECTED_TEAMS_CHATS = "EXPECTED_TEAMS_CHATS"
EXPECTED_GOOGLE_CHAT_SPACES = "EXPECTED_GOOGLE_CHAT_SPACES"
TEAMS_CHAT_NOTIFICATION_URL = "TEAMS_CHAT_NOTIFICATION_URL"
GOOGLE_CHAT_EVENTS_TOPIC = "GOOGLE_CHAT_EVENTS_TOPIC"
