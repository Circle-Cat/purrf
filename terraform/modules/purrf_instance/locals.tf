locals {
  # Derived values based on environment configuration
  is_prod = var.env_name == "prod"

  name_prefix = "purrf-${var.env_name}"

  subdomain_prefix  = local.is_prod ? "" : "${var.env_name}-"
  env_domain_prefix = local.is_prod ? "" : "${var.env_name}."

  domains = {
    main  = "${local.env_domain_prefix}${var.base_domain}"
    api   = "${local.subdomain_prefix}api.${var.base_domain}"
    login = "${local.subdomain_prefix}login.${var.base_domain}"
    cf    = "${local.subdomain_prefix}cf.${var.base_domain}"
    # Worker-only hostname for Pub/Sub push. Nothing is served from an origin
    # here: the DNS record is a placeholder address behind Cloudflare's proxy
    # and a Worker route answers every request.
    hook = "${local.subdomain_prefix}hook.${var.base_domain}"
    # Course files get their own origin so course JavaScript cannot read the
    # app's CF_Authorization cookie. Authenticated by a signed path token, not
    # a cookie, so this host is absent from the Access application
    # (bootstrap/global/main.tf).
    training_content = "${local.subdomain_prefix}training-content.${var.base_domain}"
  }

  common_labels = {
    env        = var.env_name
    managed_by = "terraform"
    project    = "purrf"
  }
}

locals {
  # Neon database
  neon_project_name        = "${local.name_prefix}-neon"
  neon_db_name             = "${local.name_prefix}-db"
  neon_owner_role_name     = "${local.name_prefix}-owner"
  raw_host                 = data.neon_branch_endpoints.all.endpoints[0].host
  pooler_host              = replace(local.raw_host, "/^(ep-[^.]+)/", "$1-pooler")
  app_sqlalchemy_async_url = "postgresql+asyncpg://${neon_role.this.name}:${neon_role.this.password}@${local.pooler_host}/${neon_database.this.name}?ssl=require"
}

locals {
  # Mentorship matcher. The image repository is shared by every environment
  # and is not managed here (see matching.tf).
  matcher_image_project    = var.gcp_project_id
  matcher_image_location   = "us-west1"
  matcher_image_repository = "purrf-matcher"

  # Cloud Run rejects a job whose image does not exist, so the job waits for a
  # tag that names one.
  matcher_job_enabled = var.enable_matcher && var.matcher_image_tag != ""
}

locals {
  # Pub/Sub
  # Gerrit's topic and webhook function exist only where its events are kept.
  pubsub_names = concat(
    ["chat-google-events", "chat-microsoft-events"],
    var.gerrit_collection_enabled ? ["gerrit-events"] : [],
  )

  # Gateway Worker paths for the subscriptions that can be delivered by push.
  # A subscription absent here, or every one while pubsub_event_push_enabled
  # is off, stays a pull subscription drained by the hourly sync.
  pubsub_push_paths = {
    "chat-google-events"    = "/pubsub/push/google-chat"
    "chat-microsoft-events" = "/pubsub/push/microsoft-chat"
    "gerrit-events"         = "/pubsub/push/gerrit"
  }

  # A pushed message is processed while Pub/Sub waits, and a Google Chat batch
  # lists the whole directory, so the ack deadline is longer than for pull.
  # More delivery attempts, spread by the retry policy's backoff, keep a
  # backend restart from sending messages to the dead-letter topic.
  pubsub_map = {
    for name in local.pubsub_names : name => {
      full_name             = "${local.name_prefix}-${name}"
      push_path             = var.pubsub_event_push_enabled ? lookup(local.pubsub_push_paths, name, null) : null
      ack_deadline_seconds  = var.pubsub_event_push_enabled && contains(keys(local.pubsub_push_paths), name) ? 120 : 20
      max_delivery_attempts = var.pubsub_event_push_enabled && contains(keys(local.pubsub_push_paths), name) ? 10 : 5
    }
  }
}

locals {
  # Cloud Functions
  functions_config = merge(
    {
      "microsoft-chat" = {
        source_dir  = "${path.module}/${var.microsoft_chat_code_dir}"
        entry_point = var.microsoft_chat_entry_point
        memory_mb   = 256
        need_redis  = true
        env_vars = {
          PROJECT_ID = var.gcp_project_id
          TOPIC_ID   = google_pubsub_topic.topics["chat-microsoft-events"].name
        }
      },
      "microsoft-chat-lifecycle" = {
        source_dir  = "${path.module}/${var.microsoft_lifecycle_code_dir}"
        entry_point = var.microsoft_lifecycle_entry_point
        memory_mb   = 256
        need_redis  = true
        env_vars = {
          AZURE_CLIENT_ID = var.azure_client_id
          AZURE_TENANT_ID = var.azure_tenant_id
        }
      },
    },
    var.gerrit_collection_enabled ? {
      "gerrit-events" = {
        source_dir  = "${path.module}/${var.gerrit_producer_code_dir}"
        entry_point = var.gerrit_producer_entry_point
        memory_mb   = 256
        need_redis  = true
        env_vars = {
          PROJECT_ID = var.gcp_project_id
          TOPIC_ID   = google_pubsub_topic.topics["gerrit-events"].name
        }
      }
    } : {},
  )
}

