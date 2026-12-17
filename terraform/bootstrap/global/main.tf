# The backend sets no CORS headers, so this ruleset and the Access
# applications below are the whole of purrf's CORS policy. Never add a
# training-content host: it runs third-party course JavaScript, which must not
# be able to read API responses. The work guide gets one endpoint and no more:
# its editor page loads a script from a CDN.
resource "cloudflare_ruleset" "cors_headers" {
  zone_id = local.zone_id
  name    = "default"
  kind    = "zone"
  phase   = "http_response_headers_transform"

  rules = concat([
    for env in local.environments : {
      action      = "rewrite"
      description = "CORS Header for Purrf ${env.name}"
      enabled     = true

      expression = "(http.host eq \"${env.api_host}\" and http.request.uri.path wildcard r\"/api/*\")"

      action_parameters = {
        headers = {
          "Access-Control-Allow-Origin" = {
            operation = "set"
            value     = "https://${env.origin_web}"
          }
          "Access-Control-Allow-Methods" = {
            operation = "set"
            value     = "GET, POST, OPTIONS, DELETE, PUT, PATCH"
          }
          "Access-Control-Allow-Headers" = {
            operation = "set"
            value     = "Content-Type, Authorization"
          }
          "Access-Control-Allow-Credentials" = {
            operation = "set"
            value     = "true"
          }
        }
      }
    }
    ], [
    {
      # After the rule above, whose value it replaces: the guide shows readers
      # the pages their own permissions call for.
      action      = "rewrite"
      description = "CORS Header for the work guide to read permissions"
      enabled     = true

      expression = "(http.host eq \"${local.environments.prod.api_host}\" and http.request.uri.path eq \"/api/permissions/me\" and any(http.request.headers[\"origin\"][*] eq \"https://${local.purrf_guide_host}\"))"

      action_parameters = {
        headers = {
          "Access-Control-Allow-Origin" = {
            operation = "set"
            value     = "https://${local.purrf_guide_host}"
          }
        }
      }
    }
  ])
}

resource "cloudflare_ruleset" "global_waf" {
  zone_id = local.zone_id
  name    = "Allow Microsoft and Gerrit IPs only"
  kind    = "zone"
  phase   = "http_request_firewall_custom"

  rules = [
    for key, env in local.environments : {
      action = "block"
      expression = format("(http.host eq \"%s\") and not ip.src in {%s}",
        env.cf_host,
      join(" ", local.webhook_ips))
      description = "IP Restriction for ${env.name}"
      enabled     = true
    }
  ]
}

# Get purrf project details
data "google_project" "main_gcp_project_data" {
  project_id = var.main_gcp_project_id
}

# Get circlecat project details
data "google_project" "circlecat_project_data" {
  project_id = var.circlecat_project_id
}

# Get circlecat-prod-iad project details
data "google_project" "circlecat_prod_iad_project_data" {
  project_id = var.circlecat_prod_iad_project_id
}

# Gmail's OAuth client lives in this project, because users.watch only accepts
# a topic in the project of the client that issued the token. Enabled here
# rather than in purrf_instance so that one state owns it, not one per
# environment.
resource "google_project_service" "gmail" {
  project = var.main_gcp_project_id
  service = "gmail.googleapis.com"
}

# Define an Access Context Manager policy for VPC Service Controls perimeter
resource "google_access_context_manager_access_policy" "purrf_internal" {
  parent = "organizations/${var.organization_id}"
  scopes = ["projects/${data.google_project.main_gcp_project_data.number}"]
  title  = "purrf_internal"
}

