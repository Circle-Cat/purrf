import unittest
from datetime import date
from unittest.mock import AsyncMock, MagicMock

from backend.common.recruiting_enums import (
    ApplicationStage,
    JobKind,
    JobStatus,
    PUBLICLY_VISIBLE_JOB_STATUSES,
)
from backend.entity.job_entity import JobEntity
from backend.recruiting.audit_service import AuditService


class TestAuditService(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.job_repo = MagicMock()
        self.app_repo = MagicMock()
        self.app_repo.get_earliest_application_date = AsyncMock(return_value=None)
        self.session = AsyncMock()
        self.service = AuditService(self.job_repo, self.app_repo)

    def _job(self, job_id, title, status, kind=JobKind.ACTIVITY):
        job = JobEntity(kind=kind, title=title, status=status)
        job.job_id = job_id
        return job

    async def test_jobs_list_carries_each_posting_kind(self):
        """The page splits its stage breakdown into employment/activity
        sections, keyed off each job's kind."""
        self.job_repo.list_all = AsyncMock(
            return_value=[
                self._job(1, "Job A", JobStatus.PUBLISHED, kind=JobKind.EMPLOYMENT),
                self._job(2, "Job B", JobStatus.PUBLISHED, kind=JobKind.ACTIVITY),
            ]
        )
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        result = await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), None
        )

        self.assertEqual(
            {(j.id, j.kind) for j in result.jobs},
            {(1, JobKind.EMPLOYMENT), (2, JobKind.ACTIVITY)},
        )

    async def test_open_positions_count_is_unfiltered_and_live_only(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[
                self._job(1, "Job A", JobStatus.PUBLISHED),
                self._job(2, "Job B", JobStatus.DRAFT),
                self._job(3, "Job C", JobStatus.PUBLISHED),
            ]
        )
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        result = await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), None
        )

        self.assertEqual(result.open_positions_count, 2)

    async def test_jobs_list_includes_every_status_unfiltered(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[
                self._job(1, "Job A", JobStatus.PUBLISHED),
                self._job(2, "Job B", JobStatus.CLOSED),
            ]
        )
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        result = await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), [1]
        )

        self.assertEqual(
            {(j.id, j.title, j.status) for j in result.jobs},
            {(1, "Job A", JobStatus.PUBLISHED), (2, "Job B", JobStatus.CLOSED)},
        )

    async def test_stage_breakdown_resolves_job_titles_and_passes_filters(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(1, "Job A", JobStatus.PUBLISHED)]
        )
        self.app_repo.count_by_job_and_stage = AsyncMock(
            return_value=[(1, ApplicationStage.RECRUITER_SCREENING, 3)]
        )

        result = await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), [1]
        )

        self.app_repo.count_by_job_and_stage.assert_awaited_once_with(
            self.session, date(2026, 6, 1), date(2026, 6, 30), [1], "UTC"
        )
        self.assertEqual(len(result.stage_breakdown), 1)
        row = result.stage_breakdown[0]
        self.assertEqual(row.job_id, 1)
        self.assertEqual(row.job_title, "Job A")
        self.assertEqual(row.stage, ApplicationStage.RECRUITER_SCREENING)
        self.assertEqual(row.count, 3)

    async def test_empty_job_ids_list_means_all_jobs(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(1, "Job A", JobStatus.PUBLISHED)]
        )
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), []
        )

        self.app_repo.count_by_job_and_stage.assert_awaited_once_with(
            self.session, date(2026, 6, 1), date(2026, 6, 30), None, "UTC"
        )

    async def test_passes_the_time_zone_and_open_dates_through(self):
        self.job_repo.list_all = AsyncMock(return_value=[])
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        await self.service.get_overview(self.session, None, None, [3], "Asia/Shanghai")

        self.app_repo.count_by_job_and_stage.assert_awaited_once_with(
            self.session, None, None, [3], "Asia/Shanghai"
        )

    async def test_unknown_time_zone_is_refused(self):
        self.job_repo.list_all = AsyncMock(return_value=[])
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        with self.assertRaises(ValueError):
            await self.service.get_overview(
                self.session, None, None, None, "Mars/Olympus"
            )
        self.app_repo.count_by_job_and_stage.assert_not_awaited()

    async def test_reports_the_earliest_application_date_whatever_the_filters(self):
        self.job_repo.list_all = AsyncMock(return_value=[])
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])
        self.app_repo.get_earliest_application_date = AsyncMock(
            return_value=date(2025, 11, 3)
        )

        result = await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), [3], "Asia/Shanghai"
        )

        self.assertEqual(result.earliest_application_date, date(2025, 11, 3))
        self.app_repo.get_earliest_application_date.assert_awaited_once_with(
            self.session, "Asia/Shanghai"
        )

    async def test_open_positions_count_counts_only_publicly_visible_statuses(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[
                self._job(1, "Published", JobStatus.PUBLISHED),
                self._job(2, "Draft", JobStatus.DRAFT),
                self._job(3, "Pending review", JobStatus.PENDING_REVIEW),
                self._job(4, "Closed", JobStatus.CLOSED),
                self._job(5, "Revision pending", JobStatus.PUBLISHED_PENDING_REVISION),
                self._job(6, "Pending close", JobStatus.PENDING_CLOSE),
                self._job(7, "Pending reopen", JobStatus.PENDING_REOPEN),
            ]
        )
        self.app_repo.count_by_job_and_stage = AsyncMock(return_value=[])

        result = await self.service.get_overview(
            self.session, date(2026, 6, 1), date(2026, 6, 30), None
        )

        self.assertEqual(result.open_positions_count, 3)
        self.assertEqual(
            set(result.publicly_visible_job_statuses),
            {s.value for s in PUBLICLY_VISIBLE_JOB_STATUSES},
        )


if __name__ == "__main__":
    unittest.main()
