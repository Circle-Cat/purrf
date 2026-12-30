"""Recruiting interview-meeting scheduling (thin domain controller).

Owns the recruiting rules — who may book, which stages can be booked, which
assignment row the meeting belongs to, what the application's sub_status
becomes — and delegates every Google call to the shared
``MeetingSchedulingService``.
"""

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.exceptions import MeetingGoneError
from backend.common.name_utils import display_name_or_id
from backend.common.wall_clock import wall_clock_to_utc
from backend.common.recruiting_enums import ApplicationStage, RecruitingEvent
from backend.communication.email_templates import INTERVIEW_MEET_TROUBLE_NOTE
from backend.dto.interview_dto import InterviewDto, InterviewScheduleRequestDto
from backend.dto.user_context_dto import UserContextDto
from backend.notification_management.event_recorder import record_event

# Only these two stages meet the candidate; recruiter screening and board
# review evaluate on materials alone (their assignees are still evaluators —
# they just never book a meeting).
SCHEDULABLE_STAGES = (ApplicationStage.BEHAVIORAL, ApplicationStage.TECH)

_STAGE_TITLES = {
    ApplicationStage.BEHAVIORAL: "Behavioral",
    ApplicationStage.TECH: "Technical",
}

# The meeting title's second segment. Fixed, not the job title: attendees
# already know which posting they applied to, and the recruiter's inbox
# fills with lookalike titles otherwise; "Ana/Circle Cat, Behavioral" is
# unambiguous at a glance across every posting.
_COMPANY_NAME = "Circle Cat"

_MEETING_GONE_MESSAGE = (
    "This meeting no longer exists on the calendar. Choose a start time in "
    "the future to create it again."
)

_PAST_START_MESSAGE = "Choose a start time in the future."


def _meeting_title(candidate_first_name: str, stage: ApplicationStage) -> str:
    """The Calendar event summary attendees see, e.g. "Ana/Circle Cat, Behavioral".

    No round suffix — the round is visible on the board/detail page, and a
    later round reuses the exact same title so the calendar entry reads the
    same regardless of which attempt this is.
    """
    return f"{candidate_first_name}/{_COMPANY_NAME}, {_STAGE_TITLES[stage]}"


def _staff_name(user) -> str | None:
    """The interviewer/scheduler name, or None when the row is gone.

    They are colleagues, so the preferred name wins, and a colleague with no
    name reads ``User <id>``. The candidate is named separately by
    ``_meeting_title``, which keeps their legal first name.
    """
    if user is None:
        return None
    return display_name_or_id(user)