# Create a VPC Service Controls perimeter to protect the Purrf project
resource "google_access_context_manager_service_perimeter" "purrf_primary_perimeter" {
  description               = "Perimeter covering the Purrf project and Circlecat's main network."
  name                      = "accessPolicies/${google_access_context_manager_access_policy.purrf_internal.name}/servicePerimeters/purrf_primary_perimeter"
  parent                    = "accessPolicies/${google_access_context_manager_access_policy.purrf_internal.name}"
  perimeter_type            = "PERIMETER_TYPE_REGULAR"
  title                     = "purrf-primary-perimeter"
  use_explicit_dry_run_spec = false
  status {
    access_levels = []
    resources = [
      "projects/${data.google_project.main_gcp_project_data.number}",
    ]
    restricted_services = ["cloudfunctions.googleapis.com"]

    # Egress policy: allow perimeter resources to call any service
    egress_policies {
      egress_from {
        identities         = []
        identity_type      = "ANY_IDENTITY"
        source_restriction = null
      }
      egress_to {
        external_resources = []
        resources          = ["*"]
        operations {
          service_name = "*"
        }
      }
    }

    # Ingress policy: allow traffic from Circlecat's main VPC network
    ingress_policies {
      ingress_from {
        identities    = []
        identity_type = "ANY_IDENTITY"
        sources {
          access_level = null
          resource     = "//compute.googleapis.com/${data.google_project.circlecat_project_data.id}/global/networks/main"
        }
      }
      ingress_to {
        resources = ["*"]
        operations {
          service_name = "*"
        }
      }
    }

    # Ingress policy: allow traffic from circlecat-prod-iad's main VPC network (staging cloudflare2-tunnel)
    ingress_policies {
      ingress_from {
        identities    = []
        identity_type = "ANY_IDENTITY"
        sources {
          access_level = null
          resource     = "//compute.googleapis.com/${data.google_project.circlecat_prod_iad_project_data.id}/global/networks/main"
        }
      }
      ingress_to {
        resources = ["*"]
        operations {
          service_name = "*"
        }
      }
    }

    # Ingress policy: allow traffic from a specific user
    ingress_policies {
      ingress_from {
        identities    = ["user:yuji@circlecat.org", "user:yhuang@circlecat.org"]
        identity_type = null
        sources {
          access_level = "*"
          resource     = null
        }
      }
      ingress_to {
        resources = ["*"]
        operations {
          service_name = "*"
        }
      }
    }
  }
}

data "terraform_remote_state" "test_env" {
  backend = "gcs"
  config = {
    bucket = "purrf-terraform-state"
    prefix = "test"
  }
}

data "terraform_remote_state" "prod_env" {
  backend = "gcs"
  config = {
    bucket = "purrf-terraform-state"
    prefix = "prod"
  }
}

data "terraform_remote_state" "staging_env" {
  backend = "gcs"
  config = {
    bucket = "purrf-terraform-state"
    prefix = "staging"
  }
}

