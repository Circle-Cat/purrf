data "terraform_remote_state" "ld" {
  backend = "gcs"
  config = {
    bucket = "purrf-terraform-state"
    prefix = "launchdarkly"
  }
}

# Create a Purrf instance for the prod environment.
module "purrf_instance" {
  source = "../../modules/purrf_instance"

  env_name                   = "prod"
  gcp_project_id             = "purrf-452300"
  k8s_project_id             = "circlecat-prod-iad"
  k8s_cluster_name           = "prod"
  k8s_cluster_location       = "us-east4"
  gcp_region                 = "us-east4"
  ingress_class_name         = "cloudflare2-tunnel"
  auth0_callbacks            = ["https://ccat-dev.cloudflareaccess.com/cdn-cgi/access/callback"]
  auth0_logout_urls          = ["https://ccat-dev.cloudflareaccess.com/cdn-cgi/access/logout"]
  neon_org_id                = "org-restless-scene-93869523"
  cloudflare_account_id      = "0fc5fc1f83592f6c1bdc89b240469324"
  cloudflare_zone_id         = "9a0308ba411ef3466582881dcd274f18"
  microsoft_chat_code_dir    = "../../../backend/producers/microsoft_chat_producer"
  microsoft_chat_entry_point = "notification_webhook"

  microsoft_lifecycle_code_dir    = "../../../backend/producers/microsoft_lifecycle_notification_handler"
  microsoft_lifecycle_entry_point = "lifecycle_notification_webhook"

  gerrit_producer_code_dir    = "../../../backend/producers/gerrit_producer"
  gerrit_producer_entry_point = "gerrit_event_webhook"
  jira_password               = var.jira_password
  gerrit_http_pass            = var.gerrit_http_pass
  github_app_id               = "5962853"
  github_app_installation_id  = "186726822"
  github_app_private_key      = var.github_app_private_key
  linear_client_id            = var.linear_client_id
  linear_client_secret        = var.linear_client_secret
  cf_aud_tag                  = "7bd981f24369c85f68a65377878aacf56c32de6bd10688074524b51ad7c98f08"
  azure_client_id             = "8f3f85f2-be71-4ed5-95e8-3c777f4c6e13"
  azure_tenant_id             = "08502fd6-503a-4dfd-85b7-f13b141dc0c4"
  ld_sdk_key                  = data.terraform_remote_state.ld.outputs.api_keys["production"]
  teams_bot_app_id            = module.teams_bot.app_id
  tailscale_proxy             = "http://outbound.tailscale.svc.cluster.local:1055"

  auth0_google_client_id     = var.auth0_google_client_id
  auth0_google_client_secret = var.auth0_google_client_secret

  mentorship_calendar_id = "c_6bbe09d44422476be341543a5b8dc6bd486d9240f3e16c3041a164c02feb0374@group.calendar.google.com"
  interview_calendar_id  = "c_dd6d2e0b4944352349fd0170493c38ffb437036c1a0dc756b6743db9f88e5502@group.calendar.google.com"
  activity_calendar_ids = [
    "c_37094cf33afa64df838ea3f627a6799a9648285622ece424dea5fc8fced111a1@group.calendar.google.com",
  ]

  gmail_client_id           = var.gmail_client_id
  gmail_client_secret       = var.gmail_client_secret
  gmail_refresh_token       = var.gmail_refresh_token
  kit_api_key               = var.kit_api_key
  gmail_sender_recruiting   = "recruiting@circlecat.org"
  gmail_sender_notification = "notification@circlecat.org"
  gmail_sender_mentorship   = "mentorship@circlecat.org"
  gmail_sender_inquiries    = "contact@circlecat.org"

  # The mailbox is the one test and staging use, and a mailbox holds a single
  # watch, so prod subscribes to test's topic: a topic of its own would take
  # the watch away from them on every renewal. Claiming does not collide,
  # because the non-prod environments claim only the -test aliases.
  gmail_watch_topic_name  = "purrf-gmail-nonprod"
  gmail_watch_topic_owner = false
  gmail_inbox_enabled     = true
  # Mail sent straight to the shared mailbox (no alias) is real mail for
  # prod; only one environment on the mailbox may claim it.
  gmail_inbox_unsorted_enabled = true

  # Store Gerrit events; test and staging leave it off.
  gerrit_collection_enabled = true

  # The backend no longer pulls these subscriptions, so without push their
  # events wait in Pub/Sub until the seven-day retention drops them.
  pubsub_event_push_enabled = true

  # The image staging runs, calling the real LLM. Its key is added by hand to
  # the matcher LLM key secret before the job can be created; see the module.
  enable_matcher    = true
  matcher_image_tag = "a88afa5237a2aabfba6887ad025a33ceee54887b"

  # The Chat space has the Google Cloud Monitoring app installed.
  alerting = {
    email      = "yuji@circlecat.org"
    chat_space = "AAQAH6XrNyM"
  }

  expected_chat_subscriptions = {
    teams_chats        = ["19:meeting_OWJmOWJiYWMtNWQyOS00YzExLTgxNTUtMzA1NWY4MDlhZjVl@thread.v2"]
    google_chat_spaces = ["spaces/AAAA84ojBJY"]
  }
}

# The bot that sends Purrf notifications to staff as Teams direct messages.
# Its Teams app ("Purrf Notifications") is uploaded by hand and reaches staff
# through a Teams setup policy.
module "teams_bot" {
  source = "../../modules/teams_bot"

  name         = "purrf-bot-prod"
  display_name = "Purrf Notifications"
  federated_identities = {
    backend = {
      issuer  = "https://container.googleapis.com/v1/projects/circlecat-prod-iad/locations/us-east4/clusters/prod"
      subject = "system:serviceaccount:purrf-prod:purrf-prod"
    }
  }
}
