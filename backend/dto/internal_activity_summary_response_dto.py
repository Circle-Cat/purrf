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
    # task_done under its old name, until the frontend reads task_done.
    jira_issue_done: int = 0
    # The Monday and Sunday of the whole weeks the code counts cover,
    # "YYYY-MM-DD". Every summary row carries them.
    code_week_start: str | None = None
    code_week_end: str | None = None
