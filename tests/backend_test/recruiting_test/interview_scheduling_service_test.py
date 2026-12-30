import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

from backend.communication.email_templates import INTERVIEW_MEET_TROUBLE_NOTE
from backend.common.exceptions import MeetingGoneError
from backend.common.recruiting_enums import ApplicationStage
from backend.dto.interview_dto import InterviewScheduleRequestDto
from backend.dto.user_context_dto import UserContextDto
from backend.entity.application_entity import ApplicationEntity
from backend.recruiting.application_access import ApplicationAccess
from backend.recruiting.interview_scheduling_service import InterviewSchedulingService
from backend.recruiting.recruiting_mapper import RecruitingMapper
from backend.repository.application_assignment_repository import (
    ApplicationAssignmentRepository,
)
from backend.repository.application_interview_repository import (
    ApplicationInterviewRepository,
)
from backend.repository.evaluation_repository import EvaluationRepository

CANDIDATE_ID = 3
ASSIGNEE_ID = 42
OWNER_ID = 2
APPLICATION_ID = 10
JOB_ID = 1
NOW = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)


class _BaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.session = AsyncMock()
        recorder = patch(
            "backend.recruiting.interview_scheduling_service.record_event",
            new_callable=AsyncMock,
        )
        self.record_event = recorder.start()
        self.addCleanup(recorder.stop)
        # Before every slot these tests book, so none of them expires.
        clock = patch("backend.recruiting.interview_scheduling_service.datetime")
        clock.start().now.return_value = NOW
        self.addCleanup(clock.stop)

        # autospec (not a bare MagicMock) so a caller/repo signature drift
        # (e.g. a new required param) fails the test instead of silently
        # accepting any arity -- same convention board_service_test.py uses.
        self.application_access = create_autospec(ApplicationAccess, instance=True)
        self.assignment_repo = create_autospec(
            ApplicationAssignmentRepository, instance=True
        )
        self.interview_repo = create_autospec(
            ApplicationInterviewRepository, instance=True
        )
        self.evaluation_repo = create_autospec(EvaluationRepository, instance=True)
        self.evaluation_repo.get.return_value = None
        self.application_repo = MagicMock()
        self.application_repo.update = AsyncMock(
            side_effect=lambda session, entity: entity
        )
        self.users_repo = MagicMock()
        self.user_emails_repo = MagicMock()
        self.user_emails_repo.get_contact_emails_by_user_ids = AsyncMock(
            return_value={CANDIDATE_ID: "cand@example.com"}
        )
        self.meeting_svc = AsyncMock()
        self.meeting_svc.schedule = AsyncMock(return_value=self._meeting_result())
        self.meeting_svc.update = AsyncMock(return_value=self._meeting_result())
        self.meeting_svc.cancel = AsyncMock(return_value=(["evt-1"], []))
        self.logger = MagicMock()
        self.mapper = RecruitingMapper()

        self.application = self._application()
        self.job = SimpleNamespace(job_id=JOB_ID)
        self.application_access.load_owned_application = AsyncMock(
            return_value=(self.application, self.job)
        )
        self.application_access.validate_interview_assignee = AsyncMock(
            return_value=None
        )
        self.interview_repo.get = AsyncMock(return_value=None)
        self.interview_repo.create = AsyncMock(side_effect=self._create_interview)
        self.interview_repo.update_schedule = AsyncMock(
            side_effect=self._update_interview_schedule
        )
        self.interview_repo.delete = AsyncMock()
        # The "existing assignment" update()/cancel() read before overwriting/
        # deleting -- default matches _interview_row()'s implied assignee so
        # a test that doesn't care about the "from" assignee still gets a
        # real int rather than an unconfigured autospec MagicMock.
        self.assignment_repo.get = AsyncMock(
            return_value=self._assignment_row(assignee_id=ASSIGNEE_ID)
        )

        self.service = InterviewSchedulingService(
            self.logger,
            self.application_access,
            self.application_repo,
            self.assignment_repo,
            self.interview_repo,
            self.users_repo,
            self.user_emails_repo,
            self.meeting_svc,
            self.mapper,
            "cal-interview",
            self.evaluation_repo,
        )

        # Candidate/interviewer/recruiter are ALL fetched through
        # get_user_by_user_id -- a single return_value would let the
        # recruiter silently inherit the candidate's name, so this is
        # keyed by id (mirrors board_service_test.py's `_users_by_id`).
        self._users_by_id({
            CANDIDATE_ID: self._person("Ana", "Lopez"),
            ASSIGNEE_ID: self._person("Ivy", "Interviewer"),
            OWNER_ID: self._person("Rae", "Recruiter"),
        })

    def _person(self, first, last, preferred=None):
        """A users row as the service reads it: three name columns."""
        return SimpleNamespace(
            first_name=first, last_name=last, preferred_name=preferred
        )

    def _users_by_id(self, rows):
        async def lookup(_session, user_id):
            return rows.get(user_id)

        self.users_repo.get_user_by_user_id = AsyncMock(side_effect=lookup)

    def _application(
        self,
        stage=ApplicationStage.BEHAVIORAL,
        round=1,
        sub_status="scheduling",
    ):
        app = ApplicationEntity(
            job_id=JOB_ID,
            user_id=CANDIDATE_ID,
            stage=stage,
            sub_status=sub_status,
            current_round=round,
        )
        app.application_id = APPLICATION_ID
        return app

    def _ctx(self, user_id=OWNER_ID):
        return UserContextDto(sub="s", primary_email="hr@x.com", user_id=user_id)

    def _dto(
        self,
        assignee_id=ASSIGNEE_ID,
        day=date(2026, 8, 5),
        start_time="14:00",
        duration_minutes=45,
        timezone_name="America/Los_Angeles",
    ):
        return InterviewScheduleRequestDto(
            assignee_id=assignee_id,
            date=day,
            start_time=start_time,
            duration_minutes=duration_minutes,
            timezone=timezone_name,
        )

    def _meeting_result(self, event_id="evt-1", meet_link="https://meet.example/abc"):
        return {
            "google_event_id": event_id,
            "meet_link": meet_link,
            "entry_points": [],
            "conference_id": "conf-1",
            "created": "2026-08-01T00:00:00Z",
        }

    def _assignment_row(self, **overrides):
        base = dict(
            application_id=APPLICATION_ID,
            stage=ApplicationStage.BEHAVIORAL,
            round=1,
            assignee_id=ASSIGNEE_ID,
            assigned_by=OWNER_ID,
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    def _interview_row(self, **overrides):
        base = dict(
            interview_id=99,
            application_id=APPLICATION_ID,
            stage=ApplicationStage.BEHAVIORAL,
            round=1,
            google_event_id="evt-1",
            meet_link="https://meet.example/abc",
            start_at=datetime(2026, 8, 5, 21, 0, tzinfo=timezone.utc),
            end_at=datetime(2026, 8, 5, 21, 45, tzinfo=timezone.utc),
            scheduled_by=OWNER_ID,
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    async def _create_interview(self, session, **kwargs):
        return SimpleNamespace(interview_id=99, **kwargs)

    async def _update_interview_schedule(self, session, entity, **kwargs):
        for key, value in kwargs.items():
            setattr(entity, key, value)
        return entity


# -- schedule: happy path --


class ScheduleTest(_BaseTest):
    async def test_converts_wall_clock_to_utc(self):
        # 2:00 PM America/Los_Angeles on 2026-08-05 is PDT (UTC-7) => 21:00Z
        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )
        _session, _summary, passed_start, passed_end, _attendees = (
            self.meeting_svc.schedule.call_args.args
        )
        self.assertEqual(passed_start, datetime(2026, 8, 5, 21, 0, tzinfo=timezone.utc))
        self.assertEqual(passed_end, datetime(2026, 8, 5, 21, 45, tzinfo=timezone.utc))

    async def test_converts_wall_clock_across_the_dst_boundary(self):
        # 2026-11-05 is PST (UTC-8) => 2:00 PM local is 22:00Z, not 21:00Z.
        # A naive "always -7" would put this meeting an hour off.
        dto = self._dto(day=date(2026, 11, 5))
        await self.service.schedule(self.session, self._ctx(), APPLICATION_ID, dto)
        _session, _summary, passed_start, passed_end, _attendees = (
            self.meeting_svc.schedule.call_args.args
        )
        self.assertEqual(
            passed_start, datetime(2026, 11, 5, 22, 0, tzinfo=timezone.utc)
        )
        self.assertEqual(passed_end, datetime(2026, 11, 5, 22, 45, tzinfo=timezone.utc))

    async def test_builds_the_meeting_title_from_first_name_and_stage(self):
        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )
        passed_summary = self.meeting_svc.schedule.call_args.args[1]
        self.assertEqual(passed_summary, "Ana/Circle Cat, Behavioral")

    async def test_describes_what_to_do_when_the_meet_fails(self):
        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )
        self.assertEqual(
            self.meeting_svc.schedule.call_args.kwargs["description"],
            "If you have trouble entering the Google Meet or are waiting alone for "
            "more than 10 minutes, please email your interviewer so we can get "
            "things back on track right away.",
        )

    async def test_title_has_no_round_suffix_on_a_later_round(self):
        self.application.current_round = 2
        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )
        passed_summary = self.meeting_svc.schedule.call_args.args[1]
        self.assertEqual(passed_summary, "Ana/Circle Cat, Behavioral")

    async def test_names_interview_staff_by_their_preferred_name(self):
        """Interviewer and scheduler are colleagues, named by the shared rule."""
        self._users_by_id({
            CANDIDATE_ID: self._person("Ana", "Lopez"),
            ASSIGNEE_ID: self._person("Ivy", "Interviewer", preferred="Iv"),
            OWNER_ID: self._person("Rae", "Recruiter", preferred="Ray"),
        })

        result = await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )

        self.assertEqual(result.assignee_name, "Iv")
        self.assertEqual(result.scheduled_by_name, "Ray")

    async def test_names_interview_staff_with_no_name_by_user_id(self):
        """A colleague with no name reads User <id>, never an empty string."""
        self._users_by_id({
            CANDIDATE_ID: self._person("Ana", "Lopez"),
            ASSIGNEE_ID: SimpleNamespace(
                user_id=ASSIGNEE_ID, first_name="", last_name="", preferred_name=None
            ),
            OWNER_ID: SimpleNamespace(
                user_id=OWNER_ID, first_name=None, last_name=None, preferred_name=""
            ),
        })

        result = await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )

        self.assertEqual(result.assignee_name, f"User {ASSIGNEE_ID}")
        self.assertEqual(result.scheduled_by_name, f"User {OWNER_ID}")

    async def test_calendar_title_uses_the_candidates_legal_first_name(self):
        """The invitation a candidate receives names them legally."""
        self._users_by_id({
            CANDIDATE_ID: self._person("Ana", "Lopez", preferred="Annie"),
            ASSIGNEE_ID: self._person("Ivy", "Interviewer"),
            OWNER_ID: self._person("Rae", "Recruiter"),
        })

        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )

        self.assertEqual(
            self.meeting_svc.schedule.call_args.args[1],
            "Ana/Circle Cat, Behavioral",
        )

    async def test_tech_stage_title_says_technical(self):
        self.application.stage = ApplicationStage.TECH
        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )
        passed_summary = self.meeting_svc.schedule.call_args.args[1]
        self.assertEqual(passed_summary, "Ana/Circle Cat, Technical")

    async def test_books_on_the_configured_interview_calendar(self):
        """The injected container must reach the shared scheduling service.

        That service is an AsyncMock here, so nothing else in this file would
        go red if the argument stopped being passed -- this assertion is the
        only guard against interviews silently landing on the shared primary
        calendar, where a non-prod delete can reach a real prod event.
        """
        await self.service.schedule(
            self.session, self._ctx(), APPLICATION_ID, self._dto()
        )
        call_kwargs = self.meeting_svc.schedule.call_args.kwargs
        self.assertEqual(call_kwargs["calendar_id"], "cal-interview")

    async def test_invites_candidate_interviewer_and_the_acting_recruiter(self):
        await self.service.schedule(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
        )
        passed_attendee_ids = self.meeting_svc.schedule.call_args.args[4]
        self.assertEqual(passed_attendee_ids, [CANDIDATE_ID, ASSIGNEE_ID, OWNER_ID])

    async def test_persists_the_row_and_marks_the_application_scheduled(self):
        result = await self.service.schedule(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
        )
        self.interview_repo.create.assert_awaited_once()
        kwargs = self.interview_repo.create.call_args.kwargs
        self.assertEqual(kwargs["application_id"], APPLICATION_ID)
        self.assertEqual(kwargs["stage"], ApplicationStage.BEHAVIORAL)
        self.assertEqual(kwargs["round"], 1)
        self.assertEqual(kwargs["google_event_id"], "evt-1")
        self.assertEqual(kwargs["meet_link"], "https://meet.example/abc")
        # The recruiter's picked zone is an INPUT only -- it converts the wall
        # clock to UTC and is never persisted, because every surface renders
        # these instants in the viewer's own zone instead.
        self.assertNotIn("timezone", kwargs)
        self.assertEqual(kwargs["scheduled_by"], OWNER_ID)
        self.assertEqual(self.application.sub_status, "scheduled")
        self.application_repo.update.assert_awaited_once_with(
            self.session, self.application
        )
        self.session.commit.assert_awaited_once()
        self.assertEqual(result.interview_id, 99)
        self.assertEqual(result.assignee_id, ASSIGNEE_ID)
        self.assertEqual(result.assignee_name, "Ivy Interviewer")
        self.assertEqual(result.scheduled_by_name, "Rae Recruiter")

    async def test_writes_an_interview_scheduled_activity_entry(self):
        await self.service.schedule(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
        )
        self.record_event.assert_awaited_once()
        args, kwargs = self.record_event.call_args
        self.assertEqual(args[0], self.session)
        self.assertEqual(kwargs["subject_id"], APPLICATION_ID)
        self.assertEqual(kwargs["actor_id"], OWNER_ID)
        self.assertEqual(kwargs["event_type"], "recruiting.interview_scheduled")
        self.assertEqual(kwargs["details"]["assigneeId"], ASSIGNEE_ID)

    async def test_interview_scheduled_activity_carries_the_full_detail_set(self):
        # The timeline needs the zone and the calendar event id (not just the
        # UTC instant) to render "Scheduled the Behavioral interview meeting
        # for 2026-08-05 14:00 America/Los_Angeles with <name>" without
        # guessing -- see get_application_activity's _ASSIGNEE_NAME_FIELDS
        # entry, which resolves assigneeId -> assigneeName from this same dict.
        await self.service.schedule(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
        )
        _args, kwargs = self.record_event.call_args
        self.assertEqual(
            kwargs["details"],
            {
                "stage": "behavioral",
                "round": 1,
                "assigneeId": ASSIGNEE_ID,
                "startAt": "2026-08-05T21:00:00+00:00",
                "endAt": "2026-08-05T21:45:00+00:00",
                "timezone": "America/Los_Angeles",
                "googleEventId": "evt-1",
            },
        )

    async def test_leaves_the_rounds_assignment_alone(self):
        # The interviewer was chosen when they were assigned; booking must not
        # rewrite the row (it would also replace who assigned them).
        await self.service.schedule(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
        )
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_requests_owner_only_access_not_assignee_or_read_all(self):
        # Booking a meeting is a job-ownership decision, not something a
        # mere assignee or a read.all holder may do -- assert exactly which
        # access flags this service asks ApplicationAccess for, so a
        # regression here (e.g. `allow_assignee=True`) is caught even though
        # every other test mocks load_owned_application to always succeed.
        ctx = self._ctx(user_id=OWNER_ID)
        await self.service.schedule(self.session, ctx, APPLICATION_ID, self._dto())
        self.application_access.load_owned_application.assert_awaited_once_with(
            self.session, ctx, APPLICATION_ID, for_update=True
        )


