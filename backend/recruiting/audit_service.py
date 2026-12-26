from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from backend.dto.recruiting_audit_dto import (
    RecruitingAuditJobDto,
    RecruitingAuditOverviewDto,
    RecruitingAuditStageCountDto,
)

from backend.common.recruiting_enums import PUBLICLY_VISIBLE_JOB_STATUSES


class AuditService:
    """Cross-posting, read-only application audit data for the recruiting
    audit page — the only view in this codebase not scoped to a job's own
    owners."""

    def __init__(self, job_repository, application_repository):
        """
        Args:
            job_repository (JobRepository): Posting data access.
            application_repository (ApplicationRepository): Container data
                access, including the aggregate count queries this service
                uses.
        """
        self.job_repository = job_repository
        self.application_repository = application_repository

    async def get_overview(
        self,
        session: AsyncSession,
        start_date: date | None,
        end_date: date | None,
        job_ids: list[int] | None,
        time_zone: str | None = None,
    ) -> RecruitingAuditOverviewDto:
        """Cross-posting application audit data for the given filters.

        Args:
            session (AsyncSession): Active database async session.
            start_date (date | None): Inclusive lower bound on submission
                date for ``stage_breakdown``; None for no lower bound.
            end_date (date | None): Inclusive upper bound on submission date
                for ``stage_breakdown``; None for no upper bound.
            job_ids (list[int] | None): Restrict ``stage_breakdown`` to
                these jobs; None or an empty list means
                every job. Does not affect ``jobs``,
                ``open_positions_count`` or ``earliest_application_date``,
                which are always computed over every job.
            time_zone (str | None): IANA zone the submission dates are taken
                in; UTC when None.

        Returns:
            RecruitingAuditOverviewDto: The full audit page payload.

        Raises:
            ValueError: ``time_zone`` is not a known IANA zone.
        """
        zone = time_zone or "UTC"
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Unknown time zone: {zone}.")

        jobs = await self.job_repository.list_all(session)
        job_titles = {job.job_id: job.title for job in jobs}
        open_positions_count = sum(
            1 for job in jobs if job.status in PUBLICLY_VISIBLE_JOB_STATUSES
        )

        filter_ids = job_ids or None
        stage_rows = await self.application_repository.count_by_job_and_stage(
            session, start_date, end_date, filter_ids, zone
        )
        earliest_application_date = (
            await self.application_repository.get_earliest_application_date(
                session, zone
            )
        )

        return RecruitingAuditOverviewDto(
            open_positions_count=open_positions_count,
            publicly_visible_job_statuses=sorted(
                s.value for s in PUBLICLY_VISIBLE_JOB_STATUSES
            ),
            earliest_application_date=earliest_application_date,
            jobs=[
                RecruitingAuditJobDto(
                    id=job.job_id, title=job.title, status=job.status, kind=job.kind
                )
                for job in jobs
            ],
            stage_breakdown=[
                RecruitingAuditStageCountDto(
                    job_id=job_id,
                    job_title=job_titles.get(job_id, ""),
                    stage=stage,
                    count=count,
                )
                for job_id, stage, count in stage_rows
            ],
        )