resource "cloudflare_pages_project" "purrf_production" {
  account_id        = local.cloudflare_account_id
  name              = "purrf"
  production_branch = "prod"
  build_config = {
    build_command = <<EOF
if [ "$CF_PAGES_BRANCH" = "prod" ]; then
  API_URL=$VITE_API_BASE_URL
  AUTH0_CLIENT=$VITE_AUTH0_CLIENT_ID
  AUTH0_DOMAIN=$VITE_AUTH0_DOMAIN
  LD_CLIENT=$PROD_LAUNCHDARKLY_CLIENT_ID
  DEPLOY_ENV=prod
elif [ "$CF_PAGES_BRANCH" = "staging" ]; then
  API_URL=$STAGING_API_BASE_URL
  AUTH0_CLIENT=$STAGING_AUTH0_CLIENT_ID
  AUTH0_DOMAIN=$STAGING_AUTH0_DOMAIN
  LD_CLIENT=$STAGING_LAUNCHDARKLY_CLIENT_ID
  DEPLOY_ENV=staging
else
  API_URL=$TEST_API_BASE_URL
  AUTH0_CLIENT=$TEST_AUTH0_CLIENT_ID
  AUTH0_DOMAIN=$TEST_AUTH0_DOMAIN
  LD_CLIENT=$TEST_LAUNCHDARKLY_CLIENT_ID
  DEPLOY_ENV=test
fi
go run github.com/bazelbuild/bazelisk@latest build //frontend:dist \
  --action_env=VITE_API_BASE_URL=$API_URL \
  --action_env=VITE_AUTH0_CLIENT_ID=$AUTH0_CLIENT \
  --action_env=VITE_AUTH0_DOMAIN=$AUTH0_DOMAIN \
  --action_env=VITE_CF_ACCESS_TENANT_DOMAIN=$VITE_CF_ACCESS_TENANT_DOMAIN \
  --action_env=VITE_LAUNCHDARKLY_CLIENT_ID=$LD_CLIENT \
  --action_env=VITE_DEPLOY_ENV=$DEPLOY_ENV \
  && rm -rf dist && cp -rL bazel-bin/frontend/dist dist && chmod -R u+w dist
EOF

    # Pages refuses an output directory that links outside the repository, as
    # bazel-bin does, so the build copies the site into a real one.
    destination_dir = "dist"
    root_dir        = ""
  }
  source = {
    type = "github"
    config = {
      owner                          = "Circle-Cat"
      repo_name                      = "purrf"
      production_branch              = "prod"
      production_deployments_enabled = true
      pr_comments_enabled            = true
      preview_deployment_setting     = "custom"
      preview_branch_includes = [
        "main",
        "staging",
      ]
      path_includes = [
        "frontend/*",
      ]
    }
  }
  deployment_configs = {
    preview = {
      always_use_latest_compatibility_date = false
      build_image_major_version            = 3
      compatibility_date                   = "2025-09-18"
      env_vars = {
        "TEST_API_BASE_URL" = {
          type  = "plain_text"
          value = "https://${local.environments.test.api_host}"
        }
        "STAGING_API_BASE_URL" = {
          type  = "plain_text"
          value = "https://${local.environments.staging.api_host}"
        }
        "TEST_AUTH0_CLIENT_ID" = {
          type  = "plain_text"
          value = data.terraform_remote_state.test_env.outputs.auth0_client_id
        }
        "STAGING_AUTH0_CLIENT_ID" = {
          type  = "plain_text"
          value = data.terraform_remote_state.staging_env.outputs.auth0_client_id
        }
        "TEST_AUTH0_DOMAIN" = {
          type  = "plain_text"
          value = "test-login.purrf.io"
        }
        "STAGING_AUTH0_DOMAIN" = {
          type  = "plain_text"
          value = "staging-login.purrf.io"
        }
        "TEST_LAUNCHDARKLY_CLIENT_ID" = {
          type  = "plain_text"
          value = data.terraform_remote_state.test_env.outputs.launchdarkly_client_id
        }
        "STAGING_LAUNCHDARKLY_CLIENT_ID" = {
          type  = "plain_text"
          value = data.terraform_remote_state.staging_env.outputs.launchdarkly_client_id
        }
        "VITE_CF_ACCESS_TENANT_DOMAIN" = {
          type  = "plain_text"
          value = "ccat-dev.cloudflareaccess.com"
        }
        "SKIP_DEPENDENCY_INSTALL" = {
          type  = "plain_text"
          value = "true"
        }
      }
      fail_open = true
    }
    production = {
      always_use_latest_compatibility_date = false
      build_image_major_version            = 3
      compatibility_date                   = "2025-09-18"
      env_vars = {
        "VITE_API_BASE_URL" = {
          type  = "plain_text"
          value = "https://${local.environments.prod.api_host}"

        }
        "VITE_AUTH0_CLIENT_ID" = {
          type  = "plain_text"
          value = data.terraform_remote_state.prod_env.outputs.auth0_client_id
        }
        "VITE_AUTH0_DOMAIN" = {
          type  = "plain_text"
          value = "login.purrf.io"
        }
        "VITE_CF_ACCESS_TENANT_DOMAIN" = {
          type  = "plain_text"
          value = "ccat-dev.cloudflareaccess.com"
        }
        "PROD_LAUNCHDARKLY_CLIENT_ID" = {
          type  = "plain_text"
          value = data.terraform_remote_state.prod_env.outputs.launchdarkly_client_id
        }
        "SKIP_DEPENDENCY_INSTALL" = {
          type  = "plain_text"
          value = "true"
        }
      }
      fail_open = true
    }
  }
}

resource "cloudflare_pages_domain" "purrf_io_prod" {
  account_id   = local.cloudflare_account_id
  project_name = "purrf"
  name         = "purrf.io"
}

resource "cloudflare_pages_domain" "purrf_io_test" {
  account_id   = local.cloudflare_account_id
  project_name = "purrf"
  name         = "test.purrf.io"
}

resource "cloudflare_pages_domain" "purrf_io_staging" {
  account_id   = local.cloudflare_account_id
  project_name = "purrf"
  name         = "staging.purrf.io"
}


