from backend.dto.base_dto import BaseDto


# Response DTO
class ActivitySummaryDto(BaseDto):
    ldap: str
    chat_count: int = 0
    meeting_hours: float = 0.0
    cl_merged: int = 0
    loc_merged: int = 0
    # Jira and Linear issues finished.
    task_done: int = 0
    # The first and last moment the code counts cover, ISO 8601 with offset.
    # Every summary row carries them.
    code_covered_start: str | None = None
    code_covered_end: str | None = None
    # The days those moments fall on, "YYYY-MM-DD".
    code_week_start: str | None = None
    code_week_end: str | None = None
