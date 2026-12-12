resource "kubernetes_namespace" "purrf_app" {
  metadata {
    name = local.name_prefix
  }
}

resource "kubernetes_secret" "purrf_app" {
  metadata {
    name      = local.name_prefix
    namespace = kubernetes_namespace.purrf_app.metadata[0].name
  }

  data = {
    AZURE_CLIENT_ID                   = var.azure_client_id
    AZURE_TENANT_ID                   = var.azure_tenant_id
    TEAMS_BOT_APP_ID                  = var.teams_bot_app_id
    USER_EMAIL                        = "purrf@circlecat.org"
    ADMIN_EMAIL                       = "admin@circlecat.org"
    SERVICE_ACCOUNT_EMAIL             = "purrf-service@purrf-452300.iam.gserviceaccount.com"
    REDIS_HOST                        = upstash_redis_database.redis.endpoint
    REDIS_PORT                        = tostring(upstash_redis_database.redis.port)
    REDIS_PASSWORD                    = upstash_redis_database.redis.password
    MICROSOFT_USER_LDAP               = "purrf"
    MICROSOFT_ADMIN_LDAP              = "catflirter"
    JIRA_SERVER                       = "http://jira-prod.tailcce60.ts.net"
    JIRA_USER                         = "purrf"
    JIRA_PASSWORD                     = var.jira_password
    GERRIT_URL                        = "http://gerrit-prod.tailcce60.ts.net"
    GERRIT_USER                       = "wuyu"
    GERRIT_HTTP_PASS                  = var.gerrit_http_pass
    DATABASE_URL                      = local.app_sqlalchemy_async_url
    CF_TEAM_DOMAIN                    = "ccat-dev.cloudflareaccess.com"
    CF_AUD_TAG                        = var.cf_aud_tag
    GOOGLE_AUDIENCE                   = "purrf"
    LAUNCHDARKLY_SDK_KEY              = var.ld_sdk_key
    TAILSCALE_PROXY                   = var.tailscale_proxy
    MENTORSHIP_MENTOR_ONBOARDING_LINK = "https://circle-cat-inc-3811.reach360.com/share/course/3d9db106-543a-4d4d-98c2-7edee343d53f"
    MENTORSHIP_MENTEE_ONBOARDING_LINK = "https://learn.circlecat.cn/course/view.php?id=16"
    RESUME_BUCKET                     = google_storage_bucket.resumes.name

    # The content host is a separate origin so course JavaScript cannot read
    # the app's Access cookie; see local.domains.training_content.
    TRAINING_BUCKET            = google_storage_bucket.training.name
    TRAINING_CONTENT_HOST      = local.domains.training_content
    TRAINING_TOKEN_SIGNING_KEY = random_password.training_token_signing_key.result

    # Per-environment Google Calendar isolation. Event ids are scoped per
    # calendar, so pointing each environment at its own secondary calendars is
    # what stops a delete or a reschedule driven by restored prod data from
    # touching a real prod event.
    MENTORSHIP_CALENDAR_ID = var.mentorship_calendar_id
    INTERVIEW_CALENDAR_ID  = var.interview_calendar_id

    # The shared calendars work activity counts meetings from.
    ACTIVITY_CALENDAR_IDS = join(",", var.activity_calendar_ids)

    # Auth0 multi-IdP email OTP / account-link flow, sourced straight from the
    # Auth0 resources in auth0.tf -- no manual values to supply.
    AUTH0_TENANT_DOMAIN              = data.auth0_tenant.current.domain
    AUTH0_PASSWORDLESS_CLIENT_ID     = auth0_client.purrf_auth0.client_id
    AUTH0_PASSWORDLESS_CLIENT_SECRET = auth0_client_credentials.purrf_auth0.client_secret
    AUTH0_M2M_CLIENT_ID              = auth0_client.backend_management_m2m.client_id
    AUTH0_M2M_CLIENT_SECRET          = auth0_client_credentials.backend_management_m2m.client_secret
    AUTH0_M2M_AUDIENCE               = "https://${data.auth0_tenant.current.domain}/api/v2/"

    # App-internal HMAC secret signing the OTP state JWT (CSRF guard); generated
    # here, not an Auth0 value.
    EMAIL_OTP_STATE_JWT_SECRET = random_password.email_otp_state_secret.result

    # Gmail API integration for recruiting candidate emails. Client credentials
    # come from the purrf-auth GCP project; the refresh token is minted once via
    # interactive consent (not Terraform-managed). test/staging authorize the
    # purrf@circlecat.org machine mailbox, prod the real recruiting sender.
    GMAIL_CLIENT_ID              = var.gmail_client_id
    GMAIL_CLIENT_SECRET          = var.gmail_client_secret
    GMAIL_REFRESH_TOKEN          = var.gmail_refresh_token
    GMAIL_SENDER_RECRUITING      = var.gmail_sender_recruiting
    GMAIL_SENDER_NOTIFICATION    = var.gmail_sender_notification
    GMAIL_SENDER_MENTORSHIP      = var.gmail_sender_mentorship
    GMAIL_SENDER_INQUIRIES       = var.gmail_sender_inquiries
    GMAIL_INBOX_ENABLED          = var.gmail_inbox_enabled ? "true" : "false"
    GMAIL_INBOX_UNSORTED_ENABLED = var.gmail_inbox_unsorted_enabled ? "true" : "false"
    EMAIL_SENDING_ENABLED        = var.email_sending_enabled ? "true" : "false"

    # Whether Gerrit events are stored. Off, Gerrit pushes are acknowledged
    # and dropped.
    GERRIT_COLLECTION_ENABLED = var.gerrit_collection_enabled ? "true" : "false"

    # Kit v4 API key for mentorship notifications. Read only when a send is
    # made, so an empty value boots fine with the mentorship-kit-email flag off.
    # Kit sends from GMAIL_SENDER_NOTIFICATION, which must be a verified sender
    # in that Kit account.
    KIT_API_KEY = var.kit_api_key

    # GitHub App for code activity. The backend leaves GitHub sync off when
    # any of the three is empty, so an environment without an App boots fine.
    GITHUB_APP_ID              = var.github_app_id
    GITHUB_APP_INSTALLATION_ID = var.github_app_installation_id
    GITHUB_APP_PRIVATE_KEY     = var.github_app_private_key

    # Linear OAuth app for finished-task counts, read with the client
    # credentials grant. The backend leaves Linear sync off when either is
    # empty.
    LINEAR_CLIENT_ID     = var.linear_client_id
    LINEAR_CLIENT_SECRET = var.linear_client_secret

    # Where notification messages are published. The full
    # projects/<project>/topics/<topic> path, not the bare name, because that
    # is what the publisher takes. The backend refuses to start without it, so
    # this apply has to land before the image that reads it rolls out.
    NOTIFICATION_TOPIC = google_pubsub_topic.notifications.id
    GMAIL_WATCH_TOPIC  = local.gmail_push_enabled ? local.gmail_watch_topic_id : ""

    # The service accounts whose tokens the delivery route accepts.
    NOTIFICATION_PUSHER_SUBS = google_service_account.notification_pusher.unique_id

    # The service accounts whose tokens the matching completion route accepts.
    # Asserted by the backend as well as the Worker: a request that arrives by
    # some other path carries nothing either of them will take.
    MATCHER_JOB_SUBS = var.enable_matcher ? google_service_account.matcher_job[0].unique_id : ""

    GOOGLE_SERVICE_ACCOUNT_SUBS = data.google_service_account.purrf_service.unique_id

    # The job that reads a run. The full resource name, because that is what
    # the Cloud Run REST call takes, and empty where no matcher is provisioned:
    # the endpoint then refuses to start a run instead of reaching for
    # something that is not there. A run's input needs no variable of its own --
    # it goes to the Redis the backend is already configured for, above.
    MATCHER_JOB_RESOURCE = local.matcher_job_enabled ? "projects/${var.gcp_project_id}/locations/${var.gcp_region}/jobs/${google_cloud_run_v2_job.matcher[0].name}" : ""

    # Every origin this environment answers on. The backend reads these only to
    # refuse a TRAINING_CONTENT_HOST that matches one of them. Course hosting
    # stays disabled until this is set.
    APP_ORIGINS = "https://${local.domains.main},https://${local.domains.api}"

    # For the daily chat subscription check: the chats to stay subscribed to,
    # and where this environment's subscriptions deliver, so another
    # environment's subscription on the same chat is not counted.
    EXPECTED_TEAMS_CHATS        = join(",", var.expected_chat_subscriptions.teams_chats)
    EXPECTED_GOOGLE_CHAT_SPACES = join(",", var.expected_chat_subscriptions.google_chat_spaces)
    TEAMS_CHAT_NOTIFICATION_URL = "https://${local.domains.cf}/${google_cloudfunctions_function.functions["microsoft-chat"].name}"
    GOOGLE_CHAT_EVENTS_TOPIC    = google_pubsub_topic.topics["chat-google-events"].id
  }
}

# HMAC key for the short-lived OTP state JWT (EMAIL_OTP_STATE_JWT_SECRET).
# Generated and held in Terraform state so it is stable across applies; rotate
# by tainting this resource.
resource "random_password" "email_otp_state_secret" {
  length  = 64
  special = false
}

data "google_service_account" "purrf_service" {
  account_id = "projects/purrf-452300/serviceAccounts/purrf-service@purrf-452300.iam.gserviceaccount.com"
}

resource "google_service_account_iam_member" "purrf_service_wi" {
  service_account_id = "projects/purrf-452300/serviceAccounts/purrf-service@purrf-452300.iam.gserviceaccount.com"
  role               = "roles/iam.workloadIdentityUser"

  member = "serviceAccount:${var.k8s_project_id}.svc.id.goog[${local.name_prefix}/${local.name_prefix}]"
}
