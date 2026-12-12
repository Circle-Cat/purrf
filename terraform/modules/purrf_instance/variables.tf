variable "env_name" {
  description = "Environment name: prod, test, or staging"
  type        = string
  validation {
    condition     = contains(["prod", "test", "staging"], var.env_name)
    error_message = "env_name must be one of: prod, test, staging."
  }
}

variable "k8s_project_id" {
  description = "GCP project ID that hosts the GKE cluster (used for Workload Identity pool binding)"
  type        = string
  default     = "circlecat"
}

variable "k8s_cluster_name" {
  description = "GKE cluster name (used for Azure Workload Identity Federation issuer URL)"
  type        = string
  default     = "dev"
}

variable "k8s_cluster_location" {
  description = "GKE cluster region or zone (used for Azure Workload Identity Federation issuer URL)"
  type        = string
  default     = "us-west1"
}

variable "base_domain" {
  description = "Base domain name"
  type        = string
  default     = "purrf.io"
}

variable "gcp_project_id" {
  description = "GCP project ID"
  type        = string
}

variable "gcp_region" {
  description = "GCP region"
  type        = string
  default     = "us-west1"
}

variable "neon_org_id" {
  type = string
}

variable "neon_region_id" {
  description = "Neon project region (immutable after creation - changing it destroys and recreates the project, database, and role). Defaults to the region every environment has used historically; override per-environment to migrate one without affecting the others."
  type        = string
  default     = "aws-us-east-1"
}

variable "cloudflare_account_id" {
  description = "Cloudflare Account ID"
  type        = string
}

variable "cloudflare_zone_id" {
  description = "Cloudflare Zone ID"
  type        = string
}

variable "microsoft_chat_code_dir" {
  type        = string
  description = "The relative path to the Microsoft Chat producer source code directory."
}

variable "microsoft_chat_entry_point" {
  type        = string
  description = "The name of the Python function to be executed for Microsoft Chat."
}

variable "microsoft_lifecycle_code_dir" {
  type        = string
  description = "The relative path to the Microsoft Lifecycle handler source code directory."
}

variable "microsoft_lifecycle_entry_point" {
  type        = string
  description = "The name of the Python function to be executed for Microsoft Lifecycle events."
}

variable "gerrit_producer_code_dir" {
  type        = string
  description = "The relative path to the Gerrit producer source code directory."
}

variable "gerrit_producer_entry_point" {
  type        = string
  description = "The name of the Python function to be executed for Gerrit events."
}

variable "auth0_callbacks" {
  type        = list(string)
  description = "Allowed callback URLs for Auth0"
}

variable "auth0_logout_urls" {
  type        = list(string)
  description = "Allowed logout URLs for Auth0"
}

variable "ingress_class_name" {
  type        = string
  description = "Kubernetes ingress class name for the app ingress"
  default     = "cloudflare-tunnel"
}

