# Text of staff Google Chat and Teams messages, one JSON object per message.
resource "google_storage_bucket" "chat_messages" {
  name                        = "${local.name_prefix}-chat-messages"
  location                    = var.gcp_region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Edited and deleted messages cannot be read back from Google or Microsoft as
  # they were, so a stray `terraform destroy` must not empty the prod bucket.
  force_destroy = !local.is_prod

  labels = local.common_labels
}

# Backend pods run as purrf-service in every environment, so bucket access is
# granted per-bucket rather than per-environment.
resource "google_storage_bucket_iam_member" "chat_messages_backend_access" {
  bucket = google_storage_bucket.chat_messages.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:purrf-service@purrf-452300.iam.gserviceaccount.com"
}