resource "cloudflare_dns_record" "api_prod" {
  zone_id = local.zone_id
  name    = "api"
  type    = "CNAME"
  content = "c65a2ea6-84c7-4dec-b860-035393e1c402.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "cf_prod" {
  zone_id = local.zone_id
  name    = "cf"
  type    = "CNAME"
  content = "dd604706-9340-414a-8afb-2bf673049bbd.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "root_prod" {
  zone_id = local.zone_id
  name    = "@"
  type    = "CNAME"
  content = "purrf.pages.dev"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "login_prod" {
  zone_id = local.zone_id
  name    = "login"
  type    = "CNAME"
  content = "purrf-prod-cd-aghawplri72sh97p.edge.tenants.us.auth0.com"
  proxied = false
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "login_test" {
  zone_id = local.zone_id
  name    = "test-login"
  type    = "CNAME"
  content = data.terraform_remote_state.test_env.outputs.auth0_custom_domain_cname
  # Proxied since 2026-05-23 (dashboard change); codified to match the live
  # record. Note prod/staging login records are DNS-only.
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "api_test" {
  zone_id = local.zone_id
  name    = "test-api"
  type    = "CNAME"
  content = "0a108bed-55ea-4c18-88b3-fd9bb68105ae.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "api_staging" {
  zone_id = local.zone_id
  name    = "staging-api"
  type    = "CNAME"
  content = "c65a2ea6-84c7-4dec-b860-035393e1c402.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "cf_test" {
  zone_id = local.zone_id
  name    = "test-cf"
  type    = "CNAME"
  content = "dd604706-9340-414a-8afb-2bf673049bbd.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

resource "cloudflare_dns_record" "root_test" {
  zone_id = local.zone_id
  name    = "test"
  type    = "CNAME"
  content = "main.purrf.pages.dev"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

# SCORM course files, test only for now. Same tunnel and backend as test-api;
# only the hostname makes it a separate origin.
#
# This host must stay out of the Access application below and out of the CORS
# ruleset at the top of this file. Access cookies are host-only and readable
# from JavaScript (http_only_cookie_attribute = false), so an Access
# application here would hand every course package a valid identity token.
# Requests carry a signed path token instead
# (random_password.training_token_signing_key in the purrf_instance module).
#
# staging got the same record by hand; prod's is training_content_prod below.
resource "cloudflare_dns_record" "training_content_test" {
  zone_id = local.zone_id
  name    = "test-training-content"
  type    = "CNAME"
  # The test cluster's cloudflare-tunnel ingress controller, same tunnel as
  # api_test above. staging and prod ride c65a2ea6 (cloudflare2-tunnel).
  content = "0a108bed-55ea-4c18-88b3-fd9bb68105ae.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

# prod's course files, on prod's tunnel like api_prod. Everything said above
# about keeping the test host out of Access and CORS holds here too.
resource "cloudflare_dns_record" "training_content_prod" {
  zone_id = local.zone_id
  name    = "training-content"
  type    = "CNAME"
  content = "c65a2ea6-84c7-4dec-b860-035393e1c402.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [
      comment,
    ]
  }
}

# CF-function route for staging reuses the existing tunnel (CF functions remain in purrf-452300).
resource "cloudflare_dns_record" "cf_staging" {
  zone_id = local.zone_id
  name    = "staging-cf"
  type    = "CNAME"
  content = "dd604706-9340-414a-8afb-2bf673049bbd.cfargotunnel.com"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}

resource "cloudflare_dns_record" "root_staging" {
  zone_id = local.zone_id
  name    = "staging"
  type    = "CNAME"
  content = "staging.purrf.pages.dev"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}

resource "cloudflare_dns_record" "login_staging" {
  zone_id = local.zone_id
  name    = "staging-login"
  type    = "CNAME"
  content = data.terraform_remote_state.staging_env.outputs.auth0_custom_domain_cname
  proxied = false
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}

resource "cloudflare_zero_trust_tunnel_cloudflared_config" "gcp_tunnel_config" {
  account_id = local.cloudflare_account_id
  tunnel_id  = local.cloudflare_tunnel_id

  config = {
    ingress = concat(
      flatten([
        for env_key, env_cfg in local.environments : [
          for func_name in local.google_cloud_function_names : {
            hostname = env_cfg.cf_host
            path     = "/purrf-${env_cfg.name}-${func_name}"
            service  = "https://${env_cfg.gcp_region}-purrf-452300.cloudfunctions.net"
            origin_request = {
              http_host_header = "${env_cfg.gcp_region}-purrf-452300.cloudfunctions.net"
            }
          }
        ]
      ]),
      [{
        service = "http_status:404"
      }]
    )
  }
}

resource "cloudflare_zero_trust_access_application" "purrf_app" {
  account_id = local.cloudflare_account_id
  name       = "purrf"
  domain     = local.environments.prod.origin_web
  type       = "self_hosted"
  # Never add a training-content host: Access cookies are host-only and
  # JS-readable, so an application here would give course JavaScript a valid
  # identity token. See cloudflare_dns_record.training_content_test.
  destinations = [
    { type = "public", uri = local.environments.prod.origin_web },
    { type = "public", uri = local.environments.prod.api_host },
  ]
  # Single IdP + auto-redirect, as on test and staging: the backend reads the
  # user's identity from the custom claims only the Auth0 OIDC IdP puts in the
  # Access token, so a login through any other IdP arrives with no sub.
  allowed_idps         = [cloudflare_zero_trust_access_identity_provider.mentorship_login_prod.id]
  session_duration     = "24h"
  app_launcher_visible = true

  auto_redirect_to_identity = true
  cors_headers = {
    allow_all_methods = true
    allow_credentials = true
    allowed_headers   = ["content-type"]
    allowed_origins   = ["https://${local.environments.prod.origin_web}"]
  }
  enable_binding_cookie      = false
  http_only_cookie_attribute = false
  options_preflight_bypass   = false
  policies = [
    {
      id         = "db15487b-4f79-4f3a-a267-1a7be4fe19f8"
      precedence = 1

    },
    { # Auth0
      id         = "791a5e24-4a75-4d7e-9f7d-5fafd25a1602"
      precedence = 2
    },
    { # Uptime Kuma health checks (see the uptime_kuma policy resource).
      id         = cloudflare_zero_trust_access_policy.uptime_kuma.id
      precedence = 3
    },
  ]
}

resource "cloudflare_zero_trust_access_identity_provider" "mentorship_login_prod" {
  account_id = local.cloudflare_account_id
  name       = "Mentorship Login"
  type       = "oidc"

  config = {
    auth_url  = "https://login.purrf.io/authorize"
    token_url = "https://login.purrf.io/oauth/token"
    certs_url = "https://login.purrf.io/.well-known/jwks.json"
    client_id = data.terraform_remote_state.prod_env.outputs.auth0_client_id

    scopes = [
      "openid",
      "email",
      "profile",
    ]

    # The backend reads these from the Access token's custom claims; without
    # email_verified every login is refused as untrusted. Same set as staging.
    claims = [
      "email",
      "sub",
      "iat",
      "given_name",
      "family_name",
      "email_verified",
      "picture",
    ]

    email_claim_name = "aud"
    pkce_enabled     = true
  }
}

resource "cloudflare_zero_trust_access_identity_provider" "mentorship_login_test" {
  account_id = local.cloudflare_account_id
  name       = "Test Mentorship Login"
  type       = "oidc"

  config = {
    auth_url      = "https://test-login.purrf.io/authorize"
    token_url     = "https://test-login.purrf.io/oauth/token"
    certs_url     = "https://test-login.purrf.io/.well-known/jwks.json"
    client_id     = data.terraform_remote_state.test_env.outputs.auth0_client_id
    client_secret = data.terraform_remote_state.test_env.outputs.auth0_client_secret

    scopes = [
      "openid",
      "email",
      "profile",
    ]

    # Matches the live IdP: the extra identity/diagnostic claims were added
    # in the dashboard while debugging test logins (login_diag) and
    # phone_number was dropped; codified as-is.
    claims = [
      "email",
      "sub",
      "iat",
      "given_name",
      "family_name",
      "email_verified",
      "picture",
    ]

    email_claim_name = "aud"
    pkce_enabled     = true
  }
}

resource "cloudflare_zero_trust_access_identity_provider" "mentorship_login_staging" {
  account_id = local.cloudflare_account_id
  name       = "Staging Mentorship Login"
  type       = "oidc"

  config = {
    auth_url      = "https://staging-login.purrf.io/authorize"
    token_url     = "https://staging-login.purrf.io/oauth/token"
    certs_url     = "https://staging-login.purrf.io/.well-known/jwks.json"
    client_id     = data.terraform_remote_state.staging_env.outputs.auth0_client_id
    client_secret = data.terraform_remote_state.staging_env.outputs.auth0_client_secret

    scopes = [
      "openid",
      "email",
      "profile",
    ]

    claims = [
      "email",
      "sub",
      "iat",
      "given_name",
      "family_name",
      "email_verified",
      "picture",
    ]

    email_claim_name = "aud"
    pkce_enabled     = true
  }
}

# Lets Uptime Kuma probe prod through CF Access: a service token presented
# from the Gerrit host's IP, no user identity. Replaces the app-scoped policy
# that was hand-created in the dashboard (id 03ae6b7f…), which Terraform
# could neither reference nor preserve.
resource "cloudflare_zero_trust_access_policy" "uptime_kuma" {
  account_id = local.cloudflare_account_id
  name       = "Uptime Kuma"
  decision   = "non_identity"
  include = [{
    service_token = { token_id = "3bb268f0-15bc-4626-9d18-e34eb46ef15b" }
  }]
  require = [{
    ip = { ip = "140.83.87.89/32" }
  }]
}

resource "cloudflare_zero_trust_access_policy" "purrf_auth0_test" {
  account_id = local.cloudflare_account_id
  name       = "Test Auth0 Login Policy"
  decision   = "allow"
  include = [{
    login_method = {
      id = cloudflare_zero_trust_access_identity_provider.mentorship_login_test.id
    }
  }]
}

resource "cloudflare_zero_trust_access_policy" "purrf_auth0_staging" {
  account_id = local.cloudflare_account_id
  name       = "Staging Auth0 Login Policy"
  decision   = "allow"
  include = [{
    login_method = {
      id = cloudflare_zero_trust_access_identity_provider.mentorship_login_staging.id
    }
  }]
}

resource "cloudflare_zero_trust_access_application" "purrf_app_test" {
  account_id = local.cloudflare_account_id
  name       = "purrf_test"
  domain     = local.environments.test.origin_web
  type       = "self_hosted"
  # test-training-content.purrf.io is deliberately absent: an Access
  # application here would give course JavaScript a readable identity token.
  destinations = [
    { type = "public", uri = local.environments.test.origin_web },
    { type = "public", uri = local.environments.test.api_host },
    {
      type = "public"
      uri  = "*.purrf.pages.dev"
    },
  ]
  allowed_idps         = [cloudflare_zero_trust_access_identity_provider.mentorship_login_test.id]
  session_duration     = "24h"
  app_launcher_visible = true

  auto_redirect_to_identity = true
  cors_headers = {
    allow_all_methods = true
    allow_credentials = true
    allowed_headers   = ["content-type"]
    allowed_origins   = ["https://${local.environments.test.origin_web}", "https://*.purrf.pages.dev"]
  }
  enable_binding_cookie      = false
  http_only_cookie_attribute = false
  options_preflight_bypass   = false
  policies = [
    {
      id         = "db15487b-4f79-4f3a-a267-1a7be4fe19f8"
      precedence = 1

    },
    { # Auth0
      id         = cloudflare_zero_trust_access_policy.purrf_auth0_test.id
      precedence = 2
    },
  ]
}

resource "cloudflare_zero_trust_access_application" "purrf_app_staging" {
  account_id = local.cloudflare_account_id
  name       = "purrf_staging"
  domain     = local.environments.staging.origin_web
  type       = "self_hosted"
  # Never add a training-content host: Access cookies are host-only and
  # JS-readable, so an application here would give course JavaScript a valid
  # identity token. See cloudflare_dns_record.training_content_test.
  destinations = [
    { type = "public", uri = local.environments.staging.origin_web },
    { type = "public", uri = local.environments.staging.api_host },
    { type = "public", uri = "staging.purrf.pages.dev" },
  ]
  # Single IdP + auto-redirect: like test, CF Access skips its own login
  # chooser and sends visitors straight to the Auth0 page.
  allowed_idps         = [cloudflare_zero_trust_access_identity_provider.mentorship_login_staging.id]
  session_duration     = "24h"
  app_launcher_visible = true

  auto_redirect_to_identity = true
  cors_headers = {
    allow_all_methods = true
    allow_credentials = true
    allowed_headers   = ["content-type"]
    allowed_origins = [
      "https://${local.environments.staging.origin_web}",
      "https://staging.purrf.pages.dev",
    ]
  }
  enable_binding_cookie      = false
  http_only_cookie_attribute = false
  options_preflight_bypass   = false
  policies = [
    {
      id         = "db15487b-4f79-4f3a-a267-1a7be4fe19f8"
      precedence = 1
    },
    {
      id         = cloudflare_zero_trust_access_policy.purrf_auth0_staging.id
      precedence = 2
    },
  ]
}

# Notification push gateway. Every environment needs a full set of its own,
# because the Worker reaching one backend must not hold a credential the
# others honour.
#
# <env>-hook.purrf.io is answered entirely by a Worker. The AAAA record points
# at the reserved discard address and is proxied, so the name resolves and
# Cloudflare terminates it, but there is no origin behind it. The route that
# actually serves the hostname is declared in
# workers/pubsub-gateway/wrangler.jsonc.


resource "cloudflare_dns_record" "hook_test" {
  zone_id = local.zone_id
  name    = "test-hook"
  type    = "AAAA"
  content = "100::"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}


# The gateway Worker reaches the backend with an Access service token, which
# is the Worker's entire reason for existing: Pub/Sub cannot send one itself.
# client_id and client_secret are computed here and applied to the Worker out
# of band -- provider v5 has no Worker-secret resource, and the script is
# owned by its own deploy rather than by Terraform. See the runbook.

resource "cloudflare_zero_trust_access_service_token" "notification_gateway_test" {
  account_id = local.cloudflare_account_id
  name       = "purrf-notification-gateway-test"
  # Non-expiring. An expiry would be silent from the outside: Access starts
  # refusing the gateway, delivery reads that as a transient failure, and the
  # messages retry until they dead-letter, with nothing raised. Rotation is a
  # deliberate act instead -- see outputs.tf.
  duration = "forever"
}


# A path-scoped Access application, deliberately separate from the host-wide
# purrf application rather than another policy on it: Cloudflare matches the
# most specific application, so this one governs the delivery route alone and
# leaves the application covering the rest of the host untouched.
#
# Every backend path in the gateway Worker's route table has to be listed here.
# One that is not falls to the host-wide application, which answers the service
# token with a redirect to a login page; the Worker refuses to follow it and
# reports a 502.

resource "cloudflare_zero_trust_access_application" "notification_delivery_test" {
  account_id = local.cloudflare_account_id
  name       = "purrf-notification-delivery-test"
  type       = "self_hosted"
  destinations = [
    { type = "public", uri = "${local.environments.test.api_host}/api/notifications/deliver" },
    { type = "public", uri = "${local.environments.test.api_host}/api/mentorship/match-runs/complete" },
    { type = "public", uri = "${local.environments.test.api_host}/api/email/gmail/push" },
    { type = "public", uri = "${local.environments.test.api_host}/api/pubsub/push/google-chat" },
    { type = "public", uri = "${local.environments.test.api_host}/api/pubsub/push/microsoft-chat" },
    { type = "public", uri = "${local.environments.test.api_host}/api/pubsub/push/gerrit" },
  ]
  # A machine endpoint: nobody should find it in the App Launcher.
  app_launcher_visible = false
  session_duration     = "0s"
  policies = [
    {
      id         = cloudflare_zero_trust_access_policy.notification_delivery_test.id
      precedence = 1
    },
  ]
}


# Only the gateway Worker's service token gets through. non_identity because
# there is no human on this path -- a browser reaching it should be rejected,
# not shown a login.

resource "cloudflare_zero_trust_access_policy" "notification_delivery_test" {
  account_id = local.cloudflare_account_id
  name       = "gateway-worker-only-test"
  decision   = "non_identity"
  include = [{
    service_token = {
      token_id = cloudflare_zero_trust_access_service_token.notification_gateway_test.id
    }
  }]
}


# Apply router: public entry for candidates, answered by a Worker. Keep it out
# of every Access application -- its visitors have not signed in.

resource "cloudflare_dns_record" "apply_test" {
  zone_id = local.zone_id
  name    = "test-apply"
  type    = "AAAA"
  content = "100::"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}


resource "cloudflare_zero_trust_access_service_token" "apply_router_test" {
  account_id = local.cloudflare_account_id
  name       = "purrf-apply-router-test"
  duration   = "forever"
}


# The backend serves this path without a session; this application is what
# keeps it closed to everyone but the router.

resource "cloudflare_zero_trust_access_application" "apply_router_test" {
  account_id = local.cloudflare_account_id
  name       = "purrf-apply-router-test"
  type       = "self_hosted"
  destinations = [
    { type = "public", uri = "${local.environments.test.api_host}/api/recruiting/anonymous/jobs" },
  ]
  app_launcher_visible = false
  session_duration     = "0s"
  policies = [
    {
      id         = cloudflare_zero_trust_access_policy.apply_router_test.id
      precedence = 1
    },
  ]
}


resource "cloudflare_zero_trust_access_policy" "apply_router_test" {
  account_id = local.cloudflare_account_id
  name       = "apply-router-only-test"
  decision   = "non_identity"
  include = [{
    service_token = {
      token_id = cloudflare_zero_trust_access_service_token.apply_router_test.id
    }
  }]
}


resource "cloudflare_dns_record" "apply_prod" {
  zone_id = local.zone_id
  name    = "apply"
  type    = "AAAA"
  content = "100::"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}


resource "cloudflare_zero_trust_access_service_token" "apply_router_prod" {
  account_id = local.cloudflare_account_id
  name       = "purrf-apply-router-prod"
  duration   = "forever"
}


resource "cloudflare_zero_trust_access_application" "apply_router_prod" {
  account_id = local.cloudflare_account_id
  name       = "purrf-apply-router-prod"
  type       = "self_hosted"
  destinations = [
    { type = "public", uri = "${local.environments.prod.api_host}/api/recruiting/anonymous/jobs" },
  ]
  app_launcher_visible = false
  session_duration     = "0s"
  policies = [
    {
      id         = cloudflare_zero_trust_access_policy.apply_router_prod.id
      precedence = 1
    },
  ]
}


resource "cloudflare_zero_trust_access_policy" "apply_router_prod" {
  account_id = local.cloudflare_account_id
  name       = "apply-router-only-prod"
  decision   = "non_identity"
  include = [{
    service_token = {
      token_id = cloudflare_zero_trust_access_service_token.apply_router_prod.id
    }
  }]
}


# The staging set. Everything above about why each of these four exists holds
# here unchanged; only the environment differs.

resource "cloudflare_dns_record" "hook_staging" {
  zone_id = local.zone_id
  name    = "staging-hook"
  type    = "AAAA"
  content = "100::"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}


resource "cloudflare_zero_trust_access_service_token" "notification_gateway_staging" {
  account_id = local.cloudflare_account_id
  name       = "purrf-notification-gateway-staging"
  duration   = "forever"
}


resource "cloudflare_zero_trust_access_application" "notification_delivery_staging" {
  account_id = local.cloudflare_account_id
  name       = "purrf-notification-delivery-staging"
  type       = "self_hosted"
  destinations = [
    { type = "public", uri = "${local.environments.staging.api_host}/api/notifications/deliver" },
    { type = "public", uri = "${local.environments.staging.api_host}/api/mentorship/match-runs/complete" },
    { type = "public", uri = "${local.environments.staging.api_host}/api/email/gmail/push" },
    { type = "public", uri = "${local.environments.staging.api_host}/api/pubsub/push/google-chat" },
    { type = "public", uri = "${local.environments.staging.api_host}/api/pubsub/push/microsoft-chat" },
    { type = "public", uri = "${local.environments.staging.api_host}/api/pubsub/push/gerrit" },
  ]
  app_launcher_visible = false
  session_duration     = "0s"
  policies = [
    {
      id         = cloudflare_zero_trust_access_policy.notification_delivery_staging.id
      precedence = 1
    },
  ]
}


resource "cloudflare_zero_trust_access_policy" "notification_delivery_staging" {
  account_id = local.cloudflare_account_id
  name       = "gateway-worker-only-staging"
  decision   = "non_identity"
  include = [{
    service_token = {
      token_id = cloudflare_zero_trust_access_service_token.notification_gateway_staging.id
    }
  }]
}


# The prod set, same shape as staging. The Worker's prod route for
# hook.purrf.io is already in workers/pubsub-gateway/wrangler.jsonc.

resource "cloudflare_dns_record" "hook_prod" {
  zone_id = local.zone_id
  name    = "hook"
  type    = "AAAA"
  content = "100::"
  proxied = true
  ttl     = 1
  lifecycle {
    ignore_changes = [comment]
  }
}


resource "cloudflare_zero_trust_access_service_token" "notification_gateway_prod" {
  account_id = local.cloudflare_account_id
  name       = "purrf-notification-gateway-prod"
  duration   = "forever"
}


resource "cloudflare_zero_trust_access_application" "notification_delivery_prod" {
  account_id = local.cloudflare_account_id
  name       = "purrf-notification-delivery-prod"
  type       = "self_hosted"
  destinations = [
    { type = "public", uri = "${local.environments.prod.api_host}/api/notifications/deliver" },
    { type = "public", uri = "${local.environments.prod.api_host}/api/mentorship/match-runs/complete" },
    { type = "public", uri = "${local.environments.prod.api_host}/api/email/gmail/push" },
    { type = "public", uri = "${local.environments.prod.api_host}/api/pubsub/push/google-chat" },
    { type = "public", uri = "${local.environments.prod.api_host}/api/pubsub/push/microsoft-chat" },
    { type = "public", uri = "${local.environments.prod.api_host}/api/pubsub/push/gerrit" },
  ]
  app_launcher_visible = false
  session_duration     = "0s"
  policies = [
    {
      id         = cloudflare_zero_trust_access_policy.notification_delivery_prod.id
      precedence = 1
    },
  ]
}


resource "cloudflare_zero_trust_access_policy" "notification_delivery_prod" {
  account_id = local.cloudflare_account_id
  name       = "gateway-worker-only-prod"
  decision   = "non_identity"
  include = [{
    service_token = {
      token_id = cloudflare_zero_trust_access_service_token.notification_gateway_prod.id
    }
  }]
}