variable "jira_password" {
  type      = string
  sensitive = true

  validation {
    condition     = can(regex("^[ -~]*$", var.jira_password))
    error_message = "jira_password must be printable ASCII. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "gerrit_http_pass" {
  type      = string
  sensitive = true

  validation {
    condition     = can(regex("^[!-~]*$", var.gerrit_http_pass))
    error_message = "gerrit_http_pass must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "cf_aud_tag" {
  type = string
}

variable "azure_client_id" {
  type = string
}

variable "azure_tenant_id" {
  type = string
}

variable "teams_bot_app_id" {
  description = "Application id of the Teams bot that sends notification copies as direct messages. Empty turns Teams off."
  type        = string
  default     = ""
}

variable "ld_sdk_key" {
  description = "LaunchDarkly server-side SDK key for this environment"
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[!-~]*$", var.ld_sdk_key))
    error_message = "ld_sdk_key must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "tailscale_proxy" {
  description = "Tailscale outbound proxy URL. If empty, TAILSCALE_PROXY is not set."
  type        = string
  default     = ""
}

variable "auth0_email_disable_signup" {
  description = "Refuse email one-time-code logins from addresses with no Auth0 account yet, so only existing users can sign in that way. Google logins are unaffected."
  type        = bool
  default     = false
}

variable "auth0_google_client_id" {
  description = "Client ID of the Google OAuth app backing the Auth0 Google social connection."
  type        = string

  validation {
    condition     = can(regex("^[!-~]*$", var.auth0_google_client_id))
    error_message = "auth0_google_client_id must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "auth0_google_client_secret" {
  description = "Client secret of the Google OAuth app backing the Auth0 Google social connection."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[!-~]*$", var.auth0_google_client_secret))
    error_message = "auth0_google_client_secret must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "gmail_client_id" {
  description = "Client ID of the Google OAuth app used to send/read recruiting candidate emails (purrf-auth GCP project)."
  type        = string

  validation {
    condition     = can(regex("^[!-~]*$", var.gmail_client_id))
    error_message = "gmail_client_id must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "gmail_client_secret" {
  description = "Client secret paired with gmail_client_id (purrf-auth GCP project)."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[!-~]*$", var.gmail_client_secret))
    error_message = "gmail_client_secret must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "gmail_refresh_token" {
  description = "OAuth refresh token authorizing send/read on the sender mailbox. Minted once via interactive consent; not Terraform-managed."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[!-~]*$", var.gmail_refresh_token))
    error_message = "gmail_refresh_token must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "gmail_sender_recruiting" {
  description = "From address for recruiting email. Must be a verified Send-As on the mailbox gmail_refresh_token belongs to."
  type        = string
}

variable "gmail_sender_notification" {
  description = "From address for system notification emails."
  type        = string
}

variable "gmail_sender_mentorship" {
  description = "From address of the mentorship Inbox: its replies are sent from it, and with gmail_inbox_enabled new mail to it is claimed. Must be a verified Send-As on the mailbox. Empty: no mentorship Inbox in this environment."
  type        = string
  default     = ""
}

variable "gmail_sender_inquiries" {
  description = "From address of the inquiries Inbox: its replies are sent from it, and with gmail_inbox_enabled new mail to it is claimed. Must be a verified Send-As on the mailbox. Empty: no inquiries Inbox in this environment."
  type        = string
  default     = ""
}

variable "email_sending_enabled" {
  description = "Send email through Gmail. False refuses every send (notifications are marked failed, Inbox replies and recruiting emails answer with an error) while reading the mailbox carries on. Off on test and staging, whose copies of prod people are real colleagues."
  type        = bool
  default     = true
}

variable "gerrit_collection_enabled" {
  description = "Store Gerrit events from Pub/Sub pushes; off, they are acknowledged and dropped. The backend reads this at start, so restart it after applying a change."
  type        = bool
  default     = false
}

variable "gmail_inbox_enabled" {
  description = "Claim new mail sent to the mentorship, recruiting and inquiries senders for this environment's Inbox. Environments sharing a mailbox and its aliases (test and staging) must not both turn it on, or each would file the same mail."
  type        = bool
  default     = false
}

variable "gmail_inbox_unsorted_enabled" {
  description = "With gmail_inbox_enabled, also claim new mail sent to no Send-As alias (straight to the mailbox) for the Unsorted inbox. Every environment on a mailbox sees that mail, so only one may turn it on."
  type        = bool
  default     = false
}

variable "mentorship_calendar_id" {
  description = "Secondary calendar under user_email that mentorship meetings are created on and deleted from. MUST differ between prod and non-prod: Calendar event ids are scoped per calendar, so sharing one calendar let a delete driven by restored prod data remove the real prod event. The calendar must be OWNED by user_email -- the DWD grant is calendar.events.owned, so a calendar merely shared in will 403 at runtime. No default on purpose: a wrong or missing value costs real meetings, so it must fail at apply time."
  type        = string
}

variable "interview_calendar_id" {
  description = "Secondary calendar under user_email that recruiting interview meetings are created on, patched on and deleted from. Same per-environment and ownership requirements as mentorship_calendar_id. Cancellation here is automation-driven (advance / reject / blacklist, and the blacklist sweep covers every application), so a shared calendar lets one environment delete another's real interviews in bulk."
  type        = string
}

variable "activity_calendar_ids" {
  description = "Shared calendars whose meetings count towards work activity and are offered as Data Search sources, beside members' own calendars, which always count. A calendar shared to user_email but not listed here is ignored, though its meetings still count when they are on a member's own calendar. No default, so every environment states its list."
  type        = list(string)
}

variable "enable_matcher" {
  description = "Provision the mentorship matcher: its secrets, service account, image pull access and Cloud Run job. Off by default while the pipeline is being brought up on test."
  type        = bool
  default     = false
}

variable "matcher_image_tag" {
  description = "Tag of the matcher image in the shared purrf-matcher repository in the project's us-west1 Artifact Registry. Explicit rather than a floating tag such as main: a run has to be traceable to the code that produced it. Empty leaves the job uncreated -- Cloud Run rejects a job whose image does not exist."
  type        = string
  default     = ""
}

variable "matcher_llm_stub" {
  description = "Run the matcher with no LLM: it writes fake scores and marks its output +llm-stub, and the LLM key secret gets a placeholder so the job can be created without a real key. For wiring the pipeline end to end; turn off before a real round, after adding the real key by hand."
  type        = bool
  default     = false
}

variable "matcher_llm_concurrency" {
  description = "How many scoring calls the matcher has in flight at once."
  type        = number
  default     = 4
}

variable "gmail_watch_topic_name" {
  description = "Pub/Sub topic the mailbox's Gmail watch publishes to, shared by every environment on that mailbox. Empty disables Gmail push for this environment."
  type        = string
  default     = ""
}

variable "gmail_watch_topic_owner" {
  description = "Whether this environment creates the shared topic and grants Gmail publish on it. Exactly one environment per mailbox sets this."
  type        = bool
  default     = false
}

variable "pubsub_event_push_enabled" {
  description = "Deliver Google Chat, Microsoft Teams and Gerrit events by Pub/Sub push through the gateway Worker instead of leaving them for the hourly sync pull. The Worker route, the Access application destination and the backend endpoint must all be live in this environment before it is turned on."
  type        = bool
  default     = false
}

variable "kit_api_key" {
  description = "Kit v4 API key for mentorship notifications. Empty leaves sending unavailable."
  type        = string
  sensitive   = true
  default     = ""

  validation {
    condition     = can(regex("^[!-~]*$", var.kit_api_key))
    error_message = "kit_api_key must be printable ASCII with no spaces. A pasted value can carry an invisible character such as U+2028 or trailing text; copy it again."
  }
}

variable "github_app_id" {
  description = "ID of the GitHub App that reads code activity. Empty, with the other two github_app_ values, leaves GitHub sync off."
  type        = string
  default     = ""

  validation {
    condition     = can(regex("^[0-9]*$", var.github_app_id))
    error_message = "github_app_id must be digits only."
  }
}

variable "github_app_installation_id" {
  description = "ID of that App's installation on the Circle-Cat organization."
  type        = string
  default     = ""

  validation {
    condition     = can(regex("^[0-9]*$", var.github_app_installation_id))
    error_message = "github_app_installation_id must be digits only."
  }
}

variable "github_app_private_key" {
  description = "That App's PEM private key, the whole file content."
  type        = string
  sensitive   = true
  default     = ""

  validation {
    condition     = var.github_app_private_key == "" || startswith(var.github_app_private_key, "-----BEGIN")
    error_message = "github_app_private_key must be the PEM file content, starting with -----BEGIN. Pass it as \"$(cat key.pem)\"."
  }
}

variable "linear_client_id" {
  description = "Client ID of the Linear OAuth app that reads finished tasks. Empty, or linear_client_secret empty, leaves Linear sync off."
  type        = string
  default     = ""
}

variable "linear_client_secret" {
  description = "That app's client secret."
  type        = string
  sensitive   = true
  default     = ""
}

variable "alerting" {
  description = "Where Cloud Monitoring alerts go: a mailbox, and the ID of a Google Chat space that has the Google Cloud Monitoring app installed (empty: email only). Null creates no alerting at all. Policies are made in the GCP project and, for the backend's pods and logs, in k8s_project_id."
  type = object({
    email      = string
    chat_space = string
  })
  default = null
}

variable "expected_chat_subscriptions" {
  description = "Chats this environment must stay subscribed to, checked daily: Teams chat ids and Google Chat spaces as spaces/<id>. Empty lists check nothing."
  type = object({
    teams_chats        = list(string)
    google_chat_spaces = list(string)
  })
  default = {
    teams_chats        = []
    google_chat_spaces = []
  }
}
