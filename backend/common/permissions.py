from enum import StrEnum


class Permission(StrEnum):
    """
    Endpoint authorization unit (permission system).

    Permissions are a code enum, not a DB table: they are a code-to-endpoint
    contract, so a typo fails at startup rather than at runtime. Per-user grants
    live in the user_permissions table (one row per granted permission);
    super_admin and service accounts resolve to the code-constant bundles below
    instead of carrying rows.
    """

    SYSTEM_BACKFILL = "system.backfill"
    SYSTEM_BACKFILL_SCHEDULED = "system.backfill.scheduled"
    SYSTEM_SYNC = "system.sync"
    SYSTEM_SUBSCRIBE = "system.subscribe"
    INTERNAL_ACTIVITY_READ = "internal_activity.read"
    DASHBOARD_ACTIVITY_SUMMARY_READ = "dashboard.activity_summary.read"
    MENTORSHIP_ADMIN_READ = "mentorship.admin.read"
    MENTORSHIP_ADMIN_WRITE = "mentorship.admin.write"
    # Deciding a mentorship approval request someone named you on. Held by
    # different people from MENTORSHIP_ADMIN_WRITE, or the two-person check
    # only ever stops someone approving their own request.
    MENTORSHIP_APPROVE = "mentorship.approve"
    RECRUITING_JOB_READ = "recruiting.job.read"
    RECRUITING_JOB_WRITE = "recruiting.job.write"
    RECRUITING_JOB_APPROVE = "recruiting.job.approve"
    RECRUITING_INTERVIEW_EVALUATE = "recruiting.interview.evaluate"
    RECRUITING_APPLICATION_ADVANCE = "recruiting.application.advance"
    RECRUITING_APPLICATION_READ_ALL = "recruiting.application.read.all"
    RECRUITING_AUDIT_READ = "recruiting.audit.read"
    # Entering the company holiday calendar and adjusting balances by hand.
    # Reading the calendar needs no permission -- it is reference information
    # the whole company works from.
    LEAVE_ADMIN = "leave.admin"
    # Deciding the leave requests filed against you. Who approves whom still
    # comes from Azure; the nightly employment sync grants this to every
    # Azure manager of somebody in the leave population and takes it back
    # once they no longer are. Filing a request also grants it to its
    # approver if they lack it.
    LEAVE_APPROVE = "leave.approve"
    # Learning a course you were assigned needs no permission; the assignment
    # is the grant.
    TRAINING_ADMIN_READ = "training.admin.read"
    TRAINING_ADMIN_WRITE = "training.admin.write"
    # The account console: who someone is, what state their account is in,
    # how they sign in, plus deactivate / reactivate / unblock / block and
    # deciding block requests. Deliberately separate from PERMISSION_MANAGE,
    # which is effectively root: every action behind USER_ADMIN is reversible
    # and its holder count grows with the user base, while PERMISSION_MANAGE
    # must stay at one or two people forever.
    USER_ADMIN = "user.admin"
    PERMISSION_MANAGE = "permission.manage"
    SUPER_ADMIN_REVOKE = "super_admin.revoke"
    OPS_MAINTAIN = "ops.maintain"
    INQUIRIES_MANAGE = "inquiries.manage"


# Every permission that lets someone into some part of recruiting. Holding any
# of them is what makes a person choosable as a posting's onboarding contact.
RECRUITING_PERMISSIONS = frozenset(
    p for p in Permission if p.value.startswith("recruiting.")
)

# Auto-injected for internal employees by the lifecycle hook on first internal
# login (granted_source='system_internal') and revoked when the internal
# identity is removed. This constant is the source of truth; changing it needs a
# migration to sync existing system_internal rows.
INTERNAL_EMPLOYEE_PERMISSIONS = frozenset({
    Permission.DASHBOARD_ACTIVITY_SUMMARY_READ,
})

# granted_source of the LEAVE_APPROVE rows the employment sync maintains. The
# sync only ever touches rows carrying it, so a grant an admin made by hand
# survives somebody stopping being a manager.
AZURE_MANAGER_GRANT_SOURCE = "azure_manager"

# Service accounts have no users row to anchor a lifecycle hook, so
# resolve_permissions returns this code constant directly — the one runtime
# injection path retained.
SERVICE_ACCOUNT_PERMISSIONS = frozenset({
    Permission.SYSTEM_BACKFILL_SCHEDULED,
    Permission.SYSTEM_SYNC,
})

# users.is_super_admin = true resolves to the full enum without expanding rows
# in user_permissions, so a super_admin can never be left half-revoked.
SUPER_ADMIN_PERMISSIONS = frozenset(Permission)