class InterviewSchedulingService:
    """Book/reschedule/cancel a recruiting interview's Calendar meeting.

    Every mutation is owner-gated the same way ``BoardService``'s other
    mutation paths are, via the shared ``ApplicationAccess`` collaborator —
    not by importing ``BoardService`` — so job ownership and the
    interview-evaluator check stay in exactly one place.
    """

    def __init__(
        self,
        logger,
        application_access,
        application_repository,
        application_assignment_repository,
        application_interview_repository,
        users_repository,
        user_emails_repository,
        meeting_scheduling_service,
        recruiting_mapper,
        interview_calendar_id,
        evaluation_repository,
    ):
        """
        Args:
            logger (Logger): Shared app logger.
            application_access (ApplicationAccess): Shared owner/assignee
                gating and interview-evaluator validation, also injected
                into ``BoardService``.
            application_repository (ApplicationRepository): Application data
                access, for the sub_status write on schedule/cancel.
            application_assignment_repository (ApplicationAssignmentRepository):
                Per-(application, stage, round) interviewer assignment data
                access; the meeting's assignee IS the round's assignment.
            application_interview_repository (ApplicationInterviewRepository):
                Scheduled-meeting row data access.
            users_repository (UsersRepository): Candidate/interviewer/
                recruiter name resolution for the meeting title and the
                response DTO.
            user_emails_repository (UserEmailsRepository): Candidate
                contact-email presence check (a hard reject when missing).
            meeting_scheduling_service (MeetingSchedulingService): The
                domain-agnostic Google Calendar/Meet transport.
            recruiting_mapper (RecruitingMapper): Entity->DTO conversion.
            interview_calendar_id (str): The Google Calendar interview meetings
                are created on, patched on and deleted from. Per-environment:
                cancellation here is automation-driven (advance / reject /
                blacklist, and the blacklist sweep covers every application),
                so a shared calendar would let one environment delete another
                environment's real interviews in bulk.
            evaluation_repository (EvaluationRepository): Scorecard data
                access, read before cancelling a meeting that has started.
        """
        self.logger = logger
        self.application_access = application_access
        self.application_repository = application_repository
        self.application_assignment_repository = application_assignment_repository
        self.application_interview_repository = application_interview_repository
        self.users_repository = users_repository
        self.user_emails_repository = user_emails_repository
        self.meeting_scheduling_service = meeting_scheduling_service
        self.recruiting_mapper = recruiting_mapper
        self.interview_calendar_id = interview_calendar_id
        self.evaluation_repository = evaluation_repository

    async def schedule(
        self,
        session: AsyncSession,
        current_user: UserContextDto,
        application_id: int,
        dto: InterviewScheduleRequestDto,
    ) -> InterviewDto:
        """Book a Calendar meeting for an application's current stage+round.

        Order matters: every recruiting-side validation happens BEFORE the
        Calendar call, and the Calendar call happens BEFORE the interview row
        and the application's sub_status are written — a failed booking must
        leave zero new rows and an untouched sub_status. See the module
        docstring's design note for why.

        Args:
            session (AsyncSession): Active database async session.
            current_user (UserContextDto): The authenticated caller (the
                acting recruiter, invited to the meeting and recorded as
                ``scheduled_by``).
            application_id (int): The application to book a meeting for.
            dto (InterviewScheduleRequestDto): The requested slot, in the
                recruiter's own wall-clock terms, and the interviewer, who
                must be the one already assigned to this stage+round.

        Returns:
            InterviewDto: The newly booked meeting.

        Raises:
            ValueError: If the application is missing/not owned, its current
                stage isn't schedulable, its current round already has a
                meeting booked, nobody is assigned to it or ``dto`` names
                someone else, the assignee no longer holds
                ``RECRUITING_INTERVIEW_EVALUATE``, the candidate has no
                contact email on file, or the start time has passed.
        """
        application, _job = await self.application_access.load_owned_application(
            session, current_user, application_id, for_update=True
        )
        if application.stage not in SCHEDULABLE_STAGES:
            raise ValueError(
                "Only behavioral and technical interviews can be scheduled."
            )
        existing = await self.application_interview_repository.get(
            session, application_id, application.stage, application.current_round
        )
        if existing is not None:
            raise ValueError("This session already has an interview meeting scheduled.")
        # The interviewer is chosen by assigning, not by booking: the
        # assignee is who has been reading and discussing the application.
        assignment = await self.application_assignment_repository.get(
            session, application_id, application.stage, application.current_round
        )
        if assignment is None:
            raise ValueError("Assign an interviewer before booking the interview.")
        if assignment.assignee_id != dto.assignee_id:
            raise ValueError(
                "The interview must be booked with the assigned interviewer."
            )
        await self.application_access.validate_interview_assignee(
            session, dto.assignee_id
        )
        start_utc, end_utc = wall_clock_to_utc(
            dto.date, dto.start_time, dto.duration_minutes, dto.timezone
        )
        if start_utc <= datetime.now(timezone.utc):
            raise ValueError(_PAST_START_MESSAGE)
        attendee_ids = [application.user_id, dto.assignee_id, current_user.user_id]
        meeting = await self._create_event(
            session, application, start_utc, end_utc, attendee_ids
        )

        interview = await self.application_interview_repository.create(
            session,
            application_id=application_id,
            stage=application.stage,
            round=application.current_round,
            google_event_id=meeting["google_event_id"],
            meet_link=meeting.get("meet_link") or None,
            start_at=start_utc,
            end_at=end_utc,
            scheduled_by=current_user.user_id,
        )
        # Unconditional -- unlike cancel()'s `if sub_status == "scheduled"`
        # guard below. The two are asymmetric on purpose: booking a NEW
        # meeting means another interview is genuinely about to happen, so
        # moving even an "evaluated" round forward to "scheduled" is correct
        # progress (e.g. a redo after `reassign`). Cancelling a past,
        # already-evaluated interview's calendar entry must NOT erase that
        # evaluation progress, which is why that path only reverts from
        # exactly "scheduled".
        application.sub_status = "scheduled"
        await self.application_repository.update(session, application)
        await record_event(
            session,
            subject_type="application",
            subject_id=application_id,
            actor_id=current_user.user_id,
            event_type=RecruitingEvent.INTERVIEW_SCHEDULED,
            details={
                "stage": application.stage.value,
                "round": application.current_round,
                "assigneeId": dto.assignee_id,
                "startAt": start_utc.isoformat(),
                "endAt": end_utc.isoformat(),
                "timezone": dto.timezone,
                "googleEventId": meeting["google_event_id"],
            },
        )
        await session.commit()

        assignee = await self.users_repository.get_user_by_user_id(
            session, dto.assignee_id
        )
        scheduler = await self.users_repository.get_user_by_user_id(
            session, current_user.user_id
        )
        return self.recruiting_mapper.to_interview_dto(
            interview,
            assignee_id=dto.assignee_id,
            assignee_name=_staff_name(assignee),
            scheduled_by_name=_staff_name(scheduler),
        )

    async def _create_event(
        self,
        session: AsyncSession,
        application,
        start_utc: datetime,
        end_utc: datetime,
        attendee_ids: list[int],
    ) -> dict:
        """Create the Calendar event for the application's current stage.

        Args:
            session (AsyncSession): Active database async session.
            application (ApplicationEntity): The application being interviewed.
            start_utc (datetime): Start, tz-aware UTC.
            end_utc (datetime): End, tz-aware UTC.
            attendee_ids (list[int]): Users to invite.

        Returns:
            dict: ``MeetingSchedulingService.schedule``'s result.

        Raises:
            ValueError: If the candidate has no contact email on file.
        """
        # Hard reject, unlike MeetingSchedulingService.resolve_attendee_emails'
        # own "skip a missing address with a warning" default (see its
        # docstring: "callers for whom a missing address is fatal must check
        # that themselves"). The candidate IS that fatal case: a meeting the
        # candidate never gets invited to is pointless, whereas a missing
        # interviewer/recruiter address is merely degraded (they can still
        # be reached some other way) -- so only the candidate is checked here.
        contact_by_user_id = (
            await self.user_emails_repository.get_contact_emails_by_user_ids(
                session, [application.user_id]
            )
        )
        if not contact_by_user_id.get(application.user_id):
            raise ValueError("This candidate has no email address on file.")

        candidate = await self.users_repository.get_user_by_user_id(
            session, application.user_id
        )
        summary = _meeting_title(
            candidate.first_name if candidate is not None else "",
            application.stage,
        )
        try:
            return await self.meeting_scheduling_service.schedule(
                session,
                summary,
                start_utc,
                end_utc,
                attendee_ids,
                calendar_id=self.interview_calendar_id,
                description=INTERVIEW_MEET_TROUBLE_NOTE,
            )
        except Exception as e:
            self.logger.error(
                "[InterviewSchedulingService] Calendar booking failed for "
                "application_id=%s: %s",
                application.application_id,
                e,
            )
            raise

    async def update(
        self,
        session: AsyncSession,
        current_user: UserContextDto,
        application_id: int,
        dto: InterviewScheduleRequestDto,
    ) -> InterviewDto:
        """Move an already-booked meeting's time.

        The interviewer stays the assignee. To change who interviews, cancel
        the meeting, reassign, and book again.

        A meeting that has already started can still be edited: it can move
        to a future time, or keep its start and change its length. What is
        refused is moving a meeting to a different start in the past.

        When the Calendar event is gone, a new one is created at the new time.
        Cancelling and booking again is no way out for a meeting that has
        started, because ``cancel`` waits for its evaluation.

        ``scheduled_by`` is never touched here (see
        ``ApplicationInterviewRepository.update_schedule``): the recruiter on
        the invite stays whoever first booked it, even if a different owner
        makes this edit.

        Args:
            session (AsyncSession): Active database async session.
            current_user (UserContextDto): The authenticated caller.
            application_id (int): The application whose meeting to move.
            dto (InterviewScheduleRequestDto): The new slot, and the
                interviewer, who must be the current assignee.

        Returns:
            InterviewDto: The updated meeting.

        Raises:
            ValueError: If the application is missing/not owned, no meeting
                is currently booked for its current stage+round, ``dto``
                names someone other than the assignee, the assignee no
                longer holds ``RECRUITING_INTERVIEW_EVALUATE``, the new
                start time has passed, or the Calendar event no longer
                exists and either the kept start time has passed or the
                candidate has no contact email.
        """
        application, _job = await self.application_access.load_owned_application(
            session, current_user, application_id, for_update=True
        )
        interview = await self.application_interview_repository.get(
            session, application_id, application.stage, application.current_round
        )
        if interview is None:
            raise ValueError("No interview meeting is scheduled for this session.")
        existing_assignment = await self.application_assignment_repository.get(
            session, application_id, application.stage, application.current_round
        )
        if existing_assignment is None or existing_assignment.assignee_id != (
            dto.assignee_id
        ):
            raise ValueError(
                "To change the interviewer, cancel the interview, reassign, "
                "and book again."
            )
        await self.application_access.validate_interview_assignee(
            session, dto.assignee_id
        )
        # Snapshot the pre-edit slot before anything below overwrites it, so
        # the activity entry can say what actually changed (see the "from*"
        # fields on the interview_updated details below).
        from_start_at = interview.start_at
        from_end_at = interview.end_at
        from_assignee_id = existing_assignment.assignee_id
        start_utc, end_utc = wall_clock_to_utc(
            dto.date, dto.start_time, dto.duration_minutes, dto.timezone
        )
        if start_utc != from_start_at and start_utc <= datetime.now(timezone.utc):
            raise ValueError(_PAST_START_MESSAGE)
        attendee_ids = [application.user_id, dto.assignee_id, interview.scheduled_by]
        created_event_id = None
        try:
            meeting = await self.meeting_scheduling_service.update(
                session,
                interview.google_event_id,
                start_utc,
                end_utc,
                attendee_ids,
                calendar_id=self.interview_calendar_id,
            )
        except MeetingGoneError as e:
            self.logger.warning(
                "[InterviewSchedulingService] Calendar event %s gone for "
                "application_id=%s: %s",
                interview.google_event_id,
                application_id,
                e,
            )
            if start_utc <= datetime.now(timezone.utc):
                raise ValueError(_MEETING_GONE_MESSAGE) from e
            meeting = await self._create_event(
                session, application, start_utc, end_utc, attendee_ids
            )
            created_event_id = meeting["google_event_id"]
            self.logger.info(
                "[InterviewSchedulingService] Calendar event %s replaces %s for "
                "application_id=%s",
                created_event_id,
                interview.google_event_id,
                application_id,
            )

        try:
            interview = await self.application_interview_repository.update_schedule(
                session,
                interview,
                start_at=start_utc,
                end_at=end_utc,
                meet_link=meeting.get("meet_link") or None,
                google_event_id=meeting["google_event_id"],
            )
            await record_event(
                session,
                subject_type="application",
                subject_id=application_id,
                actor_id=current_user.user_id,
                event_type=RecruitingEvent.INTERVIEW_UPDATED,
                details={
                    "stage": application.stage.value,
                    "round": application.current_round,
                    "assigneeId": dto.assignee_id,
                    "startAt": start_utc.isoformat(),
                    "endAt": end_utc.isoformat(),
                    "timezone": dto.timezone,
                    "googleEventId": meeting["google_event_id"],
                    "fromStartAt": from_start_at.isoformat(),
                    "fromEndAt": from_end_at.isoformat(),
                    "fromAssigneeId": from_assignee_id,
                },
            )
            await session.commit()
        except Exception:
            if created_event_id is not None:
                # Its invitations are out, but no row will point to it.
                self.logger.error(
                    "[InterviewSchedulingService] Could not save Calendar event "
                    "%s for application_id=%s; deleting it",
                    created_event_id,
                    application_id,
                )
                await self.delete_calendar_events([created_event_id])
            raise

        assignee = await self.users_repository.get_user_by_user_id(
            session, dto.assignee_id
        )
        scheduler = await self.users_repository.get_user_by_user_id(
            session, interview.scheduled_by
        )
        return self.recruiting_mapper.to_interview_dto(
            interview,
            assignee_id=dto.assignee_id,
            assignee_name=_staff_name(assignee),
            scheduled_by_name=_staff_name(scheduler),
        )

    async def cancel(
        self,
        session: AsyncSession,
        current_user: UserContextDto,
        application_id: int,
    ) -> None:
        """Cancel an application's current stage+round's booked meeting.

        Deletes the Calendar event (Google mails the cancellation) and the
        stored row; the ``interview_cancelled`` activity entry is the only
        remaining record, matching reject/blacklist's tombstone-free
        approach.

        The application's sub_status falls back to ``"scheduling"`` only
        when it is currently ``"scheduled"``. It is deliberately left alone
        when it's ``"evaluated"``: once the interview has happened and been
        graded, tidying up the calendar entry must not silently erase that
        evaluation progress.

        A meeting that has started can be cancelled only once the current
        interviewer has submitted their evaluation. Submitting needs the
        booked meeting, and a past slot cannot be booked again, so removing it
        earlier would leave them unable to submit.

        Args:
            session (AsyncSession): Active database async session.
            current_user (UserContextDto): The authenticated caller.
            application_id (int): The application whose meeting to cancel.

        Raises:
            ValueError: If the application is missing/not owned, no meeting
                is currently booked for its current stage+round, or the
                meeting has started and its evaluation is not submitted.
        """
        application, _job = await self.application_access.load_owned_application(
            session, current_user, application_id, for_update=True
        )
        interview = await self.application_interview_repository.get(
            session, application_id, application.stage, application.current_round
        )
        if interview is None:
            raise ValueError("No interview meeting is scheduled for this session.")
        if interview.start_at <= datetime.now(
            timezone.utc
        ) and not await self._interviewer_has_submitted(session, application):
            raise ValueError(
                "This interview has already started. Edit it to move it to a new "
                "time, or cancel it after the evaluation is submitted."
            )
        await self._delete_meeting(
            session, interview, application_id, current_user.user_id
        )
        # Guarded -- unlike schedule()'s unconditional `sub_status =
        # "scheduled"` above. See that comment for the other half of the
        # asymmetry: this only reverts from exactly "scheduled", so
        # cancelling a past, already-graded interview's calendar entry never
        # erases "evaluated".
        if application.sub_status == "scheduled":
            application.sub_status = "scheduling"
            await self.application_repository.update(session, application)
        await session.commit()

    async def _interviewer_has_submitted(
        self, session: AsyncSession, application
    ) -> bool:
        """Whether the current stage+round's assignee confirmed an evaluation."""
        assignment = await self.application_assignment_repository.get(
            session,
            application.application_id,
            application.stage,
            application.current_round,
        )
        if assignment is None:
            return False
        evaluation = await self.evaluation_repository.get(
            session,
            application.application_id,
            application.stage,
            application.current_round,
            assignment.assignee_id,
        )
        return evaluation is not None and evaluation.is_confirmed

    async def cancel_for_round(
        self,
        session: AsyncSession,
        application_id: int,
        stage: ApplicationStage,
        round: int,
        actor_user_id: int,
        *,
        via: str,
    ) -> bool:
        """Cancel one round's still-upcoming meeting, mid-caller-transaction.

        The ghost-meeting cleanup: the detail page only ever surfaces the
        meeting on the application's CURRENT stage+round, so once a decision
        moves the application on, a meeting left booked on the round behind it
        is live on everyone's calendar and invisible in Purrf.

        This deletes the Calendar event before the caller commits, so a
        caller whose transaction can still fail afterwards should call
        ``release_for_round`` instead and ``delete_calendar_events`` after its
        commit, as ``BoardService``'s advance/round-advance/reject paths do.
        The block sweep still uses this one: its commit belongs to whichever
        flow applied the block (an approval decision or a direct block).

        Four deliberate differences from ``cancel``, which is the recruiter's
        own explicit "cancel this meeting" action:

        - The stage+round come in as arguments. The caller may already have
          moved the application, so ``application.current_round`` no longer
          points at the round being cleaned up.
        - No ownership check. The caller row-locked the application and gated
          on ownership before deciding; re-checking here would just repeat a
          query, and this method deliberately takes an actor id rather than a
          ``UserContextDto`` to make that non-negotiable.
        - No commit, and no ``sub_status`` write. It runs inside the caller's
          transaction, and the caller overwrites ``sub_status`` immediately
          after (``"pending"``, or ``None`` for a terminal target).
        - A meeting that has already started is left strictly alone. It is
          history rather than a ghost, and deleting its Calendar event would
          mail every attendee a cancellation for something that already
          happened.

        Args:
            session (AsyncSession): The caller's active, uncommitted session.
            application_id (int): The application being decided on.
            stage (ApplicationStage): The stage being left.
            round (int): The round being left, within that stage.
            actor_user_id (int): The recruiter making the decision, recorded
                as the activity entry's actor.
            via (str): Which decision triggered this, recorded as the
                ``interview_cancelled`` entry's ``"via"`` detail so the
                timeline can tell an automatic cleanup apart from a recruiter
                cancelling a meeting on purpose. One of ``"stage_changed"``,
                ``"round_advanced"``, ``"rejected"``.

        Returns:
            bool: True if a meeting was cancelled; False if that round had
                none booked, or the one it had has already started.
        """
        event_id = await self.release_for_round(
            session, application_id, stage, round, actor_user_id, via=via
        )
        if event_id is None:
            return False
        await self.delete_calendar_events([event_id])
        return True

    async def release_for_round(
        self,
        session: AsyncSession,
        application_id: int,
        stage: ApplicationStage,
        round: int,
        actor_user_id: int,
        *,
        via: str,
    ) -> str | None:
        """The database half of ``cancel_for_round``; leaves the Calendar alone.

        Removes the round's still-upcoming meeting row and records its
        ``interview_cancelled`` entry inside the caller's transaction, and
        hands back the Calendar event id for the caller to pass to
        ``delete_calendar_events`` once that transaction has committed. Google
        mails the cancellation the moment the event is deleted, so deleting it
        before the commit would announce a decision that may still roll back.

        Args:
            session (AsyncSession): The caller's active, uncommitted session.
            application_id (int): The application being decided on.
            stage (ApplicationStage): The stage being left.
            round (int): The round being left, within that stage.
            actor_user_id (int): Recorded as the activity entry's actor.
            via (str): As in ``cancel_for_round``.

        Returns:
            str | None: The event to delete after commit; None if that round
                had no meeting booked, or the one it had has already started.
        """
        interview = await self.application_interview_repository.get(
            session, application_id, stage, round
        )
        if interview is None:
            return None
        if interview.start_at <= datetime.now(timezone.utc):
            return None
        await self._remove_meeting_row(
            session,
            interview,
            application_id,
            actor_user_id,
            extra_details={"via": via},
        )
        return interview.google_event_id

    async def delete_calendar_events(self, event_ids: list[str]) -> None:
        """Delete interview Calendar events; Google mails the cancellations.

        Never raises. A caller running this after its commit has already
        made the decision stand, and a delete Google refuses is logged and
        swallowed under the same end-state-wins policy as ``_delete_meeting``.

        Args:
            event_ids (list[str]): Calendar event ids to delete.
        """
        if not event_ids:
            return
        try:
            _succeeded, failed = await self.meeting_scheduling_service.cancel(
                list(event_ids), calendar_id=self.interview_calendar_id
            )
        except Exception:
            self.logger.exception(
                "[InterviewSchedulingService] Failed to delete Calendar "
                "event(s) %s; their rows are already gone.",
                event_ids,
            )
            return
        if failed:
            self.logger.warning(
                "[InterviewSchedulingService] Failed to delete Calendar "
                "event(s) %s; their rows are already gone.",
                failed,
            )

    async def _delete_meeting(
        self,
        session: AsyncSession,
        interview,
        application_id: int,
        actor_user_id: int,
        extra_details: dict | None = None,
    ) -> None:
        """Drop a meeting's Calendar event, its row, and log the cancellation.

        Used by ``cancel``. The activity payload lives in
        ``_remove_meeting_row``, shared with ``release_for_round``. Neither the
        application's ``sub_status`` nor the commit belongs here.

        A Calendar delete that Google refuses is logged and swallowed: the row
        is removed anyway, because the desired end state is "this meeting is
        gone from Purrf", and blocking on Google would leave the caller's
        decision half-applied.

        Args:
            session (AsyncSession): Active database async session.
            interview (ApplicationInterviewEntity): The row to remove.
            application_id (int): Its owning application.
            actor_user_id (int): Recorded as the activity entry's actor.
            extra_details (dict | None): Extra keys merged into the
                ``interview_cancelled`` details payload.
        """
        _succeeded, failed = await self.meeting_scheduling_service.cancel(
            [interview.google_event_id],
            calendar_id=self.interview_calendar_id,
        )
        if failed:
            self.logger.warning(
                "[InterviewSchedulingService] Failed to delete Calendar "
                "event(s) %s for application_id=%s; removing the local row "
                "anyway (end state is what matters).",
                failed,
                application_id,
            )
        await self._remove_meeting_row(
            session, interview, application_id, actor_user_id, extra_details
        )

    async def _remove_meeting_row(
        self,
        session: AsyncSession,
        interview,
        application_id: int,
        actor_user_id: int,
        extra_details: dict | None = None,
    ) -> None:
        """Delete a meeting's row and log the cancellation; no Calendar call."""
        # The interview entity stores no attendee snapshot itself (see its
        # docstring); the assignee it was scheduled with comes from the
        # assignment row, read before the row is deleted below.
        assignment = await self.application_assignment_repository.get(
            session, application_id, interview.stage, interview.round
        )
        cancelled_assignee_id = assignment.assignee_id if assignment else None

        await self.application_interview_repository.delete(session, interview)
        await record_event(
            session,
            subject_type="application",
            subject_id=application_id,
            actor_id=actor_user_id,
            event_type=RecruitingEvent.INTERVIEW_CANCELLED,
            details={
                "stage": interview.stage.value,
                "round": interview.round,
                "assigneeId": cancelled_assignee_id,
                "startAt": interview.start_at.isoformat(),
                "endAt": interview.end_at.isoformat(),
                # No zone key, unlike the scheduled/updated entries above:
                # those record the wall clock the recruiter typed, and a cancel
                # types nothing. The timeline renders these instants in the
                # reader's own zone anyway.
                "googleEventId": interview.google_event_id,
                **(extra_details or {}),
            },
        )
