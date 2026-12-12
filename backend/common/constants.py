from enum import Enum

GOOGLE_USER_SCOPES_LIST = [
    "https://www.googleapis.com/auth/directory.readonly",
    "https://www.googleapis.com/auth/chat.spaces.readonly",
    "https://www.googleapis.com/auth/chat.memberships.readonly",
    "https://www.googleapis.com/auth/chat.messages.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events.owned",
    "https://www.googleapis.com/auth/meetings.space.settings",
    "https://www.googleapis.com/auth/meetings.space.readonly",
]

GOOGLE_ADMIN_SCOPES_LIST = [
    "https://www.googleapis.com/auth/admin.reports.audit.readonly",
]

MICROSOFT_SCOPES_LIST = ["https://graph.microsoft.com/.default"]


class GoogleChatEventType(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    DELETED = "deleted"
    BATCH_CREATED = "batchCreated"
    BATCH_UPDATED = "batchUpdated"
    BATCH_DELETED = "batchDeleted"


BASE_EVENT_TYPE = "google.workspace.chat.message.v1"

SINGLE_GOOGLE_CHAT_EVENT_TYPES = [
    f"{BASE_EVENT_TYPE}.{GoogleChatEventType.CREATED.value}",
    f"{BASE_EVENT_TYPE}.{GoogleChatEventType.UPDATED.value}",
    f"{BASE_EVENT_TYPE}.{GoogleChatEventType.DELETED.value}",
]

ALL_GOOGLE_CHAT_EVENT_TYPES = [
    f"{BASE_EVENT_TYPE}.{event_type.value}" for event_type in GoogleChatEventType
]

EXPIRATION_REMINDER_EVENT = "google.workspace.events.subscription.v1.expirationReminder"

# Constants for Redis keys
CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY = "google:chat:created:{sender_ldap}:{space_id}"
DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY = "google:chat:deleted:{sender_ldap}:{space_id}"
# Marks a Google Chat message whose deletion arrived before it was stored.
GOOGLE_CHAT_DELETED_EARLY_KEY = "google:chat:deleted_early:{name}"
# The oldest window week the last chat weekly recount of a source wrote, as
# YYYY-MM-DD.
CHAT_WEEKLY_LAST_COUNTED_WEEK_KEY = "chat:weekly:{source}:last_counted_week"

GOOGLE_CALENDAR_LIST_INDEX_KEY = "calendarlist"
GOOGLE_CALENDAR_EVENT_DETAIL_KEY = "event:{event_id}"
GOOGLE_EVENT_ATTENDANCE_KEY = "event:{event_id}:user:{ldap}:attendance"
GOOGLE_CALENDAR_USER_EVENTS_KEY = "calendar:{calendar_id}:user:{ldap}:events"
# The last day the daily calendar pull has pulled, as YYYY-MM-DD.
GOOGLE_CALENDAR_LAST_PULLED_DAY_KEY = "google:calendar:sync:last_pulled_day"

MICROSOFT_SUBSCRIPTION_CLIENT_STATE_SECRET_KEY = (
    "microsoft:client_state:{subscription_id}"
)
LDAP_KEY_TEMPLATE = "ldap:{account_status}:{group}"
# Hash of every Microsoft member's ldap to their AAD object id, rewritten whole
# by the daily member sync.
MICROSOFT_AAD_ID_BY_LDAP_KEY = "microsoft:aad_id_by_ldap"
MICROSOFT_CHAT_MESSAGES_INDEX_KEY = "microsoft:chat:{message_status}:{sender_ldap}"
MICROSOFT_CHAT_MESSAGES_DETAILS_KEY = "microsoft:messages:{message_id}"
MICROSOFT_CHAT_TOPICS = "microsoft:chat:topics"

INTERNAL_MICROSOFT_ACCOUNT_DOMAIN = "@u.circlecat.org"
INTERNAL_GOOGLE_ACCOUNT_DOMAIN = "@circlecat.org"


def is_company_email(email: str) -> bool:
    """
    Whether the address belongs to a CircleCat company account.

    Covers both internal domains: '@circlecat.org' (Google Workspace) and
    '@u.circlecat.org' (Microsoft). Used to classify an identity as INTERNAL
    rather than the default EXTERNAL.
    """
    return email.endswith(INTERNAL_MICROSOFT_ACCOUNT_DOMAIN) or email.endswith(
        INTERNAL_GOOGLE_ACCOUNT_DOMAIN
    )


def ldap_from_addresses(
    addresses, primary: str | None = None, directory_ldaps: set[str] | None = None
) -> str | None:
    """The ldap an account's addresses carry, or None if they carry none.

    The activity data and the directory know people by ldap, and the company
    address is the whole of the join to an account, so the ldap is read off it
    rather than stored a second time.

    A company address is not always an ldap: a standalone Workspace account
    such as admin@ has no Azure user behind it, and can end up on the same
    account as the person's own address. So when the caller has the Azure
    directory, only the addresses Azure knows are candidates. Among the
    candidates the primary wins, then the alphabetically first, so the answer
    does not move around between requests. Without the directory, or when it
    knows none of the addresses -- someone who joined since the last sync --
    every company address is a candidate.

    Args:
        addresses: Email addresses, in any order. The caller decides which
            count, e.g. only confirmed ones.
        primary: The account's primary address, if the caller knows it.
        directory_ldaps: Every ldap in the Azure directory copy, lowercased,
            or None when it could not be read.

    Returns:
        The local part of the chosen company address, or None.
    """
    candidates = {a for a in addresses if a.endswith(INTERNAL_GOOGLE_ACCOUNT_DOMAIN)}
    if primary and primary.endswith(INTERNAL_GOOGLE_ACCOUNT_DOMAIN):
        candidates.add(primary)
    if directory_ldaps:
        known = {a for a in candidates if a.split("@")[0].lower() in directory_ldaps}
        if known:
            candidates = known
    if not candidates:
        return None
    chosen = primary if primary in candidates else min(candidates)
    return chosen.split("@")[0]


def ldap_from_email_rows(rows, directory_ldaps: set[str] | None = None) -> str | None:
    """The ldap an account's confirmed addresses carry. See
    :func:`ldap_from_addresses`.

    Unconfirmed addresses do not count: anyone can add one they do not own,
    and read as theirs they would act as that employee.

    Args:
        rows: The account's user_emails rows.
        directory_ldaps: As for :func:`ldap_from_addresses`.

    Returns:
        The ldap, or None without a confirmed company address.
    """
    confirmed = [row for row in rows if row.otp_confirmed]
    primary = next((row.email for row in confirmed if row.is_primary), None)
    return ldap_from_addresses(
        (row.email for row in confirmed),
        primary=primary,
        directory_ldaps=directory_ldaps,
    )


class MicrosoftAccountStatus(str, Enum):
    ACTIVE = "active"
    TERMINATED = "terminated"
    ALL = "all"

    @classmethod
    def validate_status(cls, status: str) -> "MicrosoftAccountStatus":
        """Validate the input status to check if it is valid, and return the corresponding enum value."""
        try:
            return cls(status.lower())
        except ValueError:
            valid_statuses = [e.value for e in cls]
            raise ValueError(
                f"Invalid status. Valid values are: {', '.join(valid_statuses)}"
            )


MICROSOFT_USER_INFO_FILTER = "endswith(mail,'circlecat.org')"
MICROSOFT_USER_INFO_SELECT_FIELDS = [
    "displayName",
    "mail",
    "accountEnabled",
    "id",
    "jobTitle",
    "officeLocation",
    "employeeType",
    "employeeHireDate",
    "employeeLeaveDateTime",
]

MICROSOFT_USER_INFO_EXPAND = ["manager($levels=1;$select=id,mail)"]
MICROSOFT_CONSISTENCY_HEADER = "ConsistencyLevel"
MICROSOFT_CONSISTENCY_VALUE = "eventual"
MICROSOFT_TEAMS_MESSAGES_SORTER = ["createdDateTime desc"]
MICROSOFT_TEAMS_MESSAGES_MAX_RESULT = 50

MICROSOFT_TEAMS_CHAT_SUBSCRIPTION_CLIENT_STATE_BYTE_LENGTH = 32
MICROSOFT_TEAMS_CHAT_SUBSCRIPTION_MAX_LIFETIME = 4320
MICROSOFT_TEAMS_CHAT_MESSAGES_SUBSCRIPTION_RESOURCE = "/chats/{chat_id}/messages"


class MicrosoftChatMessagesChangeType(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    DELETED = "deleted"

    @classmethod
    def is_supported(cls, value: str) -> bool:
        return value in cls._value2member_map_


class MicrosoftChatMessageAttachmentType(str, Enum):
    REFERENCE_LINK = "reference"
    MESSAGE_REFERENCE = "messageReference"


class MicrosoftChatMessageType(str, Enum):
    Message = ("message",)
    ChatEvent = ("chatEvent",)
    Typing = ("typing",)
    UnknownFutureValue = ("unknownFutureValue",)
    SystemEventMessage = ("systemEventMessage",)


class MicrosoftChatType(str, Enum):
    OneOnOne = ("oneOnOne",)
    Group = ("group",)
    Meeting = ("meeting",)
    UnknownFutureValue = ("unknownFutureValue",)


class MicrosoftGroups(str, Enum):
    INTERNS = "interns"
    EMPLOYEES = "employees"
    VOLUNTEERS = "volunteers"


GERRIT_PERSUBMIT_BOT = "CatBot"


# Constants for Gerrit
class GerritChangeStatus(str, Enum):
    NEW = "new"
    MERGED = "merged"
    ABANDONED = "abandoned"


ALL_GERRIT_STATUSES: list[str] = [status.value for status in GerritChangeStatus]

GERRIT_UNDER_REVIEW = "under_review"

GERRIT_UNDER_REVIEW_STATUSES = {
    GerritChangeStatus.NEW,
}
GERRIT_UNDER_REVIEW_STATUS_VALUES = {s.value for s in GERRIT_UNDER_REVIEW_STATUSES}

GERRIT_STATUS_TO_FIELD_TEMPLATE = "cl_{status}"
GERRIT_CL_MERGED_FIELD = "cl_merged"
GERRIT_CL_ABANDONED_FIELD = "cl_abandoned"
GERRIT_CL_UNDER_REVIEW_FIELD = "cl_under_review"
GERRIT_CL_REVIEWED_FIELD = "cl_reviewed"
GERRIT_LOC_MERGED_FIELD = "loc_merged"
GERRIT_DATE_BUCKET_TEMPLATE = "{start}_{end}"

GERRIT_STATUS_TO_FIELD = {
    GerritChangeStatus.MERGED: GERRIT_CL_MERGED_FIELD,
    GerritChangeStatus.ABANDONED: GERRIT_CL_ABANDONED_FIELD,
    GerritChangeStatus.NEW: GERRIT_CL_UNDER_REVIEW_FIELD,
}

GERRIT_STAT_FIELDS = list(GERRIT_STATUS_TO_FIELD.values()) + [
    GERRIT_LOC_MERGED_FIELD,
    GERRIT_CL_REVIEWED_FIELD,
]

# Gerrit Redis key templates
GERRIT_STATS_ALL_TIME_KEY = "gerrit:stats:{ldap}"
GERRIT_STATS_BUCKET_KEY = "gerrit:stats:{ldap}:{bucket}"
GERRIT_STATS_PROJECT_BUCKET_KEY = "gerrit:stats:{ldap}:{project}:{bucket}"
GERRIT_CHANGE_STATUS_KEY = "gerrit:change_status"
GERRIT_UNDER_REVIEWED_CL_INDEX_KEY = "gerrit:cl:under_reviewed"
GERRIT_DEDUPE_REVIEWED_KEY = "gerrit:dedupe:reviewed:{change_number}"
GERRIT_DEDUPE_MERGED_KEY = "gerrit:dedupe:merged:{change_number}"
GERRIT_PROJECTS_KEY = "gerrit:projects"
GERRIT_UNMERGED_CL_KEY_BY_PROJECT = "gerrit:cl:{ldap}:{project}:{cl_status}"
GERRIT_UNMERGED_CL_KEY_GLOBAL = "gerrit:cl:{ldap}:{cl_status}"


# Statuses of Jira and Linear issues alike.
class TaskStatus(str, Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


# Jira status ID mapping to task statuses
JIRA_STATUS_ID_MAP: dict[str, str] = {
    "4": TaskStatus.TODO,
    "10000": TaskStatus.TODO,
    "10301": TaskStatus.TODO,
    "10302": TaskStatus.TODO,
    "3": TaskStatus.IN_PROGRESS,
    "10303": TaskStatus.IN_PROGRESS,
    "10304": TaskStatus.IN_PROGRESS,
    "10305": TaskStatus.IN_PROGRESS,
    "10307": TaskStatus.IN_PROGRESS,
    "10309": TaskStatus.IN_PROGRESS,
    "10500": TaskStatus.IN_PROGRESS,
    "5": TaskStatus.IN_PROGRESS,
    "10200": TaskStatus.IN_PROGRESS,
    "6": TaskStatus.DONE,
    "10001": TaskStatus.DONE,
    "10201": TaskStatus.DONE,
    "10306": TaskStatus.DONE,
}

ALL_TASK_STATUSES: list[str] = [status.value for status in TaskStatus]

# Excluded status ID (obsolete)
JIRA_EXCLUDED_STATUS_ID = "10100"

# Jira Redis key templates
JIRA_ISSUE_DETAILS_KEY = "jira:issue:{issue_id}"
JIRA_LDAP_PROJECT_STATUS_INDEX_KEY = (
    "jira:ldap:{ldap}:project:{project_id}:status:{status}"
)
# When the last scheduled incremental update began, ISO 8601 UTC.
JIRA_LAST_UPDATE_KEY = "jira:sync:last_update"

# Where people open a Jira issue. The backend reaches Jira at JIRA_SERVER, a
# tailnet address browsers cannot use.
JIRA_BROWSE_URL = "https://jira.circlecat.org/browse/{issue_key}"

# Jira API configuration
JIRA_MAX_RESULTS_DEFAULT = 1000
JIRA_STORY_POINT_FIELD = "customfield_10106"
JIRA_ISSUE_REQUIRED_FIELDS = [
    "summary",
    "project",
    "status",
    "resolutiondate",
    "updated",
    "created",
    "assignee",
    JIRA_STORY_POINT_FIELD,
]


# Jira Redis key templates
JIRA_PROJECTS_KEY = "jira:project"

DATE_FORMAT_YMD = "%Y-%m-%d"
DATE_FORMAT_YMD_NOSEP = "%Y%m%d"
DATETIME_ISO8601_FORMAT = "%Y-%m-%dT%H:%M:%S.%f%z"
DATETIME_FORMAT_YMD_HMS = "%Y-%m-%d %H:%M:%S"
THREE_MONTHS_IN_SECONDS = 60 * 60 * 24 * 90

DATETIME_UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class ProfileField(Enum):
    TRAINING = "training"
    WORK_HISTORY = "workHistory"
    EDUCATION = "education"
    IS_INTERN = "isIntern"
