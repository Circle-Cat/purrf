variable "jira_password" {
  type      = string
  sensitive = true
}

variable "gerrit_http_pass" {
  type      = string
  sensitive = true
}

variable "github_app_private_key" {
  description = "PEM private key of the GitHub App that reads code activity; supply via TF_VAR_github_app_private_key=\"$(cat key.pem)\"."
  type        = string
  sensitive   = true
}

variable "auth0_google_client_id" {
  description = "OAuth 2.0 Web Client ID from the purrf-auth GCP project, backing the Auth0 Google social connection."
  type        = string
}

variable "auth0_google_client_secret" {
  description = "OAuth 2.0 client secret paired with auth0_google_client_id (purrf-auth GCP project)."
  type        = string
  sensitive   = true
}

variable "gmail_client_id" {
  description = "OAuth 2.0 client ID for the Gmail candidate-email integration (purrf-452300 GCP project; users.watch requires the topic and the client in the same project)."
  type        = string
}

variable "gmail_client_secret" {
  description = "OAuth 2.0 client secret paired with gmail_client_id (purrf-452300 GCP project)."
  type        = string
  sensitive   = true
}

variable "gmail_refresh_token" {
  description = "OAuth refresh token for purrf@circlecat.org, the mailbox non-prod sends and reads as. Minted once via interactive consent (gmail.send + gmail.readonly); supply via TF_VAR."
  type        = string
  sensitive   = true
}

variable "linear_client_id" {
  description = "Client ID of the Linear OAuth app that reads finished tasks; supply via TF_VAR. Empty leaves Linear sync off."
  type        = string
  default     = ""
}

variable "linear_client_secret" {
  description = "Client secret of that Linear OAuth app; supply via TF_VAR. Empty leaves Linear sync off."
  type        = string
  sensitive   = true
  default     = ""
}

variable "kit_api_key" {
  description = "Kit v4 API key for mentorship notifications; supply via TF_VAR. Empty leaves sending unavailable."
  type        = string
  sensitive   = true
  default     = ""
}
