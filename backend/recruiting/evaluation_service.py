from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.recruiting_enums import RecruitingEvent
from backend.dto.evaluation_dto import (
    EvaluationDto,
    EvaluationSubmitDto,
    MyEvaluationDto,
)
from backend.dto.user_context_dto import UserContextDto
from backend.notification_management.event_recorder import record_event
from backend.recruiting import evaluation_rubric
from backend.recruiting.candidate_names import candidate_name_of
from backend.recruiting.interview_scheduling_service import SCHEDULABLE_STAGES
from backend.recruiting.pipeline_owners import normalized_owner_ids
from backend.common.permissions import Permission


class EvaluationService:
    """Assignee-facing writes for interview evaluation scorecards.

    Authorization is row-level against application_assignment (is the
    caller the current stage's assignee), not an enum permission — mirrors
    BoardService's owner-gating philosophy but on the other side of the
    same application record.
    """

    def __init__(
        self,
        application_repository,
        application_assignment_repository,
        evaluation_repository,
        job_repository,
        users_repository,
        application_submission_repository,
        application_interview_repository,
    ):
        """
        Args:
            application_repository (ApplicationRepository): Application data access.
            application_assignment_repository (ApplicationAssignmentRepository):
                Assignment data access.
            evaluation_repository (EvaluationRepository): Scorecard data access.
            job_repository (JobRepository): Posting data access, for job titles
                in "My Interview Evaluations".
            users_repository (UsersRepository): Applicant lookups, for
                applicant names in "My Interview Evaluations".
            application_submission_repository (ApplicationSubmissionRepository):
                Submission data access, used to name an applicant whose
                account has no name.
            application_interview_repository (ApplicationInterviewRepository):
                Booked-interview data access, read before a confirm.
        """
        self.application_repository = application_repository
        self.application_assignment_repository = application_assignment_repository
        self.evaluation_repository = evaluation_repository
        self.job_repository = job_repository
        self.users_repository = users_repository
        self.application_submission_repository = application_submission_repository
        self.application_interview_repository = application_interview_repository

    async def submit(
        self,
        session: AsyncSession,
        current_user: UserContextDto,
        application_id: int,
        dto: EvaluationSubmitDto,
    ) -> EvaluationDto:
        """Save a draft, or confirm (permanently lock) an evaluation.

        Confirming also flips the application's sub_status to "evaluated"
        so the owner knows to come review it, and logs an
        "evaluation_confirmed" activity entry. Saving a draft (confirm=False)
        logs nothing -- the timeline only records the durable outcome.

        Behavioral and tech evaluate a meeting with the candidate, so
        confirming there waits for the round's booked interview to start. It
        need not have ended: the interviewer may submit during the call. A
        draft can be saved at any time.

        Args:
            session (AsyncSession): Active database async session.
            current_user (UserContextDto): The authenticated caller.
            application_id (int): The application being evaluated.
            dto (EvaluationSubmitDto): The rubric answers and confirm flag.

        Returns:
            EvaluationDto: The saved (or now-confirmed) row.

        Raises:
            ValueError: If the application is missing, the caller is not the
                current stage's assignee, the responses fail rubric
                validation (incomplete on confirm, or malformed), the row
                is already confirmed, or a behavioral/tech round is confirmed
                with no interview booked or before it starts.
        """
        application = await self.application_repository.get_by_id(
            session, application_id, for_update=True
        )
        if application is None:
            raise ValueError(f"application {application_id} not found")
        assignment = await self.application_assignment_repository.get(
            session, application_id, application.stage, application.current_round
        )
        if assignment is None or assignment.assignee_id != current_user.user_id:
            raise ValueError(
                "you are not the assignee for this application's current stage"
            )
        if dto.confirm and application.stage in SCHEDULABLE_STAGES:
            interview = await self.application_interview_repository.get(
                session, application_id, application.stage, application.current_round
            )
            if interview is None:
                raise ValueError(
                    "The interview has not been booked yet. Save a draft and "
                    "submit once the interview starts."
                )
            if interview.start_at > datetime.now(timezone.utc):
                raise ValueError(
                    "The interview has not started yet. Save a draft and submit "
                    "once the interview starts."
                )
        evaluation_rubric.validate_responses(
            application.stage, dto.responses, require_complete=dto.confirm
        )
        row = await self.evaluation_repository.upsert_draft(
            session,
            application_id,
            application.stage,
            application.current_round,
            current_user.user_id,
            dto.responses,
        )
        if dto.confirm:
            row = await self.evaluation_repository.confirm(
                session, row, datetime.now(timezone.utc)
            )
            application.sub_status = "evaluated"
            await self.application_repository.update(session, application)
            await record_event(
                session,
                subject_type="application",
                subject_id=application_id,
                actor_id=current_user.user_id,
                event_type=RecruitingEvent.EVALUATION_CONFIRMED,
                details={
                    "stage": application.stage.value,
                    "round": application.current_round,
                },
            )
        await session.commit()
        return EvaluationDto(
            id=row.evaluation_id,
            application_id=row.application_id,
            stage=row.stage,
            round=row.round,
            evaluator_id=row.evaluator_id,
            responses=row.responses,
            is_confirmed=row.is_confirmed,
            confirmed_at=row.confirmed_at,
        )

    async def _job_and_applicant_labels(
        self, session: AsyncSession, application
    ) -> tuple[str, str]:
        """Resolve an application's job title and applicant display name.

        Shared by get_mine's two passes so the fallback logic isn't
        duplicated.

        Args:
            session (AsyncSession): Active database async session.
            application (ApplicationEntity): The application to label.

        Returns:
            tuple[str, str]: (job_title, applicant_name), each "" if the
                referenced job/user row is missing.
        """
        job = await self.job_repository.get_by_job_id(session, application.job_id)
        user = await self.users_repository.get_user_by_user_id(
            session, application.user_id
        )
        job_title = job.title if job is not None else ""
        applicant_name = await candidate_name_of(
            session, self.application_submission_repository, user
        )
        return job_title, applicant_name

    async def get_mine(
        self, session: AsyncSession, current_user: UserContextDto
    ) -> list[MyEvaluationDto]:
        """List every application assigned to the caller, current or historical.

        application_assignment keeps only one live row per
        (application_id, stage, round) -- reassigning overwrites it in
        place, and advancing to a new round/stage leaves the old row
        untouched. Two passes merge two different signals to get the right
        result anyway:

        - Pass 1 walks the caller's live assignments
          (application_assignment_repository.list_by_assignee). A row
          still matching the application's current stage+round is always
          included (the normal, actionable case). A row that's fallen
          behind -- the application has since advanced past it -- is
          included only if the caller already confirmed their evaluation
          for it; otherwise it's dropped, since it was never finished and
          is no longer actionable.
        - Pass 2 walks every evaluation row the caller ever wrote
          (evaluation_repository.list_by_assignee), independent of the
          current assignment, to recover the case pass 1 can't see at all:
          the caller was reassigned away from that exact stage+round, so
          their assignment row was overwritten with the new assignee's id.
          If they'd already confirmed, that confirmed work should still
          show up read-only. Rows already surfaced by pass 1 are skipped
          here via `seen`.

        Args:
            session (AsyncSession): Active database async session.
            current_user (UserContextDto): The authenticated caller.

        Returns:
            list[MyEvaluationDto]: is_current reflects whether this row is
                still the application's live current-stage assignment for
                the caller; is_confirmed reflects whether the caller's
                evaluation for that stage+round was ever confirmed. A row
                with neither (fallen behind and never finished) is never
                included.
        """
        assignments = await self.application_assignment_repository.list_by_assignee(
            session, current_user.user_id
        )
        result = []
        seen = set()
        for assignment in assignments:
            application = await self.application_repository.get_by_id(
                session, assignment.application_id
            )
            if application is None:
                continue
            is_current = (
                assignment.stage == application.stage
                and assignment.round == application.current_round
            )
            evaluation = await self.evaluation_repository.get(
                session,
                assignment.application_id,
                assignment.stage,
                assignment.round,
                current_user.user_id,
            )
            is_confirmed = bool(evaluation is not None and evaluation.is_confirmed)
            if not is_current and not is_confirmed:
                continue
            job_title, applicant_name = await self._job_and_applicant_labels(
                session, application
            )
            result.append(
                MyEvaluationDto(
                    application_id=assignment.application_id,
                    job_title=job_title,
                    applicant_name=applicant_name,
                    stage=assignment.stage,
                    round=assignment.round,
                    is_confirmed=is_confirmed,
                    is_current=is_current,
                )
            )
            seen.add((assignment.application_id, assignment.stage, assignment.round))

        for row in await self.evaluation_repository.list_by_assignee(
            session, current_user.user_id
        ):
            if not row.is_confirmed:
                continue
            key = (row.application_id, row.stage, row.round)
            if key in seen:
                continue
            application = await self.application_repository.get_by_id(
                session, row.application_id
            )
            if application is None:
                continue
            job_title, applicant_name = await self._job_and_applicant_labels(
                session, application
            )
            result.append(
                MyEvaluationDto(
                    application_id=row.application_id,
                    job_title=job_title,
                    applicant_name=applicant_name,
                    stage=row.stage,
                    round=row.round,
                    is_confirmed=True,
                    is_current=False,
                )
            )
        return result

    async def get_for_application(
        self,
        session: AsyncSession,
        current_user: UserContextDto,
        application_id: int,
    ) -> list[EvaluationDto]:
        """Return the evaluation rows the caller may see, across all stages.

        Confirmed rows are visible to everyone allowed in. A draft is visible
        only to its own evaluator, whose rubric form prefills from it; other
        readers would otherwise mistake a half-filled scorecard for a final one.

        Authorization mirrors ``BoardService.get_application_detail``: the
        caller must be either a configured owner of the application's job
        (``pipeline_owners.normalized_owner_ids``), the assignee for the
        application's *current* stage, or hold the ``RECRUITING_APPLICATION_READ_ALL``
        permission. This is intentionally a duplicated inline check rather than
        a shared helper with ``board_service`` — the two services don't share
        enough constructor shape to make a lift clean, and it's a few lines
        (see task-18 brief / YAGNI).

        Args:
            session (AsyncSession): Active database async session.
            current_user (UserContextDto): The authenticated caller.
            application_id (int): The application whose evaluation rows to list.

        Returns:
            list[EvaluationDto]: Every confirmed row for this application,
                across every stage it has visited, plus the caller's own
                drafts. The owner's summary shows this history; a single
                stage's rubric form filters it client-side by ``stage``.

        Raises:
            ValueError: If the application is missing, or the caller is
                neither an owner of the application's job, its current-stage
                assignee, nor authorized via ``RECRUITING_APPLICATION_READ_ALL``.
                Both cases raise the same generic message so response bodies don't
                leak which application ids exist to unauthorized callers.
        """
        application = await self.application_repository.get_by_id(
            session, application_id
        )
        if application is None:
            raise ValueError(f"application {application_id} not found")
        job = await self.job_repository.get_by_job_id(session, application.job_id)
        is_owner = job is not None and current_user.user_id in normalized_owner_ids(
            job.pipeline_config
        )
        is_assignee = False
        if not is_owner:
            assignment = await self.application_assignment_repository.get(
                session, application_id, application.stage, application.current_round
            )
            is_assignee = (
                assignment is not None
                and assignment.assignee_id == current_user.user_id
            )
        is_read_all = current_user.has_permission(
            Permission.RECRUITING_APPLICATION_READ_ALL
        )
        if job is None or not (is_owner or is_assignee or is_read_all):
            raise ValueError(f"application {application_id} not found")
        rows = await self.evaluation_repository.list_by_application(
            session, application_id
        )
        return [
            EvaluationDto(
                id=row.evaluation_id,
                application_id=row.application_id,
                stage=row.stage,
                round=row.round,
                evaluator_id=row.evaluator_id,
                responses=row.responses,
                is_confirmed=row.is_confirmed,
                confirmed_at=row.confirmed_at,
            )
            for row in rows
            if row.is_confirmed or row.evaluator_id == current_user.user_id
        ]
