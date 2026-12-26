from datetime import date

from backend.common.recruiting_enums import ApplicationStage, JobKind, JobStatus
from backend.dto.base_dto import BaseDto


class RecruitingAuditJobDto(BaseDto):
    """One posting, for the audit page's job multi-selector. ``kind`` lets
    the page split the stage breakdown into employment/activity sections
    (activity postings have no offer step and label HIRED as Admitted)."""

    id: int
    title: str
    status: JobStatus
    kind: JobKind


class RecruitingAuditStageCountDto(BaseDto):
    """Application count for one (job, stage) pair, for the stage-breakdown
    chart and table."""

    job_id: int
    job_title: str
    stage: ApplicationStage
    count: int


class RecruitingAuditOverviewDto(BaseDto):
    """Full payload for the recruiting audit page.

    ``jobs``, ``open_positions_count`` and ``earliest_application_date``
    are always computed over every job regardless of the caller's
    date-range/job-id filters; only ``stage_breakdown`` is filtered.
    ``earliest_application_date`` is None when there are no applications.
    ``publicly_visible_job_statuses`` tells the UI which statuses count as
    open/public so its defaults stay aligned with the backend.
    """

    open_positions_count: int
    publicly_visible_job_statuses: list[str]
    earliest_application_date: date | None
    jobs: list[RecruitingAuditJobDto]
    stage_breakdown: list[RecruitingAuditStageCountDto]