# -- schedule: rejection paths --


class ScheduleRejectionTest(_BaseTest):
    async def test_a_non_owner_gets_the_collapsed_not_found_error(self):
        self.application_access.load_owned_application = AsyncMock(
            side_effect=ValueError(f"application {APPLICATION_ID} not found")
        )
        with self.assertRaises(ValueError) as ctx:
            await self.service.schedule(
                self.session, self._ctx(user_id=999), APPLICATION_ID, self._dto()
            )
        self.assertEqual(str(ctx.exception), f"application {APPLICATION_ID} not found")
        self.meeting_svc.schedule.assert_not_awaited()

    async def test_a_non_interview_stage_is_rejected(self):
        self.application.stage = ApplicationStage.RECRUITER_SCREENING
        with self.assertRaises(ValueError):
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.schedule.assert_not_awaited()
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_a_terminal_stage_is_rejected(self):
        self.application.stage = ApplicationStage.REJECTED
        with self.assertRaises(ValueError):
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.schedule.assert_not_awaited()

    async def test_an_already_booked_round_is_rejected(self):
        self.interview_repo.get = AsyncMock(return_value=self._interview_row())
        with self.assertRaises(ValueError):
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.schedule.assert_not_awaited()
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_a_round_with_nobody_assigned_is_rejected(self):
        self.assignment_repo.get = AsyncMock(return_value=None)
        with self.assertRaises(ValueError) as ctx:
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.assertEqual(
            str(ctx.exception), "Assign an interviewer before booking the interview."
        )
        self.meeting_svc.schedule.assert_not_awaited()
        self.interview_repo.create.assert_not_awaited()

    async def test_booking_with_someone_other_than_the_assignee_is_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto(assignee_id=55)
            )
        self.assertEqual(
            str(ctx.exception),
            "The interview must be booked with the assigned interviewer.",
        )
        self.meeting_svc.schedule.assert_not_awaited()
        self.interview_repo.create.assert_not_awaited()

    async def test_an_assignee_without_the_evaluate_permission_is_rejected(self):
        self.application_access.validate_interview_assignee = AsyncMock(
            side_effect=ValueError(
                f"assignee {ASSIGNEE_ID} is not an active interview evaluator"
            )
        )
        with self.assertRaises(ValueError):
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.schedule.assert_not_awaited()
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_a_candidate_with_no_email_is_rejected(self):
        self.user_emails_repo.get_contact_emails_by_user_ids = AsyncMock(
            return_value={}
        )
        with self.assertRaises(ValueError):
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.schedule.assert_not_awaited()
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_a_start_time_that_has_passed_is_rejected(self):
        # 05:00 in Los Angeles is exactly NOW; one minute later is bookable.
        for day, start_time in ((date(2025, 8, 5), "14:00"), (NOW.date(), "05:00")):
            with self.subTest(day=day), self.assertRaises(ValueError) as ctx:
                await self.service.schedule(
                    self.session,
                    self._ctx(),
                    APPLICATION_ID,
                    self._dto(day=day, start_time=start_time),
                )
            self.assertEqual(str(ctx.exception), "Choose a start time in the future.")
        self.meeting_svc.schedule.assert_not_awaited()
        self.interview_repo.create.assert_not_awaited()
        self.assertEqual(self.application.sub_status, "scheduling")

        await self.service.schedule(
            self.session,
            self._ctx(),
            APPLICATION_ID,
            self._dto(day=NOW.date(), start_time="05:01"),
        )
        self.meeting_svc.schedule.assert_awaited_once()

    async def test_nothing_is_written_when_google_fails(self):
        self.meeting_svc.schedule = AsyncMock(side_effect=RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            await self.service.schedule(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.interview_repo.create.assert_not_awaited()
        self.assertEqual(self.application.sub_status, "scheduling")
        self.application_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()


# -- update --


class UpdateTest(_BaseTest):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.existing = self._interview_row()
        self.interview_repo.get = AsyncMock(return_value=self.existing)

    async def test_moves_the_time_and_keeps_scheduled_by(self):
        # A different caller than the original scheduler (OWNER_ID) makes
        # the edit; `scheduled_by` on the invite must not change.
        dto = self._dto(day=date(2026, 8, 6), start_time="15:00")
        result = await self.service.update(
            self.session, self._ctx(user_id=999), APPLICATION_ID, dto
        )
        self.meeting_svc.update.assert_awaited_once()
        args = self.meeting_svc.update.call_args.args
        self.assertEqual(args[0], self.session)
        self.assertEqual(args[1], "evt-1")
        self.assertEqual(args[2], datetime(2026, 8, 6, 22, 0, tzinfo=timezone.utc))
        self.assertEqual(args[3], datetime(2026, 8, 6, 22, 45, tzinfo=timezone.utc))
        self.assertEqual(self.existing.scheduled_by, OWNER_ID)
        self.assertEqual(result.scheduled_by_name, "Rae Recruiter")

    async def test_patches_on_the_configured_interview_calendar(self):
        """A reschedule must name the same container the booking went to.

        A patch aimed at the wrong calendar does not fail the way a delete
        does: if the id exists there, it moves that event and mails everyone
        the change.
        """
        await self.service.update(
            self.session,
            self._ctx(user_id=OWNER_ID),
            APPLICATION_ID,
            self._dto(day=date(2026, 8, 6), start_time="15:00"),
        )
        call_kwargs = self.meeting_svc.update.call_args.kwargs
        self.assertEqual(call_kwargs["calendar_id"], "cal-interview")

    async def test_a_different_interviewer_is_rejected(self):
        # Changing who interviews goes through cancel, reassign, book again,
        # so the calendar invite and the assignment cannot drift apart.
        with self.assertRaises(ValueError) as ctx:
            await self.service.update(
                self.session,
                self._ctx(user_id=OWNER_ID),
                APPLICATION_ID,
                self._dto(assignee_id=55),
            )
        self.assertEqual(
            str(ctx.exception),
            "To change the interviewer, cancel the interview, reassign, "
            "and book again.",
        )
        self.meeting_svc.update.assert_not_awaited()
        self.interview_repo.update_schedule.assert_not_awaited()
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_leaves_the_rounds_assignment_alone(self):
        await self.service.update(
            self.session,
            self._ctx(user_id=OWNER_ID),
            APPLICATION_ID,
            self._dto(day=date(2026, 8, 6)),
        )
        self.meeting_svc.update.assert_awaited_once()
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_moving_a_meeting_to_a_past_time_is_rejected(self):
        for start_at in (
            self.existing.start_at,
            datetime(2020, 1, 1, tzinfo=timezone.utc),
        ):
            self.existing.start_at = start_at
            with self.subTest(start_at=start_at), self.assertRaises(ValueError) as ctx:
                await self.service.update(
                    self.session,
                    self._ctx(),
                    APPLICATION_ID,
                    self._dto(day=date(2025, 8, 6)),
                )
            self.assertEqual(str(ctx.exception), "Choose a start time in the future.")
        self.meeting_svc.update.assert_not_awaited()
        self.interview_repo.update_schedule.assert_not_awaited()

    async def test_a_past_meeting_can_change_its_length(self):
        self.existing.start_at = datetime(2026, 7, 1, 21, 0, tzinfo=timezone.utc)
        self.existing.end_at = datetime(2026, 7, 1, 21, 45, tzinfo=timezone.utc)
        await self.service.update(
            self.session,
            self._ctx(),
            APPLICATION_ID,
            self._dto(day=date(2026, 7, 1), duration_minutes=60),
        )
        self.assertEqual(
            self.existing.end_at, datetime(2026, 7, 1, 22, 0, tzinfo=timezone.utc)
        )

    async def test_a_past_meeting_can_move_to_a_future_time(self):
        self.existing.start_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
        dto = self._dto(day=date(2026, 8, 6))
        await self.service.update(self.session, self._ctx(), APPLICATION_ID, dto)
        self.meeting_svc.update.assert_awaited_once()

    async def test_a_gone_calendar_event_is_created_again_at_the_new_time(self):
        # Already started: cancelling it is refused, so Edit is the way out.
        self.existing.start_at = datetime(2026, 7, 31, 21, 0, tzinfo=timezone.utc)
        self.meeting_svc.update = AsyncMock(side_effect=MeetingGoneError("gone"))
        self.meeting_svc.schedule = AsyncMock(
            return_value=self._meeting_result("evt-2", "https://meet.example/new")
        )
        dto = self._dto(day=date(2026, 8, 6), start_time="15:00")

        # Someone other than whoever booked it: the booker stays invited.
        await self.service.update(
            self.session, self._ctx(user_id=999), APPLICATION_ID, dto
        )

        start = datetime(2026, 8, 6, 22, 0, tzinfo=timezone.utc)
        end = datetime(2026, 8, 6, 22, 45, tzinfo=timezone.utc)
        self.meeting_svc.schedule.assert_awaited_once_with(
            self.session,
            "Ana/Circle Cat, Behavioral",
            start,
            end,
            [CANDIDATE_ID, ASSIGNEE_ID, OWNER_ID],
            calendar_id="cal-interview",
            description=INTERVIEW_MEET_TROUBLE_NOTE,
        )
        self.assertEqual(self.existing.google_event_id, "evt-2")
        self.assertEqual(self.existing.meet_link, "https://meet.example/new")
        self.assertEqual(self.existing.start_at, start)
        details = self.record_event.call_args.kwargs["details"]
        self.assertEqual(details["googleEventId"], "evt-2")
        self.session.commit.assert_awaited_once()

    async def test_a_gone_calendar_event_is_not_created_again_in_the_past(self):
        # The start is kept and only the length changes, which an existing
        # event allows; a new invitation for a past time makes no sense.
        self.existing.start_at = datetime(2026, 7, 31, 21, 0, tzinfo=timezone.utc)
        self.meeting_svc.update = AsyncMock(side_effect=MeetingGoneError("gone"))
        dto = self._dto(day=date(2026, 7, 31), start_time="14:00", duration_minutes=60)

        with self.assertRaisesRegex(ValueError, "start time in the future"):
            await self.service.update(self.session, self._ctx(), APPLICATION_ID, dto)

        self.meeting_svc.schedule.assert_not_awaited()
        self.interview_repo.update_schedule.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_a_failed_second_creation_leaves_the_row_unchanged(self):
        self.meeting_svc.update = AsyncMock(side_effect=MeetingGoneError("gone"))
        self.meeting_svc.schedule = AsyncMock(side_effect=RuntimeError("google down"))
        with self.assertRaises(RuntimeError):
            await self.service.update(
                self.session,
                self._ctx(),
                APPLICATION_ID,
                self._dto(day=date(2026, 8, 6), start_time="09:00"),
            )
        self.interview_repo.update_schedule.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_a_recreated_event_is_deleted_when_saving_it_fails(self):
        self.meeting_svc.update = AsyncMock(side_effect=MeetingGoneError("gone"))
        self.meeting_svc.schedule = AsyncMock(
            return_value=self._meeting_result("evt-2")
        )
        self.session.commit.side_effect = RuntimeError("db down")
        with self.assertRaisesRegex(RuntimeError, "db down"):
            await self.service.update(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.cancel.assert_awaited_once_with(
            ["evt-2"], calendar_id="cal-interview"
        )

    async def test_a_patched_event_is_kept_when_saving_fails(self):
        self.session.commit.side_effect = RuntimeError("db down")
        with self.assertRaisesRegex(RuntimeError, "db down"):
            await self.service.update(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.cancel.assert_not_awaited()

    async def test_a_gone_event_is_not_created_again_without_a_candidate_email(self):
        self.meeting_svc.update = AsyncMock(side_effect=MeetingGoneError("gone"))
        self.user_emails_repo.get_contact_emails_by_user_ids = AsyncMock(
            return_value={}
        )
        with self.assertRaisesRegex(ValueError, "no email address"):
            await self.service.update(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.schedule.assert_not_awaited()

    async def test_writes_an_interview_updated_activity_entry(self):
        await self.service.update(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
        )
        self.record_event.assert_awaited_once()
        _args, kwargs = self.record_event.call_args
        self.assertEqual(kwargs["event_type"], "recruiting.interview_updated")

    async def test_interview_updated_activity_carries_the_full_detail_set_incl_from_fields(
        self,
    ):
        # The "from*" fields let the timeline say what actually changed --
        # see the `fromAssigneeId` -> `fromAssigneeName` entry in
        # get_application_activity's _ASSIGNEE_NAME_FIELDS, which resolves it
        # from this same dict. The interviewer cannot change here, so
        # fromAssigneeId always equals assigneeId.
        dto = self._dto(day=date(2026, 8, 6), start_time="15:00")
        await self.service.update(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, dto
        )
        _args, kwargs = self.record_event.call_args
        self.assertEqual(
            kwargs["details"],
            {
                "stage": "behavioral",
                "round": 1,
                "assigneeId": ASSIGNEE_ID,
                "startAt": "2026-08-06T22:00:00+00:00",
                "endAt": "2026-08-06T22:45:00+00:00",
                "timezone": "America/Los_Angeles",
                "googleEventId": "evt-1",
                "fromStartAt": "2026-08-05T21:00:00+00:00",
                "fromEndAt": "2026-08-05T21:45:00+00:00",
                "fromAssigneeId": ASSIGNEE_ID,
            },
        )

    async def test_a_round_with_no_assignment_row_is_rejected(self):
        self.assignment_repo.get = AsyncMock(return_value=None)
        with self.assertRaises(ValueError):
            await self.service.update(
                self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.update.assert_not_awaited()

    async def test_no_booking_yet_is_rejected(self):
        self.interview_repo.get = AsyncMock(return_value=None)
        with self.assertRaises(ValueError):
            await self.service.update(
                self.session, self._ctx(), APPLICATION_ID, self._dto()
            )
        self.meeting_svc.update.assert_not_awaited()

    async def test_requests_owner_only_access_not_assignee_or_read_all(self):
        # Same access-flag guard as schedule's: rescheduling/reassigning a
        # meeting is an owner decision, not something a mere assignee or a
        # read.all holder may do.
        ctx = self._ctx(user_id=OWNER_ID)
        await self.service.update(self.session, ctx, APPLICATION_ID, self._dto())
        self.application_access.load_owned_application.assert_awaited_once_with(
            self.session, ctx, APPLICATION_ID, for_update=True
        )


# -- cancel --


class CancelTest(_BaseTest):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.existing = self._interview_row()
        self.interview_repo.get = AsyncMock(return_value=self.existing)

    async def test_deletes_the_row_and_writes_an_activity_entry(self):
        await self.service.cancel(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID
        )
        self.interview_repo.delete.assert_awaited_once_with(self.session, self.existing)
        self.record_event.assert_awaited_once()
        _args, kwargs = self.record_event.call_args
        self.assertEqual(kwargs["event_type"], "recruiting.interview_cancelled")
        self.meeting_svc.cancel.assert_awaited_once_with(
            ["evt-1"], calendar_id="cal-interview"
        )
        self.session.commit.assert_awaited_once()

    async def test_interview_cancelled_activity_carries_the_full_detail_set(self):
        # Unlike schedule/update, this used to write only {stage, round}: the
        # timeline needs what was cancelled (who, when) to say "Cancelled the
        # Behavioral interview meeting that was set for ..." -- read from the
        # interview row (start/end/event id) and the assignment row (assignee,
        # since the interview entity itself stores no attendee snapshot), both
        # BEFORE the row is deleted.
        #
        # No zone key, unlike schedule/update: those record the wall clock the
        # recruiter typed, and a cancel types nothing. The timeline renders
        # these instants in the reader's own zone.
        await self.service.cancel(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID
        )
        _args, kwargs = self.record_event.call_args
        self.assertEqual(
            kwargs["details"],
            {
                "stage": "behavioral",
                "round": 1,
                "assigneeId": ASSIGNEE_ID,
                "startAt": "2026-08-05T21:00:00+00:00",
                "endAt": "2026-08-05T21:45:00+00:00",
                "googleEventId": "evt-1",
            },
        )

    async def test_interview_cancelled_assignee_is_none_when_no_assignment_row_exists(
        self,
    ):
        self.assignment_repo.get = AsyncMock(return_value=None)
        await self.service.cancel(
            self.session, self._ctx(user_id=OWNER_ID), APPLICATION_ID
        )
        _args, kwargs = self.record_event.call_args
        self.assertIsNone(kwargs["details"]["assigneeId"])

    async def test_scheduled_sub_status_falls_back_to_scheduling(self):
        self.application.sub_status = "scheduled"
        await self.service.cancel(self.session, self._ctx(), APPLICATION_ID)
        self.assertEqual(self.application.sub_status, "scheduling")
        self.application_repo.update.assert_awaited_once_with(
            self.session, self.application
        )

    async def test_evaluated_sub_status_is_left_alone(self):
        # Mutation check: delete the `== "scheduled"` guard in the service
        # and THIS test must go red. Without the guard, tidying up a
        # finished interview's calendar entry would erase the evaluation
        # progress.
        self.application.sub_status = "evaluated"
        await self.service.cancel(self.session, self._ctx(), APPLICATION_ID)
        self.assertEqual(self.application.sub_status, "evaluated")
        self.application_repo.update.assert_not_awaited()

    async def test_a_started_interview_waits_for_the_evaluation(self):
        self.existing.start_at = NOW
        self.application.sub_status = "scheduled"
        for evaluation in (None, SimpleNamespace(is_confirmed=False)):
            with self.subTest(evaluation=evaluation):
                self.evaluation_repo.get.return_value = evaluation
                with self.assertRaisesRegex(ValueError, "already started"):
                    await self.service.cancel(self.session, self._ctx(), APPLICATION_ID)
        # The current interviewer's own row: an earlier interviewer's
        # submitted one must not open the cancel.
        self.evaluation_repo.get.assert_awaited_with(
            self.session, APPLICATION_ID, ApplicationStage.BEHAVIORAL, 1, ASSIGNEE_ID
        )
        self.meeting_svc.cancel.assert_not_awaited()
        self.interview_repo.delete.assert_not_awaited()
        self.assertEqual(self.application.sub_status, "scheduled")

    async def test_a_started_interview_can_be_cancelled_once_evaluated(self):
        self.existing.start_at = NOW
        self.evaluation_repo.get.return_value = SimpleNamespace(is_confirmed=True)
        await self.service.cancel(self.session, self._ctx(), APPLICATION_ID)
        self.interview_repo.delete.assert_awaited_once_with(self.session, self.existing)

    async def test_no_booking_yet_is_rejected(self):
        self.interview_repo.get = AsyncMock(return_value=None)
        with self.assertRaises(ValueError):
            await self.service.cancel(self.session, self._ctx(), APPLICATION_ID)
        self.meeting_svc.cancel.assert_not_awaited()

    async def test_requests_owner_only_access_not_assignee_or_read_all(self):
        # Same access-flag guard as schedule's/update's: cancelling a
        # meeting is an owner decision, not something a mere assignee or a
        # read.all holder may do.
        ctx = self._ctx(user_id=OWNER_ID)
        await self.service.cancel(self.session, ctx, APPLICATION_ID)
        self.application_access.load_owned_application.assert_awaited_once_with(
            self.session, ctx, APPLICATION_ID, for_update=True
        )


# -- cancel_for_round: the ghost-meeting cleanup BoardService drives --


class CancelForRoundTest(_BaseTest):
    """The variant an advance/round-advance/reject calls mid-transaction.

    Differs from ``cancel`` on four points, each with its own test below: it
    takes the stage+round explicitly (the caller has already moved on), never
    checks ownership (the caller row-locked and gated first), never commits
    (it runs inside the caller's transaction), and never touches sub_status
    (the caller overwrites it straight after).
    """

    # Far from any real "now" in both directions, so these tests never turn
    # into time bombs the way a fixture dated days from today would.
    FUTURE = datetime(2099, 8, 5, 21, 0, tzinfo=timezone.utc)
    PAST = datetime(2000, 8, 5, 21, 0, tzinfo=timezone.utc)

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.existing = self._interview_row(
            start_at=self.FUTURE,
            end_at=self.FUTURE.replace(minute=45),
        )
        self.interview_repo.get = AsyncMock(return_value=self.existing)

    async def _cancel_for_round(self, via="stage_changed"):
        return await self.service.cancel_for_round(
            self.session,
            APPLICATION_ID,
            ApplicationStage.BEHAVIORAL,
            1,
            OWNER_ID,
            via=via,
        )

    async def test_deletes_the_calendar_event_and_the_row(self):
        cancelled = await self._cancel_for_round()

        self.assertTrue(cancelled)
        self.meeting_svc.cancel.assert_awaited_once_with(
            ["evt-1"], calendar_id="cal-interview"
        )
        self.interview_repo.delete.assert_awaited_once_with(self.session, self.existing)

    async def test_looks_up_the_round_it_was_handed_not_the_current_one(self):
        # The caller has already moved the application on (behavioral round 2
        # -> tech round 1 by the time this runs), so the row to clean up can
        # only be found by the explicit stage+round argument.
        self.application.stage = ApplicationStage.TECH
        self.application.current_round = 1
        await self.service.cancel_for_round(
            self.session,
            APPLICATION_ID,
            ApplicationStage.BEHAVIORAL,
            2,
            OWNER_ID,
            via="stage_changed",
        )
        self.interview_repo.get.assert_awaited_once_with(
            self.session, APPLICATION_ID, ApplicationStage.BEHAVIORAL, 2
        )

    async def test_writes_an_interview_cancelled_activity_naming_its_source(self):
        await self._cancel_for_round(via="round_advanced")

        _args, kwargs = self.record_event.call_args
        self.assertEqual(kwargs["event_type"], "recruiting.interview_cancelled")
        self.assertEqual(
            kwargs["details"],
            {
                "stage": "behavioral",
                "round": 1,
                "assigneeId": ASSIGNEE_ID,
                "startAt": "2099-08-05T21:00:00+00:00",
                "endAt": "2099-08-05T21:45:00+00:00",
                "googleEventId": "evt-1",
                # No zone: a cancel types no wall clock, and the timeline
                # renders these instants in the reader's own zone.
                "via": "round_advanced",
            },
        )

    async def test_the_actor_is_the_caller_not_the_scheduler(self):
        await self.service.cancel_for_round(
            self.session,
            APPLICATION_ID,
            ApplicationStage.BEHAVIORAL,
            1,
            77,
            via="rejected",
        )
        _args, kwargs = self.record_event.call_args
        self.assertEqual(kwargs["actor_id"], 77)

    async def test_a_past_meeting_is_left_alone(self):
        # A finished interview is history, not a ghost: deleting its event
        # mails every attendee a cancellation for something that already
        # happened. Mutation check: drop the start_at > now guard and this
        # goes red.
        self.interview_repo.get = AsyncMock(
            return_value=self._interview_row(start_at=self.PAST, end_at=self.PAST)
        )

        cancelled = await self._cancel_for_round()

        self.assertFalse(cancelled)
        self.meeting_svc.cancel.assert_not_awaited()
        self.interview_repo.delete.assert_not_awaited()
        self.record_event.assert_not_awaited()

    async def test_no_meeting_booked_is_a_silent_no_op(self):
        self.interview_repo.get = AsyncMock(return_value=None)

        cancelled = await self._cancel_for_round()

        self.assertFalse(cancelled)
        self.meeting_svc.cancel.assert_not_awaited()
        self.interview_repo.delete.assert_not_awaited()
        self.record_event.assert_not_awaited()

    async def test_never_commits(self):
        # It runs inside change_stage/set_round's transaction; committing here
        # would split one decision into two.
        await self._cancel_for_round()
        self.session.commit.assert_not_awaited()

    async def test_never_touches_sub_status(self):
        # Unlike cancel(), which reverts "scheduled" -> "scheduling": the
        # caller overwrites sub_status ("pending", or None on a terminal
        # target) immediately after, so writing it here would be a wasted
        # write that could also contradict the caller.
        self.application.sub_status = "scheduled"
        await self._cancel_for_round()
        self.assertEqual(self.application.sub_status, "scheduled")
        self.application_repo.update.assert_not_awaited()

    async def test_does_no_ownership_check(self):
        # The caller row-locked the application and checked ownership before
        # calling; a second load here would be a redundant query and would
        # need a UserContextDto this method deliberately does not take.
        await self._cancel_for_round()
        self.application_access.load_owned_application.assert_not_awaited()

    async def test_a_failed_calendar_delete_still_removes_the_row(self):
        # Same end-state-wins policy as cancel(): Google refusing the delete
        # must not block the stage change that asked for it.
        self.meeting_svc.cancel = AsyncMock(return_value=([], ["evt-1"]))

        cancelled = await self._cancel_for_round()

        self.assertTrue(cancelled)
        self.interview_repo.delete.assert_awaited_once_with(self.session, self.existing)
        self.logger.warning.assert_called_once()

    async def test_the_assignee_comes_from_the_rounds_assignment_row(self):
        self.assignment_repo.get = AsyncMock(return_value=None)
        await self._cancel_for_round()
        _args, kwargs = self.record_event.call_args
        self.assertIsNone(kwargs["details"]["assigneeId"])


class ReleaseForRoundTest(_BaseTest):
    """The database half of ``cancel_for_round``: the row and its activity
    entry go inside the caller's transaction, and the Calendar event id comes
    back for the caller to delete once that transaction commits."""

    FUTURE = CancelForRoundTest.FUTURE
    PAST = CancelForRoundTest.PAST

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.existing = self._interview_row(
            start_at=self.FUTURE,
            end_at=self.FUTURE.replace(minute=45),
        )
        self.interview_repo.get = AsyncMock(return_value=self.existing)

    async def _release(self):
        return await self.service.release_for_round(
            self.session,
            APPLICATION_ID,
            ApplicationStage.BEHAVIORAL,
            1,
            OWNER_ID,
            via="stage_changed",
        )

    async def test_removes_the_row_and_hands_back_the_event_id(self):
        event_id = await self._release()

        self.assertEqual(event_id, "evt-1")
        self.interview_repo.delete.assert_awaited_once_with(self.session, self.existing)
        _args, kwargs = self.record_event.call_args
        self.assertEqual(kwargs["details"]["via"], "stage_changed")
        self.session.commit.assert_not_awaited()

    async def test_never_touches_the_calendar(self):
        await self._release()
        self.meeting_svc.cancel.assert_not_awaited()

    async def test_a_past_or_missing_meeting_releases_nothing(self):
        for row in (
            self._interview_row(start_at=self.PAST, end_at=self.PAST),
            None,
        ):
            self.interview_repo.get = AsyncMock(return_value=row)
            self.assertIsNone(await self._release())
        self.interview_repo.delete.assert_not_awaited()
        self.record_event.assert_not_awaited()


class DeleteCalendarEventsTest(_BaseTest):
    """Runs after the caller committed, so nothing it hits may propagate: the
    decision already stands."""

    async def test_deletes_the_events_on_the_interview_calendar(self):
        await self.service.delete_calendar_events(["evt-1", "evt-2"])
        self.meeting_svc.cancel.assert_awaited_once_with(
            ["evt-1", "evt-2"], calendar_id="cal-interview"
        )

    async def test_a_refused_delete_is_logged_not_raised(self):
        self.meeting_svc.cancel = AsyncMock(return_value=([], ["evt-1"]))
        await self.service.delete_calendar_events(["evt-1"])
        self.logger.warning.assert_called_once()

    async def test_an_exception_is_logged_not_raised(self):
        self.meeting_svc.cancel = AsyncMock(side_effect=RuntimeError("google down"))
        await self.service.delete_calendar_events(["evt-1"])
        self.logger.exception.assert_called_once()

    async def test_no_events_never_calls_the_calendar(self):
        await self.service.delete_calendar_events([])
        self.meeting_svc.cancel.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
