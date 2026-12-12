"""
This script is designed to register or update a Webhook subscription on a Gerrit server.
It interacts with the Gerrit Webhooks plugin via the Gerrit REST API to send
specified Gerrit events to a configured target URL.

When Gerrit collection is disabled, skips registration without requiring
Gerrit environment variables or creating a Gerrit client. To run it anyway, set
`GERRIT_COLLECTION_ENABLED=true`.

If the Webhook already exists, the script will retrieve and return its existing configuration.

Example usage:
    bazel run //backend/notification_management:register_gerrit_webhook
"""

from backend.notification_management.gerrit_webhook_lib import (
    run_gerrit_webhook_registration,
)

if __name__ == "__main__":
    run_gerrit_webhook_registration()
