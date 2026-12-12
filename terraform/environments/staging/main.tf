data "terraform_remote_state" "ld" {
  backend = "gcs"
  config = {
    bucket = "purrf-terraform-state"
    prefix = "launchdarkly"
  }
}

# Create a Purrf instance for the staging environment.
module "purrf_instance" {
  source = "../../modules/purrf_instance"

  env_name                   = "staging"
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
  cf_aud_tag                  = "3a069a38522a7ef33aed95d4e58671081380c261391fa14d3433f637f4a0da2a"
  azure_client_id             = "8f3f85f2-be71-4ed5-95e8-3c777f4c6e13"
  azure_tenant_id             = "08502fd6-503a-4dfd-85b7-f13b141dc0c4"
  ld_sdk_key                  = data.terraform_remote_state.ld.outputs.api_keys["staging"]
  tailscale_proxy             = "http://outbound.tailscale.svc.cluster.local:1055"

  auth0_google_client_id     = var.auth0_google_client_id
  auth0_google_client_secret = var.auth0_google_client_secret

  mentorship_calendar_id = "c_d22a80da785e3232991f3823ba799ed91fa6f1bcc388552686a72583b23b6cd2@group.calendar.google.com"
  interview_calendar_id  = "c_ebe9f94084ac6049f47805f47b4278a4a14b6fea8d40e9cd401eda0625b449da@group.calendar.google.com"
  activity_calendar_ids = [
    "c_37094cf33afa64df838ea3f627a6799a9648285622ece424dea5fc8fced111a1@group.calendar.google.com",
  ]

  # Both non-prod environments send as the test aliases. A From address only
  # works once it is a verified Send-As on the mailbox the refresh token
  # belongs to, and test and staging already share that one machine mailbox,
  # so a staging-only pair would buy nothing but two more verifications to
  # keep alive. The cost is that a non-prod message does not name which
  # environment sent it -- read the body, not the From.
  gmail_client_id           = var.gmail_client_id
  gmail_client_secret       = var.gmail_client_secret
  gmail_refresh_token       = var.gmail_refresh_token
  kit_api_key               = var.kit_api_key
  gmail_sender_recruiting   = "recruiting-test@circlecat.org"
  gmail_sender_notification = "notification-test@circlecat.org"
  gmail_sender_mentorship   = "mentorship-test@circlecat.org"
  gmail_sender_inquiries    = "inquiries-test@circlecat.org"
  # Staging people are real colleagues: send them no email. The backend
  # reads this at start, so restart it after applying a change.
  email_sending_enabled = false
  # Gerrit is collected on prod only.
  gerrit_collection_enabled = false

  # The shared mailbox has one watch topic, owned by test. Mail to the aliases
  # is claimed here rather than on test: only one of the two may claim it, or
  # each would file the same message.
  gmail_watch_topic_name  = "purrf-gmail-nonprod"
  gmail_watch_topic_owner = false
  gmail_inbox_enabled     = true

  # The backend no longer pulls these subscriptions, so without push their
  # events wait in Pub/Sub until the seven-day retention drops them.
  pubsub_event_push_enabled = true

  # The same image test runs, in stub mode, so a staging run writes fake scores
  # and calls no LLM.
  enable_matcher    = true
  matcher_image_tag = "a88afa5237a2aabfba6887ad025a33ceee54887b"
  matcher_llm_stub  = true
}
