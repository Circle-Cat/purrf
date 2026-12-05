"""The single switch for whether Gerrit data is collected at all.

Gerrit pushes have stopped and the historical data now lives in
``code_weekly_stats``; the collection code is kept so the switch can be turned
back on. Every Gerrit entry point checks this module, so re-enabling is one
environment change rather than a code change.

Why an environment variable and not a LaunchDarkly flag:
* It gates a Pub/Sub push handler and a standalone webhook-registration script.
  Neither has a user context, which is what the LaunchDarkly wrapper evaluates
  a flag against.
* It is a deployment-wide operational decision, not a per-user feature.
* It must fail closed even when LaunchDarkly is unreachable or its SDK key is
  unset.

The value is read on every check, so tests can toggle it per case. In a
running process it is whatever the process started with: changing it in a
deployment requires a restart/redeploy to take effect.
"""

import os
from backend.common.environment_constants import GERRIT_COLLECTION_ENABLED


def is_gerrit_collection_enabled() -> bool:
    """Return whether Gerrit collection is switched on.

    Only the literal value ``true`` (ignoring surrounding whitespace and case)
    enables collection. An unset variable, an empty value, and values such as
    ``1`` or ``yes`` all mean off, so a typo cannot silently resume collection.

    Returns:
        bool: True only when ``GERRIT_COLLECTION_ENABLED`` is explicitly true.
    """
    return (os.getenv(GERRIT_COLLECTION_ENABLED) or "").strip().lower() == "true"
