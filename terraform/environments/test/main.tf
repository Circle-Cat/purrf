data "terraform_remote_state" "ld" {
  backend = "gcs"
  config = {
    bucket = "purrf-terraform-state"
    prefix = "launchdarkly"
  }
}

# Create a Purrf instance for the test environment.
module "purrf_instance" {
  source = "../../modules/purrf_instance"

  env_name              = "test"
  gcp_project_id        = "purrf-452300"
  k8s_project_id        = "circlecat"
  ingress_class_name    = "cloudflare-tunnel"
  auth0_callbacks       = ["https://ccat-dev.cloudflareaccess.com/cdn-cgi/access/callback"]
  auth0_logout_urls     = ["https://ccat-dev.cloudflareaccess.com/cdn-cgi/access/logout"]
  neon_org_id           = "org-restless-scene-93869523"
  neon_region_id        = "aws-us-west-2"
  cloudflare_account_id = "0fc5fc1f83592f6c1bdc89b240469324"
  cloudflare_zone_id    = "9a0308ba411ef3466582881dcd274f18"

  gmail_watch_topic_name  = "purrf-gmail-nonprod"
  gmail_watch_topic_owner = true

  pubsub_event_push_enabled = true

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
  cf_aud_tag                  = "8187a0acb20eed9fe7b5d2290977c85490f6c7f3844595f521dc6f3328ca37d0"
  azure_client_id             = "8f3f85f2-be71-4ed5-95e8-3c777f4c6e13"
  azure_tenant_id             = "08502fd6-503a-4dfd-85b7-f13b141dc0c4"
  teams_bot_app_id            = module.teams_bot.app_id
  ld_sdk_key                  = data.terraform_remote_state.ld.outputs.api_keys["test"]

  auth0_google_client_id     = var.auth0_google_client_id
  auth0_google_client_secret = var.auth0_google_client_secret

  mentorship_calendar_id = "c_d22a80da785e3232991f3823ba799ed91fa6f1bcc388552686a72583b23b6cd2@group.calendar.google.com"
  interview_calendar_id  = "c_ebe9f94084ac6049f47805f47b4278a4a14b6fea8d40e9cd401eda0625b449da@group.calendar.google.com"
  activity_calendar_ids = [
    "c_37094cf33afa64df838ea3f627a6799a9648285622ece424dea5fc8fced111a1@group.calendar.google.com",
  ]

  gmail_client_id           = var.gmail_client_id
  gmail_client_secret       = var.gmail_client_secret
  gmail_refresh_token       = var.gmail_refresh_token
  kit_api_key               = var.kit_api_key
  gmail_sender_recruiting   = "recruiting-test@circlecat.org"
  gmail_sender_notification = "notification-test@circlecat.org"
  gmail_sender_mentorship   = "mentorship-test@circlecat.org"
  gmail_sender_inquiries    = "inquiries-test@circlecat.org"
  # Send no email from test; see staging's main.tf.
  email_sending_enabled = false
  # Gerrit is collected on prod only.
  gerrit_collection_enabled = false
  # Staging claims the aliases' mail; see its main.tf.
  gmail_inbox_enabled = false

  # The matcher pipeline is brought up here first. Setting matcher_image_tag
  # to an image pushed to the shared repository is what creates the job. The
  # tag is the purrf-matcher commit the image was built from.
  enable_matcher    = true
  matcher_image_tag = "a88afa5237a2aabfba6887ad025a33ceee54887b"
  matcher_llm_stub  = true
}


# The bot that sends Purrf notifications as Teams direct messages. The Teams
# app that carries it is uploaded by hand and installed only for testers, so
# this environment cannot message anyone else.
module "teams_bot" {
  source = "../../modules/teams_bot"

  name = "purrf-bot-test"
  federated_identities = {
    backend = {
      issuer  = "https://container.googleapis.com/v1/projects/circlecat/locations/us-west1/clusters/dev"
      subject = "system:serviceaccount:purrf-test:purrf-test"
    }
  }
}
