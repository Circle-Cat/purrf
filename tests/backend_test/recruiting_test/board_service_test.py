import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, create_autospec, patch

from backend.communication.person_email_service import PersonAddress
from backend.recruiting.application_access import ApplicationAccess
from backend.recruiting.board_service import (
    SEARCH_RESULT_LIMIT,
    TERMINAL_STAGES,
    BoardService,
)
from backend.recruiting.interview_scheduling_service import InterviewSchedulingService
from backend.mentorship.mentorship_admission_service import (
    MentorshipAdmissionService,
)
from backend.repository.notification_repository import NotificationRepository
from backend.recruiting.recruiting_mapper import RecruitingMapper
from backend.dto.board_dto import (
    REJECT_REASONS,
    CommentCreateDto,
    ReassignDto,
    RoundChangeDto,
    StageChangeDto,
    SubStatusChangeDto,
)
from backend.dto.user_context_dto import UserContextDto
from backend.common.communication_enums import ContextType
from backend.common.permissions import Permission
from backend.dto.email_dto import (
    EmailConversationDto,
    EmailSendRequestDto,
)
from backend.entity.application_assignment_entity import ApplicationAssignmentEntity
from backend.entity.application_entity import ApplicationEntity
from backend.entity.application_submission_entity import ApplicationSubmissionEntity
from backend.entity.evaluation_entity import EvaluationEntity
from backend.entity.job_entity import JobEntity
from backend.entity.users_entity import UsersEntity
from backend.common.recruiting_enums import (
    ApplicationStage,
    JobKind,
    JobStatus,
)
from backend.repository.application_assignment_repository import (
    ApplicationAssignmentRepository,
)
from backend.repository.application_interview_repository import (
    ApplicationInterviewRepository,
)
from backend.repository.application_comment_repository import (
    ApplicationCommentRepository,
)
from backend.repository.application_comment_mention_repository import (
    ApplicationCommentMentionRepository,
)
from backend.repository.evaluation_repository import EvaluationRepository


class TestBoardService(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.job_repo = MagicMock()
        self.app_repo = MagicMock()
        self.sub_repo = MagicMock()
        # Default: nobody typed a name, so a nameless applicant reads
        # "User <id>" unless a test seeds what they typed.
        self.sub_repo.get_latest_personal_by_user_ids = AsyncMock(return_value={})
        self.users_repo = MagicMock()
        self.users_repo.get_all_by_ids = AsyncMock(return_value=[])
        # Nobody in these fixtures is deactivated or blocked, so the default
        # is the identity. The tests that care override it.
        self.users_repo.filter_reachable_ids = AsyncMock(
            side_effect=lambda session, user_ids: set(user_ids)
        )
        self.resume_storage = MagicMock()
        # autospec (not a bare MagicMock) so a caller/repo signature drift
        # (e.g. a new required param) fails the test instead of silently
        # accepting any arity.
        self.assignment_repo = create_autospec(
            ApplicationAssignmentRepository, instance=True
        )
        self.assignment_repo.list_by_application_ids.return_value = []
        # Default: no prior assignment on the current stage+round, so
        # reassign's "fromAssigneeId" activity-log detail defaults to None
        # unless a test seeds an existing assignment via .get.return_value.
        self.assignment_repo.get.return_value = None
        self.user_permissions_repo = MagicMock()
        self.event_repo = MagicMock()
        # Default: no event/comment rows, so get_other_applications'
        # embedded-history fetches map to empty lists unless a test seeds rows.
        self.event_repo.list_by_subject = AsyncMock(return_value=[])
        self.comment_repo = create_autospec(ApplicationCommentRepository, instance=True)
        self.comment_repo.list_by_application.return_value = []
        self.comment_mention_repo = create_autospec(
            ApplicationCommentMentionRepository, instance=True
        )
        self.comment_mention_repo.get_by_comment_ids.return_value = []
        self.evaluation_repo = create_autospec(EvaluationRepository, instance=True)
        self.evaluation_repo.list_by_application.return_value = []
        self.interview_repo = create_autospec(
            ApplicationInterviewRepository, instance=True
        )
        # Default: no meeting booked, so get_application_detail's `interview`
        # field defaults to None unless a test seeds a row, and blacklist's
        # cancel sweep finds nothing to cancel.
        self.interview_repo.get.return_value = None
        self.interview_repo.list_by_application_ids.return_value = []
        self.session = AsyncMock()

        async def _record(session, **kwargs):
            self.call_order.append("record")
            return None

        recorder = patch(
            "backend.recruiting.board_service.record_event",
            new_callable=AsyncMock,
            side_effect=_record,
        )
        self.record_event = recorder.start()
        self.addCleanup(recorder.stop)
        # Applicant emails come from user_emails, not the legacy column.
        self.user_emails_repo = MagicMock()
        self.user_emails_repo.get_contact_emails_by_user_ids = AsyncMock(
            return_value={}
        )
        self.user_emails_repo.get_contact_email = AsyncMock(return_value=None)
        # Stands in for PersonEmailService.
        self.email_svc = MagicMock()
        self.email_svc.default_sender_address = "recruiting@circlecat.org"
        self.email_svc.person_email_addresses = AsyncMock(return_value=[])
        self.email_svc.conversation = AsyncMock(
            side_effect=lambda session, policy: EmailConversationDto(
                threads=[],
                can_send=policy.can_send,
                default_to=policy.default_to,
                recipient_options=list(policy.recipient_options),
            )
        )
        self.email_svc.send_new = AsyncMock(
            return_value=SimpleNamespace(
                thread_id=10, subject="Hi", to_addresses="cand@example.com"
            )
        )
        self.email_svc.reply = AsyncMock(
            return_value=SimpleNamespace(
                thread_id=55, subject="Re: Hi", to_addresses="Cand <cand@example.com>"
            )
        )
        self.email_svc.read_attachment = AsyncMock(return_value=(b"%PDF", "cv.pdf"))
        # Real ApplicationAccess wired to the SAME test doubles BoardService
        # itself uses, so delegated `_load_owned_application`/
        # `_validate_interview_assignee` calls are indistinguishable from the
        # old inline bodies -- every existing assertion against
        # app_repo/job_repo/assignment_repo/user_permissions_repo keeps working.
        self.application_access = ApplicationAccess(
            self.app_repo,
            self.job_repo,
            self.assignment_repo,
            self.user_permissions_repo,
        )
        # The interview collaborator board_service delegates the "cancel the
        # meeting on the round being left" action to. autospec so a signature
        # drift on release_for_round fails the test instead of silently
        # accepting any arity. Default "evt-1" = "there was a future meeting,
        # its row is gone and its event awaits deletion"; the flag-off tests
        # assert it is never awaited.
        self.interview_svc = create_autospec(InterviewSchedulingService, instance=True)
        self.interview_svc.release_for_round.return_value = "evt-1"
        # autospec so a signature drift on on_admitted fails the test
        # instead of silently accepting any arity.
        self.mentorship_admission_svc = create_autospec(
            MentorshipAdmissionService, instance=True
        )
        self.notification_repo = self._notification_repository_double()
        self.approvals = MagicMock()
        self.approvals.get_pending_for_target = AsyncMock(return_value=None)
        self.service = BoardService(
            self.job_repo,
            self.app_repo,
            self.sub_repo,
            self.users_repo,
            RecruitingMapper(),
            self.resume_storage,
            self.assignment_repo,
            self.user_permissions_repo,
            self.event_repo,
            self.comment_repo,
            self.comment_mention_repo,
            self.evaluation_repo,
            self.notification_repo,
            self.user_emails_repo,
            self.email_svc,
            self.interview_repo,
            self.application_access,
            self.interview_svc,
            self.mentorship_admission_svc,
            self.approvals,
        )
        # Default persistence mocks: echo the entity back, like SQLAlchemy's
        # merge-and-flush does when nothing else stubs them out.
        self.app_repo.update = AsyncMock(side_effect=lambda session, entity: entity)
        # Default: candidate has no other applications, so blacklist's
        # close-out-the-rest loop is a no-op unless a test seeds siblings.
        self.app_repo.list_by_user = AsyncMock(return_value=[])
        # Default: no terminal-stage rows, so get_board's terminal-stage
        # loop is a no-op (both stages skipped) unless a test seeds pages.
        self.app_repo.list_by_job_and_stage = AsyncMock(return_value=[])
        self.app_repo.count_latest_by_job_and_stage = AsyncMock(return_value=0)

    def _notification_repository_double(self):
        """A notification repository whose writes are observable and ordered.

        `self.call_order` records the write and the commit so a test can
        assert the row lands *inside* the transaction. Asserting only "it was
        awaited" would pass even if the row were written after the commit,
        which would let a rollback drop the notification while the event it
        announces survived.
        """
        self.call_order = []
        repository = create_autospec(NotificationRepository, instance=True)
        self.session.commit = AsyncMock(
            side_effect=lambda: self.call_order.append("commit")
        )
        return repository

    def _job(
        self,
        job_id=1,
        owner_ids=(2,),
        stages=("recruiter_screening", "tech"),
        rounds=None,
        default_assignees=None,
        kind=JobKind.ACTIVITY,
    ):
        job = JobEntity(
            kind=kind,
            title=f"Job {job_id}",
            status=JobStatus.PUBLISHED,
        )
        job.job_id = job_id
        job.form_schema = {"questions": [{"id": "q1"}]}
        rounds = rounds or {}
        default_assignees = default_assignees or {}
        job.pipeline_config = {
            "ownerIds": list(owner_ids),
            "stages": [
                {
                    "stage": s,
                    "rounds": rounds.get(s, 1),
                    **(
                        {"defaultAssigneeId": default_assignees[s]}
                        if s in default_assignees
                        else {}
                    ),
                }
                for s in stages
            ],
        }
        return job

    def _user(self, user_id=2, first="A", last="B", email="a@b.com", preferred=None):
        u = UsersEntity(first_name=first, last_name=last, preferred_name=preferred)
        u.user_id = user_id
        return u

    def _application(
        self,
        application_id=10,
        job_id=1,
        user_id=3,
        stage=ApplicationStage.RECRUITER_SCREENING,
    ):
        app = ApplicationEntity(
            job_id=job_id,
            user_id=user_id,
            stage=stage,
            sub_status="pending",
            current_round=1,
        )
        app.application_id = application_id
        return app

    def _ctx(self, user_id=2, permissions=None):
        return UserContextDto(
            sub="s",
            primary_email="owner@b.com",
            user_id=user_id,
            permissions=frozenset(permissions or []),
        )

    def _email_dto(
        self,
        to=("cand@example.com",),
        subject="Hi",
        body="<p>x</p>",
        thread_id=None,
        last_seen_message_id=None,
    ):
        return EmailSendRequestDto(
            to=list(to),
            subject=subject,
            body=body,
            thread_id=thread_id,
            last_seen_message_id=last_seen_message_id,
        )

    def _caller(self, user_id=3):
        """A UserContextDto for the recruiter making the call."""
        return self._ctx(user_id=user_id)

    def _setup_owned_application(
        self, application_id=7, job_id=100, user_id=5, owner=2
    ):
        app = self._application(
            application_id=application_id, job_id=job_id, user_id=user_id
        )
        self.app_repo.get_by_id = AsyncMock(return_value=app)
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=self._job(job_id=job_id, owner_ids=(owner,))
        )
        return app

    # -- application email: send --

    async def test_send_application_email_sends_a_new_email_as_the_owner(self):
        self._setup_owned_application(application_id=7, user_id=5, owner=2)
        self.user_emails_repo.get_contact_email = AsyncMock(return_value="c@x.com")
        self.email_svc.person_email_addresses.return_value = [
            PersonAddress(address="c@x.com", is_primary=True)
        ]

        result = await self.service.send_application_email(
            self.session, self._ctx(user_id=2), 7, self._email_dto(to=["c@x.com"])
        )

        policy = self.email_svc.send_new.call_args.args[1]
        self.assertEqual(
            (policy.user_id, policy.context_type, policy.context_id),
            (5, ContextType.APPLICATION, 7),
        )
        self.assertEqual([o.address for o in policy.recipient_options], ["c@x.com"])
        self.assertEqual(
            self.email_svc.send_new.call_args.kwargs,
            {
                "sender_user_id": 2,
                "to": ["c@x.com"],
                "subject": "Hi",
                "body": "<p>x</p>",
            },
        )
        self.email_svc.reply.assert_not_awaited()
        self.assertEqual(self.call_order, ["record", "commit"])
        self.assertIsInstance(result, EmailConversationDto)
        self.assertTrue(result.can_send)

    async def test_send_application_email_rejects_non_owner(self):
        self._setup_owned_application(owner=2)
        with self.assertRaises(ValueError):
            await self.service.send_application_email(
                self.session, self._ctx(user_id=99), 7, self._email_dto()
            )
        self.email_svc.send_new.assert_not_awaited()

    async def test_send_application_email_missing_application(self):
        self.app_repo.get_by_id = AsyncMock(return_value=None)
        with self.assertRaises(ValueError):
            await self.service.send_application_email(
                self.session, self._ctx(user_id=2), 7, self._email_dto()
            )
        self.email_svc.send_new.assert_not_awaited()

    async def test_a_reply_goes_through_the_thread_and_ignores_to(self):
        self._setup_owned_application(owner=2)

        await self.service.send_application_email(
            self.session,
            self._ctx(user_id=2),
            7,
            self._email_dto(
                to=["someone@else.com"], thread_id=55, last_seen_message_id=12
            ),
        )

        self.assertEqual(
            self.email_svc.reply.call_args.kwargs,
            {
                "sender_user_id": 2,
                "thread_id": 55,
                "body": "<p>x</p>",
                "last_seen_message_id": 12,
            },
        )
        self.email_svc.send_new.assert_not_awaited()

    async def test_a_reply_without_the_last_seen_message_is_refused(self):
        self._setup_owned_application(owner=2)

        with self.assertRaises(ValueError):
            await self.service.send_application_email(
                self.session, self._ctx(user_id=2), 7, self._email_dto(thread_id=55)
            )

        self.email_svc.reply.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_a_failed_send_records_and_commits_nothing(self):
        self._setup_owned_application(owner=2)
        self.email_svc.send_new.side_effect = ValueError(
            "'x@y.com' is not an address this person can be written to at"
        )

        with self.assertRaises(ValueError):
            await self.service.send_application_email(
                self.session, self._ctx(user_id=2), 7, self._email_dto(to=["x@y.com"])
            )

        self.record_event.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    # -- application email: templates --

    def _users_by_id(self, rows):
        """Mock the user lookup per id, so candidate and sender differ.

        The service looks up two people now — the candidate it is writing to and
        the sender whose name goes in the signature — through the same
        repository method, so a single ``return_value`` would let the sender
        silently inherit the candidate's name.
        """

        async def lookup(_session, user_id):
            return rows.get(user_id)

        self.users_repo.get_user_by_user_id = AsyncMock(side_effect=lookup)

    def _sender_ctx(self, user_id=2, first_name=None, last_name=None):
        return UserContextDto(
            sub="s",
            primary_email="owner@b.com",
            user_id=user_id,
            first_name=first_name,
            last_name=last_name,
        )

    async def test_list_application_email_templates_renders_for_the_application(self):
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({
            7: SimpleNamespace(first_name="Ana", last_name="Lopez"),
            2: SimpleNamespace(first_name="Jane", last_name="Smith"),
        })
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Software Engineer Intern (Summer 2026)")
        )
        current_user = self._sender_ctx()

        result = await self.service.list_application_email_templates(
            self.session, current_user, 42
        )

        self.assertEqual(len(result.templates), 9)
        rejection = next(t for t in result.templates if t.key == "rejection")
        self.assertEqual(rejection.subject, "Your Application to Circle Cat")
        self.assertIn("Dear Ana,", rejection.body_html)
        self.assertIn("Software Engineer Intern (Summer 2026)", rejection.body_html)
        self.assertIn("Jane Smith", rejection.body_html)
        self.service._require_application_owner.assert_awaited_once_with(
            self.session, current_user, 42, allow_read_all=False
        )

    async def test_list_application_email_templates_returns_the_signature(self):
        # The composer prefills this into an empty body: a message written from
        # scratch, or any reply, would otherwise go out unsigned.
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({
            7: SimpleNamespace(first_name="Ana", last_name="Lopez"),
            2: SimpleNamespace(first_name="Jane", last_name="Smith"),
        })
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Mentor")
        )

        result = await self.service.list_application_email_templates(
            self.session, self._sender_ctx(), 42
        )

        self.assertIn("<strong>Jane Smith</strong>", result.signature_html)
        self.assertNotIn("Ana", result.signature_html)
        for template in result.templates:
            with self.subTest(key=template.key):
                self.assertTrue(template.body_html.endswith(result.signature_html))

    async def test_sender_name_comes_from_the_database_not_the_token(self):
        # first_name/last_name on the context come from the Cloudflare Access
        # JWT, which only carries them when the IdP asserts them. The users row
        # is the authority.
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({
            7: SimpleNamespace(first_name="Ana", last_name="Lopez"),
            2: SimpleNamespace(first_name="Ada", last_name="Lovelace"),
        })
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Mentor")
        )

        result = await self.service.list_application_email_templates(
            self.session,
            self._sender_ctx(first_name="Stale", last_name="Claim"),
            42,
        )

        self.assertIn("<strong>Ada Lovelace</strong>", result.signature_html)
        self.assertNotIn("Stale Claim", result.signature_html)

    async def test_sender_name_falls_back_to_the_token_claims(self):
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({
            7: SimpleNamespace(first_name="Ana", last_name="Lopez"),
            2: SimpleNamespace(first_name="", last_name=""),
        })
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Mentor")
        )

        result = await self.service.list_application_email_templates(
            self.session,
            self._sender_ctx(first_name="Jane", last_name="Smith"),
            42,
        )

        self.assertIn("<strong>Jane Smith</strong>", result.signature_html)

    async def test_sender_name_renders_a_marker_when_nobody_knows_it(self):
        # Signing in with a one-time code carries no given_name/family_name, so
        # an advancer who never filled a profile has no name anywhere. Rendering
        # an empty bold line put a blank gap above "Circle Cat Inc."; a
        # bracket marker is caught by the composer's
        # unfilled-marker warning instead, so the sender is told to fix it.
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({
            7: SimpleNamespace(first_name="Ana", last_name="Lopez"),
            2: SimpleNamespace(first_name="", last_name=None),
        })
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Mentor")
        )

        result = await self.service.list_application_email_templates(
            self.session, self._sender_ctx(), 42
        )

        self.assertIn("<strong>[YOUR NAME]</strong>", result.signature_html)

    async def test_sender_name_marker_when_the_sender_row_is_missing(self):
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({7: SimpleNamespace(first_name="Ana", last_name="Lopez")})
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Mentor")
        )

        result = await self.service.list_application_email_templates(
            self.session, self._sender_ctx(user_id=None), 42
        )

        self.assertIn("<strong>[YOUR NAME]</strong>", result.signature_html)

    async def test_list_application_email_templates_is_owner_only(self):
        self.service._require_application_owner = AsyncMock(
            side_effect=ValueError("not an owner")
        )
        with self.assertRaises(ValueError):
            await self.service.list_application_email_templates(
                self.session, self._sender_ctx(), 42
            )

    async def test_list_application_email_templates_tolerates_blank_first_name(self):
        application = SimpleNamespace(application_id=42, user_id=7, job_id=3)
        self.service._require_application_owner = AsyncMock(return_value=application)
        self._users_by_id({
            7: SimpleNamespace(first_name="", last_name=""),
            2: SimpleNamespace(first_name="Jane", last_name="Smith"),
        })
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=SimpleNamespace(title="Mentor")
        )

        result = await self.service.list_application_email_templates(
            self.session, self._sender_ctx(), 42
        )

        rejection = next(t for t in result.templates if t.key == "rejection")
        self.assertIn("Dear ,", rejection.body_html)

    # -- application email: get --

    async def test_get_application_conversation_lets_an_advancing_owner_compose(self):
        self._setup_owned_application(user_id=5, owner=2)
        self.user_emails_repo.get_contact_email = AsyncMock(return_value="c@x.com")
        self.email_svc.person_email_addresses.return_value = [
            PersonAddress(address="c@x.com", is_primary=True)
        ]

        result = await self.service.get_application_conversation(
            self.session,
            self._ctx(
                user_id=2, permissions=[Permission.RECRUITING_APPLICATION_ADVANCE]
            ),
            7,
        )

        self.assertTrue(result.can_send)
        self.assertEqual(result.default_to, "c@x.com")
        self.session.commit.assert_not_awaited()

    async def test_an_owner_without_the_advance_permission_reads_only(self):
        self._setup_owned_application(owner=2)

        result = await self.service.get_application_conversation(
            self.session, self._ctx(user_id=2), 7
        )

        self.assertFalse(result.can_send)
        self.assertIsNone(result.default_to)
        self.user_emails_repo.get_contact_email.assert_not_awaited()

    async def test_get_application_conversation_allows_read_all_non_owner(self):
        self._setup_owned_application(owner=2)
        ctx = self._ctx(
            user_id=99,
            permissions=[
                Permission.RECRUITING_APPLICATION_READ_ALL,
                Permission.RECRUITING_APPLICATION_ADVANCE,
            ],
        )

        result = await self.service.get_application_conversation(self.session, ctx, 7)

        self.assertIsInstance(result, EmailConversationDto)
        self.assertFalse(result.can_send)

    async def test_conversation_read_allows_owner_of_another_posting_of_the_candidate(
        self,
    ):
        """The cross-posting history rows read mail through this endpoint,
        so an owner of ANY posting the candidate applied to can read it."""
        app = self._setup_owned_application(application_id=7, user_id=5, owner=2)
        sibling_app = self._application(application_id=8, job_id=200, user_id=5)
        self.app_repo.list_by_user = AsyncMock(
            return_value=[
                (app, self._job(job_id=100, owner_ids=(2,))),
                (sibling_app, self._job(job_id=200, owner_ids=(42,))),
            ]
        )

        result = await self.service.get_application_conversation(
            self.session, self._ctx(user_id=42), 7
        )

        self.assertIsInstance(result, EmailConversationDto)
        self.assertIsNone(result.default_to)
        policy = self.email_svc.conversation.call_args.args[1]
        self.assertEqual((policy.user_id, policy.context_id), (5, 7))
        self.user_emails_repo.get_contact_email.assert_not_awaited()

    async def test_conversation_read_forbids_a_caller_with_no_standing_anywhere(self):
        app = self._setup_owned_application(application_id=7, user_id=5, owner=2)
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(app, self._job(job_id=100, owner_ids=(2,)))]
        )

        with self.assertRaises(ValueError):
            await self.service.get_application_conversation(
                self.session, self._ctx(user_id=42), 7
            )
        self.email_svc.conversation.assert_not_awaited()

    async def test_an_attachment_is_read_with_the_tab_gate_and_the_application(self):
        self._setup_owned_application(application_id=7, user_id=5, owner=2)

        content = await self.service.get_application_email_attachment(
            self.session, self._ctx(user_id=2), 7, 31, 0
        )

        self.assertEqual(content, (b"%PDF", "cv.pdf"))
        policy, message_id, index = self.email_svc.read_attachment.call_args.args[1:]
        self.assertEqual(
            (policy.user_id, policy.context_type, policy.context_id, message_id, index),
            (5, ContextType.APPLICATION, 7, 31, 0),
        )
        self.assertFalse(policy.can_send)

    async def test_an_attachment_needs_standing_on_the_candidate(self):
        app = self._setup_owned_application(application_id=7, user_id=5, owner=2)
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(app, self._job(job_id=100, owner_ids=(2,)))]
        )

        with self.assertRaises(ValueError):
            await self.service.get_application_email_attachment(
                self.session, self._ctx(user_id=42), 7, 31, 0
            )

        self.email_svc.read_attachment.assert_not_awaited()

    async def test_send_application_email_write_forbids_read_all_non_owner(self):
        self._setup_owned_application(owner=2)
        ctx = self._ctx(
            user_id=99, permissions=[Permission.RECRUITING_APPLICATION_READ_ALL]
        )
        with self.assertRaises(ValueError):
            await self.service.send_application_email(
                self.session, ctx, 7, self._email_dto()
            )
        self.email_svc.send_new.assert_not_awaited()

    # -- application email: timeline events --

    async def test_send_application_email_logs_email_sent_activity(self):
        self._setup_owned_application(application_id=7, user_id=5, owner=2)

        await self.service.send_application_email(
            self.session,
            self._ctx(user_id=2),
            7,
            self._email_dto(thread_id=55, last_seen_message_id=12),
        )

        self.record_event.assert_awaited_once()
        kwargs = self.record_event.await_args.kwargs
        self.assertEqual(kwargs["subject_id"], 7)
        self.assertEqual(kwargs["actor_id"], 2)
        self.assertEqual(kwargs["event_type"], "recruiting.email_sent")
        self.assertEqual(
            kwargs["details"],
            {
                "subject": "Re: Hi",
                "to": ["cand@example.com"],
                "threadId": 55,
                "direction": "outbound",
            },
        )

    def _assignment(self, application_id, stage, round, assignee_id, assigned_by=2):
        return ApplicationAssignmentEntity(
            application_id=application_id,
            stage=stage,
            round=round,
            assignee_id=assignee_id,
            assigned_by=assigned_by,
        )

    def _submission(self, application_id=10):
        return ApplicationSubmissionEntity(
            application_id=application_id,
            version=1,
            submission={"answers": {}},
        )

    # -- list_my_jobs --

    async def test_list_my_jobs_returns_only_owned_jobs(self):
        job_a = self._job(job_id=1, owner_ids=(2,))
        job_b = self._job(job_id=2, owner_ids=(9,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a, job_b])

        result = await self.service.list_my_jobs(self.session, self._ctx(user_id=2))

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, 1)
        self.assertEqual(
            [(s.stage, s.rounds) for s in result[0].stages],
            [("recruiter_screening", 1), ("tech", 1)],
        )

    async def test_list_my_jobs_reports_configured_rounds_per_stage(self):
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("recruiter_screening", "tech"),
            rounds={"tech": 3},
        )
        self.job_repo.list_all = AsyncMock(return_value=[job])

        result = await self.service.list_my_jobs(self.session, self._ctx(user_id=2))

        self.assertEqual(
            [(s.stage, s.rounds) for s in result[0].stages],
            [("recruiter_screening", 1), ("tech", 3)],
        )

    async def test_list_my_jobs_empty_when_not_owner_of_any(self):
        job_a = self._job(job_id=1, owner_ids=(9,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a])

        result = await self.service.list_my_jobs(self.session, self._ctx(user_id=2))

        self.assertEqual(result, [])

    async def test_list_my_jobs_returns_all_jobs_for_read_all_holder(self):
        job_a = self._job(job_id=1, owner_ids=(9,))
        job_b = self._job(job_id=2, owner_ids=(8,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a, job_b])
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.list_my_jobs(self.session, ctx)

        self.assertEqual({j.id for j in result}, {1, 2})

    # -- search_applicants --

    def _hit_row(self, application_id=10, job_id=1, user_id=5, created=None):
        """One (application, user) pair as the repository would return it."""
        application = ApplicationEntity(
            job_id=job_id, user_id=user_id, stage=ApplicationStage.APPLIED
        )
        application.application_id = application_id
        application.current_round = 1
        application.created_datetime = created or datetime(
            2026, 1, 1, tzinfo=timezone.utc
        )
        user = UsersEntity(first_name="Zhang", last_name="Wei")
        user.user_id = user_id
        return (application, user)

    async def test_search_applicants_rejects_a_job_outside_the_visible_set(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(9,))]
        )

        with self.assertRaises(ValueError):
            await self.service.search_applicants(
                self.session, self._ctx(user_id=2), "zhang", job_id=1
            )

        self.app_repo.search_latest_by_jobs.assert_not_called()

    async def test_search_applicants_scopes_to_one_job_when_given(self):
        job_a = self._job(job_id=1, owner_ids=(2,))
        job_b = self._job(job_id=2, owner_ids=(2,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a, job_b])
        self.app_repo.search_latest_by_jobs = AsyncMock(return_value=[])

        await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", job_id=1
        )

        self.assertEqual(self.app_repo.search_latest_by_jobs.await_args.args[1], [1])

    async def test_search_applicants_spans_the_whole_visible_set_without_a_job_id(self):
        job_a = self._job(job_id=1, owner_ids=(2,))
        job_b = self._job(job_id=2, owner_ids=(2,))
        job_c = self._job(job_id=3, owner_ids=(9,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a, job_b, job_c])
        self.app_repo.search_latest_by_jobs = AsyncMock(return_value=[])

        await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", job_id=None
        )

        self.assertEqual(self.app_repo.search_latest_by_jobs.await_args.args[1], [1, 2])

    async def test_search_applicants_returns_nothing_when_no_jobs_are_visible(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(9,))]
        )
        self.app_repo.search_latest_by_jobs = AsyncMock(return_value=[])

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", job_id=None
        )

        self.assertEqual(result, {"hits": [], "truncated": False})
        self.app_repo.search_latest_by_jobs.assert_not_called()

    async def test_search_applicants_returns_nothing_for_a_blank_term(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(2,))]
        )
        self.app_repo.search_latest_by_jobs = AsyncMock(return_value=[])

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "   ", job_id=None
        )

        self.assertEqual(result, {"hits": [], "truncated": False})
        self.app_repo.search_latest_by_jobs.assert_not_called()

    async def test_search_applicants_projects_job_title_kind_and_contact_email(self):
        job = self._job(job_id=1, owner_ids=(2,), kind=JobKind.ACTIVITY)
        self.job_repo.list_all = AsyncMock(return_value=[job])
        self.app_repo.search_latest_by_jobs = AsyncMock(
            return_value=[self._hit_row(application_id=10, job_id=1, user_id=5)]
        )
        self.user_emails_repo.get_contact_emails_by_user_ids = AsyncMock(
            return_value={5: "zw@example.com"}
        )

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", job_id=1
        )

        hit = result["hits"][0]
        self.assertEqual(hit.application_id, 10)
        self.assertEqual(hit.applicant_name, "Zhang Wei")
        self.assertEqual(hit.applicant_email, "zw@example.com")
        self.assertEqual(hit.job_id, 1)
        self.assertEqual(hit.job_title, "Job 1")
        self.assertEqual(hit.job_kind, JobKind.ACTIVITY)
        self.assertFalse(result["truncated"])

    async def test_search_applicants_leaves_email_blank_when_the_applicant_has_none(
        self,
    ):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(2,))]
        )
        self.app_repo.search_latest_by_jobs = AsyncMock(
            return_value=[self._hit_row(application_id=10, job_id=1, user_id=5)]
        )
        self.user_emails_repo.get_contact_emails_by_user_ids = AsyncMock(
            return_value={}
        )

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", job_id=1
        )

        self.assertEqual(result["hits"][0].applicant_email, "")

    async def test_search_applicants_asks_for_one_row_past_the_cap_and_flags_truncation(
        self,
    ):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(2,))]
        )
        rows = [
            self._hit_row(application_id=i, job_id=1, user_id=i)
            for i in range(SEARCH_RESULT_LIMIT + 1)
        ]
        self.app_repo.search_latest_by_jobs = AsyncMock(return_value=rows)

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", job_id=1
        )

        self.assertEqual(
            self.app_repo.search_latest_by_jobs.await_args.kwargs["limit"],
            SEARCH_RESULT_LIMIT + 1,
        )
        self.assertEqual(len(result["hits"]), SEARCH_RESULT_LIMIT)
        self.assertTrue(result["truncated"])

    async def test_search_applicants_floats_current_job_hits_to_the_front(self):
        job_a = self._job(job_id=1, owner_ids=(2,))
        job_b = self._job(job_id=2, owner_ids=(2,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a, job_b])
        # Repository order: other job, current job, other job.
        self.app_repo.search_latest_by_jobs = AsyncMock(
            return_value=[
                self._hit_row(application_id=10, job_id=2, user_id=5),
                self._hit_row(application_id=11, job_id=1, user_id=6),
                self._hit_row(application_id=12, job_id=2, user_id=7),
            ]
        )

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", current_job_id=1, job_id=None
        )

        self.assertEqual([h.application_id for h in result["hits"]], [11, 10, 12])

    async def test_search_applicants_cap_applies_before_current_job_reorder(self):
        # Pin the ORDER of operations: the cap must be applied BEFORE the
        # current-job-first reorder, so floating the open posting's hits to
        # the front can never change which rows survive the cap.
        job_a = self._job(job_id=1, owner_ids=(2,))
        job_b = self._job(job_id=2, owner_ids=(2,))
        self.job_repo.list_all = AsyncMock(return_value=[job_a, job_b])
        # SEARCH_RESULT_LIMIT + 1 rows from the repository, in recency order.
        # Every row belongs to job 2 except the very LAST one, which belongs
        # to job 1 -- the currently-open posting. Under the broken ordering
        # (sort, then slice) that last row would float to the front and
        # survive the cap; under the correct ordering (slice, then sort) it
        # is already cut before reordering ever sees it.
        rows = [
            self._hit_row(application_id=i, job_id=2, user_id=i)
            for i in range(SEARCH_RESULT_LIMIT)
        ] + [
            self._hit_row(
                application_id=SEARCH_RESULT_LIMIT,
                job_id=1,
                user_id=SEARCH_RESULT_LIMIT,
            )
        ]
        self.app_repo.search_latest_by_jobs = AsyncMock(return_value=rows)

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "zhang", current_job_id=1, job_id=None
        )

        self.assertNotIn(
            SEARCH_RESULT_LIMIT, [h.application_id for h in result["hits"]]
        )
        self.assertTrue(result["truncated"])

    # -- _require_owner / get_board --

    async def test_get_board_groups_by_stage(self):
        job = self._job(job_id=1, owner_ids=(2,))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app1 = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        app2 = self._application(application_id=11, stage=ApplicationStage.TECH)
        app3 = self._application(
            application_id=12, stage=ApplicationStage.RECRUITER_SCREENING
        )
        user = self._user(user_id=3)
        self.app_repo.list_by_job = AsyncMock(
            return_value=[(app1, user), (app2, user), (app3, user)]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        stages = result["stages"]
        self.assertEqual(
            {c.id for c in stages["recruiter_screening"]["items"]}, {10, 12}
        )
        self.assertEqual({c.id for c in stages["tech"]["items"]}, {11})
        self.assertEqual(stages["recruiter_screening"]["total"], 2)
        self.assertFalse(stages["recruiter_screening"]["has_more"])

    async def test_get_board_raises_for_non_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)

        with self.assertRaises(ValueError):
            await self.service.get_board(self.session, self._ctx(user_id=2), 1)

    async def test_get_board_reviewer_uses_explicit_assignment_over_default(self):
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("recruiter_screening",),
            default_assignees={"recruiter_screening": 99},
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        user = self._user(user_id=3)
        self.app_repo.list_by_job = AsyncMock(return_value=[(app, user)])
        self.assignment_repo.list_by_application_ids = AsyncMock(
            return_value=[
                self._assignment(10, ApplicationStage.RECRUITER_SCREENING, 1, 42)
            ]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=42, first="Explicit", last="Assignee"),
                self._user(user_id=99, first="Default", last="Person"),
            ]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertEqual(
            result["stages"]["recruiter_screening"]["items"][0].reviewer_name,
            "Explicit Assignee",
        )

    async def test_get_board_does_not_name_an_unassigned_default(self):
        """A configured default is only a suggestion: until someone is
        assigned, naming them would read as already assigned."""
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("behavioral",),
            default_assignees={"behavioral": 99},
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(application_id=10, stage=ApplicationStage.BEHAVIORAL)
        self.app_repo.list_by_job = AsyncMock(
            return_value=[(app, self._user(user_id=3))]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=99, first="Default", last="Person")]
        )
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=99)]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertIsNone(result["stages"]["behavioral"]["items"][0].reviewer_name)

    async def test_get_board_says_whether_each_round_interview_is_booked(self):
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("behavioral",),
            rounds={"behavioral": 2},
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        booked = self._application(application_id=10, stage=ApplicationStage.BEHAVIORAL)
        unbooked = self._application(
            application_id=11, stage=ApplicationStage.BEHAVIORAL
        )
        # Its booked interview is for round 1; the card is on round 2.
        next_round = self._application(
            application_id=12, stage=ApplicationStage.BEHAVIORAL
        )
        next_round.current_round = 2
        self.app_repo.list_by_job = AsyncMock(
            return_value=[
                (booked, self._user(user_id=3)),
                (unbooked, self._user(user_id=4)),
                (next_round, self._user(user_id=5)),
            ]
        )
        self.interview_repo.list_by_application_ids = AsyncMock(
            return_value=[
                SimpleNamespace(
                    application_id=10, stage=ApplicationStage.BEHAVIORAL, round=1
                ),
                SimpleNamespace(
                    application_id=12, stage=ApplicationStage.BEHAVIORAL, round=1
                ),
            ]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        cards = {c.id: c for c in result["stages"]["behavioral"]["items"]}
        self.assertTrue(cards[10].interview_booked)
        self.assertFalse(cards[11].interview_booked)
        self.assertFalse(cards[12].interview_booked)
        # One read for the active lanes' cards, not one per card.
        self.interview_repo.list_by_application_ids.assert_any_await(
            self.session, [10, 11, 12]
        )

    async def test_get_board_leaves_booked_unset_where_no_interview_is_booked(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("recruiter_screening",))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.app_repo.list_by_job = AsyncMock(
            return_value=[(app, self._user(user_id=3))]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertIsNone(
            result["stages"]["recruiter_screening"]["items"][0].interview_booked
        )

    async def test_get_board_reviewer_none_when_no_assignment_and_no_default(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("recruiter_screening",))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        user = self._user(user_id=3)
        self.app_repo.list_by_job = AsyncMock(return_value=[(app, user)])

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertIsNone(
            result["stages"]["recruiter_screening"]["items"][0].reviewer_name
        )

    async def test_get_board_reviewer_none_at_round_two_even_with_round_one_default(
        self,
    ):
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("recruiter_screening",),
            rounds={"recruiter_screening": 2},
            default_assignees={"recruiter_screening": 99},
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        app.current_round = 2
        user = self._user(user_id=3)
        self.app_repo.list_by_job = AsyncMock(return_value=[(app, user)])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=99, first="Default", last="Person")]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertIsNone(
            result["stages"]["recruiter_screening"]["items"][0].reviewer_name
        )

    async def test_get_board_reviewer_none_for_non_interview_stage(self):
        job = self._job(job_id=1, owner_ids=(2,))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(application_id=10, stage=ApplicationStage.OFFER)
        user = self._user(user_id=3)
        self.app_repo.list_by_job = AsyncMock(return_value=[(app, user)])
        # Contrived: even if an assignment row happened to exist for this
        # (application, stage, round), OFFER isn't in INTERVIEW_STAGES, so
        # it must never surface as a reviewer.
        self.assignment_repo.list_by_application_ids = AsyncMock(
            return_value=[self._assignment(10, ApplicationStage.OFFER, 1, 42)]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertIsNone(result["stages"]["offer"]["items"][0].reviewer_name)

    async def test_require_owner_raises_when_job_missing(self):
        self.job_repo.get_by_job_id = AsyncMock(return_value=None)

        with self.assertRaises(ValueError):
            await self.service.get_board(self.session, self._ctx(user_id=2), 999)

    async def test_get_board_succeeds_for_read_all_non_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.list_by_job = AsyncMock(return_value=[])
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.get_board(self.session, ctx, 1)

        self.assertEqual(result, {"stages": {}})

    async def test_get_board_wraps_stages_and_pages_terminal(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("recruiter_screening",))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        active_app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        active_user = self._user(user_id=3)
        self.app_repo.list_by_job = AsyncMock(return_value=[(active_app, active_user)])

        rejected_rows = [
            (
                self._application(
                    application_id=100 + i,
                    user_id=100 + i,
                    stage=ApplicationStage.REJECTED,
                ),
                self._user(user_id=100 + i),
            )
            for i in range(25)
        ]

        def _count(session, job_id, stage):
            return 25 if stage == ApplicationStage.REJECTED else 0

        def _page(session, job_id, stage, limit, offset):
            if stage != ApplicationStage.REJECTED:
                return []
            return rejected_rows[offset : offset + limit]

        self.app_repo.count_latest_by_job_and_stage = AsyncMock(side_effect=_count)
        self.app_repo.list_by_job_and_stage = AsyncMock(side_effect=_page)

        board = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        active = board["stages"]["recruiter_screening"]
        self.assertFalse(active["has_more"])
        self.assertEqual(active["total"], len(active["items"]))

        rej = board["stages"]["rejected"]
        self.assertEqual(len(rej["items"]), 20)
        self.assertEqual(rej["total"], 25)
        self.assertTrue(rej["has_more"])

        self.app_repo.list_by_job.assert_awaited_once_with(
            self.session, 1, exclude_stages=set(TERMINAL_STAGES)
        )

    async def test_get_board_stage_page_second_page(self):
        job = self._job(job_id=1, owner_ids=(2,))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        rejected_rows = [
            (
                self._application(
                    application_id=100 + i,
                    user_id=100 + i,
                    stage=ApplicationStage.REJECTED,
                ),
                self._user(user_id=100 + i),
            )
            for i in range(25)
        ]
        self.app_repo.count_latest_by_job_and_stage = AsyncMock(return_value=25)
        self.app_repo.list_by_job_and_stage = AsyncMock(
            return_value=rejected_rows[20:25]
        )

        page = await self.service.get_board_stage_page(
            self.session,
            self._ctx(user_id=2),
            1,
            ApplicationStage.REJECTED,
            limit=20,
            offset=20,
        )

        self.assertEqual(len(page["items"]), 5)
        self.assertEqual(page["total"], 25)
        self.assertFalse(page["has_more"])
        self.app_repo.list_by_job_and_stage.assert_awaited_once_with(
            self.session, 1, ApplicationStage.REJECTED, limit=20, offset=20
        )

    async def test_get_board_stage_page_requires_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)

        with self.assertRaises(ValueError):
            await self.service.get_board_stage_page(
                self.session,
                self._ctx(user_id=2),
                1,
                ApplicationStage.REJECTED,
                limit=20,
                offset=0,
            )

    # -- get_application_detail --

    async def test_get_application_detail_includes_resume_and_form_schema(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3, first="C", last="D", email="c@d.com")
        current_sub = ApplicationSubmissionEntity(
            application_id=10,
            version=1,
            submission={"answers": {"q1": "yes"}},
            resume_object_key="resumes/abc.pdf",
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        # The applicant's email is resolved from user_emails.
        self.user_emails_repo.get_contact_email.return_value = "c@d.com"

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.application.id, 10)
        self.assertEqual(result.applicant_name, "C D")
        self.assertEqual(result.applicant_email, "c@d.com")
        self.assertTrue(result.resume_available)
        self.assertEqual(result.form_schema, {"questions": [{"id": "q1"}]})
        self.assertTrue(result.is_owner)
        self.assertIsNone(result.assignee_id)

    async def test_get_application_detail_resume_unavailable_without_submission(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertFalse(result.resume_available)

    async def test_get_application_detail_reports_a_blocked_applicant(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        applicant.is_blocked = True
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        # Per id, not one return_value: the viewer is read through the same
        # method, and a single row would let the flag be read off whoever asked.
        self._users_by_id({2: self._user(user_id=2), 3: applicant})
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.applicant_is_blocked)

    async def test_get_application_detail_reports_a_deactivated_applicant(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        applicant.is_active = False
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        # Per id: the viewer is read through the same method and is active.
        self._users_by_id({2: self._user(user_id=2), 3: applicant})
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.applicant_is_deactivated)
        self.assertFalse(result.applicant_is_blocked)

    async def test_get_application_detail_reports_an_applicant_who_is_not_blocked(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        viewer = self._user(user_id=2)
        viewer.is_blocked = True
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        # The viewer carries the flag and the applicant does not, so reading
        # the wrong row shows up as a True here rather than as nothing.
        self._users_by_id({2: viewer, 3: self._user(user_id=3)})
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertFalse(result.applicant_is_blocked)

    def _detail_fixture(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self._users_by_id({2: self._user(user_id=2), 3: self._user(user_id=3)})
        self.sub_repo.get_current = AsyncMock(return_value=None)

    async def test_get_application_detail_names_only_the_reviewer_of_a_pending_block(
        self,
    ):
        self._detail_fixture()
        self.approvals.get_pending_for_target = AsyncMock(
            return_value=SimpleNamespace(
                request_id=901,
                reviewer_id=77,
                raised_by=8,
                reason="Harassed a mentee in a session",
            )
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=77, first="Rita", last="Reviewer")]
        )

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.approvals.get_pending_for_target.assert_awaited_once_with(
            self.session, "block_user", "3"
        )
        dumped = result.model_dump(by_alias=True)["pendingBlockRequest"]
        self.assertEqual(
            dumped,
            {"requestId": 901, "reviewer": {"userId": 77, "name": "Rita Reviewer"}},
        )
        self.assertNotIn("Harassed", str(result.model_dump(by_alias=True)))

    async def test_get_application_detail_has_no_pending_block_when_none_waits(self):
        self._detail_fixture()

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertIsNone(result.pending_block_request)

    async def test_get_application_detail_raises_when_missing(self):
        self.app_repo.get_by_id = AsyncMock(return_value=None)

        with self.assertRaises(ValueError) as ctx:
            await self.service.get_application_detail(
                self.session, self._ctx(user_id=2), 999
            )
        self.assertEqual(str(ctx.exception), "application 999 not found")

    async def test_get_application_detail_raises_for_non_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None

        with self.assertRaises(ValueError) as ctx:
            await self.service.get_application_detail(
                self.session, self._ctx(user_id=2), 10
            )
        # Same message as the missing-application case: not-owned must be
        # indistinguishable from nonexistent, or authenticated callers could
        # enumerate which application ids exist.
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_get_application_detail_succeeds_for_current_stage_assignee(self):
        """A caller who is the current-stage assignee (but not an owner) can
        still read the detail view — the owner's board dialog and the
        assignee's evaluation view are one shared page served by this same
        read endpoint."""
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        applicant = self._user(user_id=3, first="C", last="D", email="c@d.com")
        assignment = MagicMock(assignee_id=2)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.application.id, 10)
        # Called twice: once inside `_load_owned_application` (to check
        # assignee-eligibility for the auth gate) and once more directly in
        # `get_application_detail` (to compute `assigneeId` for the DTO).
        # Assert both the args AND the exact count so a future accidental
        # extra call (or a dropped call) doesn't go unnoticed.
        self.assignment_repo.get.assert_has_awaits(
            [call(self.session, 10, ApplicationStage.RECRUITER_SCREENING, 1)] * 2
        )
        self.assertEqual(self.assignment_repo.get.await_count, 2)

    async def test_get_application_detail_raises_when_neither_owner_nor_assignee(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        assignment = MagicMock(assignee_id=99)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment

        with self.assertRaises(ValueError) as ctx:
            await self.service.get_application_detail(
                self.session, self._ctx(user_id=2), 10
            )
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_get_application_detail_owner_not_assignee_role_signals(self):
        """An owner who is not the current-stage assignee sees isOwner=True
        and the OTHER user's id as assigneeId, so the frontend can render
        the owner-decision area (and not claim they're also evaluating)."""
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        applicant = self._user(user_id=3, first="C", last="D", email="c@d.com")
        assignment = MagicMock(assignee_id=7)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.is_owner)
        self.assertEqual(result.assignee_id, 7)

    async def test_get_application_detail_assignee_not_owner_role_signals(self):
        """The current-stage assignee who is not an owner sees isOwner=False
        and their OWN id as assigneeId, so the frontend renders the
        evaluator rubric area."""
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        applicant = self._user(user_id=3, first="C", last="D", email="c@d.com")
        assignment = MagicMock(assignee_id=2)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertFalse(result.is_owner)
        self.assertEqual(result.assignee_id, 2)

    async def test_get_application_detail_both_owner_and_assignee_role_signals(self):
        """A caller who is both an owner and the current-stage assignee sees
        isOwner=True and their own id as assigneeId, so the frontend can
        render both the owner-decision area and the evaluator rubric."""
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        applicant = self._user(user_id=3, first="C", last="D", email="c@d.com")
        assignment = MagicMock(assignee_id=2)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.is_owner)
        self.assertEqual(result.assignee_id, 2)

    async def test_get_application_detail_no_assignment_yet_gives_none_assignee_id(
        self,
    ):
        """An application still in a non-interview stage (no assignment row
        yet) gets assigneeId=None rather than an error."""
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3, first="C", last="D", email="c@d.com")
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.is_owner)
        self.assertIsNone(result.assignee_id)

    async def test_get_application_detail_embeds_the_scheduled_interview(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        applicant = self._user(user_id=3, first="C", last="D")
        assignee = self._user(user_id=42, first="Ivy", last="Interviewer")
        scheduler = self._user(user_id=2, first="Rae", last="Recruiter")
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        assignment = MagicMock()
        assignment.assignee_id = 42
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {
                3: applicant,
                42: assignee,
                2: scheduler,
            }.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        interview = SimpleNamespace(
            interview_id=77,
            stage=ApplicationStage.BEHAVIORAL,
            round=1,
            start_at=datetime(2026, 8, 5, 21, 0, tzinfo=timezone.utc),
            end_at=datetime(2026, 8, 5, 21, 45, tzinfo=timezone.utc),
            meet_link="https://meet.example/abc",
            scheduled_by=2,
        )
        self.interview_repo.get.return_value = interview

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertIsNotNone(result.interview)
        self.assertEqual(result.interview.interview_id, 77)
        self.assertEqual(result.interview.meet_link, "https://meet.example/abc")
        self.assertEqual(result.interview.assignee_id, 42)
        self.assertEqual(result.interview.assignee_name, "Ivy Interviewer")
        self.assertEqual(result.interview.scheduled_by_name, "Rae Recruiter")

    async def test_get_application_detail_ships_the_viewers_own_timezone(self):
        """The CALLER's zone, not the candidate's: interview instants are
        rendered wherever the person reading them lives. Mutation check --
        resolve the applicant instead of current_user and this goes red."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        applicant = self._user(user_id=3)
        applicant.timezone = "America/New_York"
        viewer = self._user(user_id=2)
        viewer.timezone = "Asia/Taipei"
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {3: applicant, 2: viewer}.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.viewer_timezone, "Asia/Taipei")

    async def test_get_application_detail_viewer_timezone_is_none_when_unset(self):
        """The frontend answers None with the viewer's browser zone, so an
        unset profile must not fall back to anyone else's zone here."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        applicant = self._user(user_id=3)
        applicant.timezone = "America/New_York"
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {
                3: applicant,
                2: self._user(user_id=2),
            }.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertIsNone(result.viewer_timezone)

    async def test_get_application_detail_interview_is_none_when_nothing_booked(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        applicant = self._user(user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.interview_repo.get.return_value = None

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertIsNone(result.interview)

    async def test_get_application_detail_succeeds_for_read_all_non_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.get_application_detail(self.session, ctx, 10)

        self.assertEqual(result.application.id, 10)
        self.assertFalse(result.is_owner)

    async def test_get_application_detail_can_view_true_for_owner(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.can_view)

    async def test_get_application_detail_can_view_true_for_read_all_non_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.get_application_detail(self.session, ctx, 10)

        self.assertTrue(result.can_view)
        self.assertFalse(result.is_owner)

    async def test_get_application_detail_can_view_false_for_plain_assignee(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        applicant = self._user(user_id=3)
        assignment = self._assignment(
            application_id=10,
            stage=ApplicationStage.RECRUITER_SCREENING,
            round=1,
            assignee_id=2,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(return_value=applicant)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertFalse(result.can_view)

    # -- get_resume --

    async def test_get_resume_returns_bytes_from_storage(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        current_sub = ApplicationSubmissionEntity(
            application_id=10,
            version=1,
            submission={"answers": {}},
            resume_object_key="resumes/abc.pdf",
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.app_repo.list_by_user = AsyncMock(return_value=[(application, job)])
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        self.resume_storage.get = MagicMock(return_value=b"%PDF-1.4 data")

        result = await self.service.get_resume(self.session, self._ctx(user_id=2), 10)

        self.assertEqual(result, b"%PDF-1.4 data")
        self.resume_storage.get.assert_called_once_with("resumes/abc.pdf")

    async def test_get_resume_raises_when_missing(self):
        self.app_repo.get_by_id = AsyncMock(return_value=None)

        with self.assertRaises(ValueError) as ctx:
            await self.service.get_resume(self.session, self._ctx(user_id=2), 999)
        self.assertEqual(str(ctx.exception), "application 999 not found")

    async def test_get_resume_raises_for_third_party_with_collapsed_message(self):
        """Neither an owner nor the current-stage assignee: same collapsed
        "not found" message as get_application_detail, not a distinct 403."""
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.app_repo.list_by_user = AsyncMock(return_value=[(application, job)])
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None

        with self.assertRaises(ValueError) as ctx:
            await self.service.get_resume(self.session, self._ctx(user_id=2), 10)
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_get_resume_succeeds_for_applications_own_submitter(self):
        """The candidate herself can read her own application's résumé, even
        though she is neither the job's owner nor its current-stage
        assignee — needed so she can preview a résumé reference her
        application form inherited without a fresh upload."""
        job = self._job(job_id=1, owner_ids=(9,))  # caller is not an owner
        application = self._application(application_id=10, job_id=1, user_id=2)
        current_sub = ApplicationSubmissionEntity(
            application_id=10,
            version=1,
            submission={"answers": {}},
            resume_object_key="resumes/abc.pdf",
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.app_repo.list_by_user = AsyncMock(return_value=[(application, job)])
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = None  # not the assignee either
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        self.resume_storage.get = MagicMock(return_value=b"%PDF-1.4 data")

        result = await self.service.get_resume(self.session, self._ctx(user_id=2), 10)

        self.assertEqual(result, b"%PDF-1.4 data")

    async def test_get_resume_succeeds_for_current_stage_assignee(self):
        """The shared detail page (#138) lets a non-owner assignee view
        everything else about an application; the résumé must not be the one
        piece of it gated owner-only."""
        job = self._job(job_id=1, owner_ids=(9,))  # caller is not an owner
        application = self._application(application_id=10, job_id=1, user_id=3)
        assignment = self._assignment(
            application_id=10, stage=application.stage, round=1, assignee_id=2
        )
        current_sub = ApplicationSubmissionEntity(
            application_id=10,
            version=1,
            submission={"answers": {}},
            resume_object_key="resumes/abc.pdf",
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.app_repo.list_by_user = AsyncMock(return_value=[(application, job)])
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.assignment_repo.get.return_value = assignment
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        self.resume_storage.get = MagicMock(return_value=b"%PDF-1.4 data")

        result = await self.service.get_resume(self.session, self._ctx(user_id=2), 10)

        self.assertEqual(result, b"%PDF-1.4 data")

    async def test_get_resume_raises_when_no_resume_on_file(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.list_by_user = AsyncMock(return_value=[(application, job)])
        self.sub_repo.get_current = AsyncMock(return_value=None)

        with self.assertRaises(ValueError) as ctx:
            await self.service.get_resume(self.session, self._ctx(user_id=2), 10)
        self.assertEqual(str(ctx.exception), "no resume on file for application 10")
        self.resume_storage.get.assert_not_called()

    async def test_get_resume_succeeds_via_sibling_application_standing(self):
        """A caller who owns/is-assigned-to a DIFFERENT application by the
        same candidate (reached this résumé request via the aggregation
        view) can still fetch it, even with no direct relationship to the
        requested application's own job."""
        requested_job = self._job(job_id=1, owner_ids=(9,))
        sibling_job = self._job(job_id=2, owner_ids=(2,))
        requested_app = self._application(application_id=10, job_id=1, user_id=3)
        sibling_app = self._application(application_id=11, job_id=2, user_id=3)
        current_sub = ApplicationSubmissionEntity(
            application_id=10,
            version=1,
            submission={},
            resume_object_key="resumes/abc.pdf",
        )
        # Keyed by application_id (like job_repo below): _load_owned_application
        # re-fetches per candidate row, so a single return_value would wrongly
        # reuse requested_app's job for the sibling row too.
        self.app_repo.get_by_id = AsyncMock(
            side_effect=lambda _session, application_id, for_update=False: {
                10: requested_app,
                11: sibling_app,
            }[application_id]
        )
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(requested_app, requested_job), (sibling_app, sibling_job)]
        )
        self.job_repo.get_by_job_id = AsyncMock(
            side_effect=lambda _session, job_id: {
                1: requested_job,
                2: sibling_job,
            }[job_id]
        )
        self.assignment_repo.get.return_value = None
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        self.resume_storage.get.return_value = b"%PDF-1.4"

        result = await self.service.get_resume(self.session, self._ctx(user_id=2), 10)

        self.assertEqual(result, b"%PDF-1.4")

    async def test_get_resume_raises_with_no_standing_on_any_sibling(self):
        requested_job = self._job(job_id=1, owner_ids=(9,))
        other_job = self._job(job_id=2, owner_ids=(8,))
        requested_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(application_id=11, job_id=2, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=requested_app)
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(requested_app, requested_job), (other_app, other_job)]
        )
        self.job_repo.get_by_job_id = AsyncMock(
            side_effect=lambda _session, job_id: {
                1: requested_job,
                2: other_job,
            }[job_id]
        )
        self.assignment_repo.get.return_value = None

        with self.assertRaises(ValueError):
            await self.service.get_resume(self.session, self._ctx(user_id=2), 10)

    # -- change_stage --

    async def test_change_stage_advances_and_resets_sub_status(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10,
            job_id=1,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        application.current_round = 2
        application.sub_status = "in_progress"
        current_sub = self._submission(application_id=10)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=42)
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.TECH)
        self.assertEqual(result.sub_status, "pending")
        self.assertIsNone(result.tags)
        self.app_repo.update.assert_awaited_once()
        self.session.commit.assert_awaited_once()
        self.assignment_repo.upsert.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 1, 42, 2
        )
        self.assertEqual(result.current_round, 1)

    async def test_change_stage_last_stage_to_offer_clears_sub_status(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("tech",), kind=JobKind.EMPLOYMENT
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.OFFER)
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.OFFER)
        self.assertIsNone(result.sub_status)

    async def _event_types_after_moving(
        self, from_stage, to_stage, contact_ids, actor_id=2
    ):
        job = self._job(
            job_id=1, owner_ids=(actor_id,), stages=("tech",), kind=JobKind.EMPLOYMENT
        )
        job.pipeline_config["onboardingContactIds"] = contact_ids
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(
            return_value=self._application(
                application_id=10, job_id=1, stage=from_stage
            )
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.record_event.reset_mock()
        await self.service.change_stage(
            self.session,
            self._ctx(user_id=actor_id),
            10,
            StageChangeDto(
                to_stage=to_stage,
                reason=(
                    "Candidate declined the offer"
                    if to_stage == ApplicationStage.REJECTED
                    else None
                ),
            ),
        )
        return [call.kwargs["event_type"] for call in self.record_event.await_args_list]

    async def test_reaching_offer_reminds_the_onboarding_contacts(self):
        self.assertEqual(
            await self._event_types_after_moving(
                ApplicationStage.TECH, ApplicationStage.OFFER, [7]
            ),
            ["recruiting.stage_changed", "recruiting.new_member_expected"],
        )
        reminder = self.record_event.await_args.kwargs
        self.assertEqual(
            (reminder["subject_type"], reminder["subject_id"], reminder["actor_id"]),
            ("application", 10, 2),
        )

    async def test_no_onboarding_reminder_when_it_would_reach_nobody(self):
        """The timeline says the reminder was sent, so it is not recorded when
        the posting names nobody or only the person making the move."""
        for contact_ids in ([], [2]):
            with self.subTest(contact_ids=contact_ids):
                self.assertEqual(
                    await self._event_types_after_moving(
                        ApplicationStage.TECH, ApplicationStage.OFFER, contact_ids
                    ),
                    ["recruiting.stage_changed"],
                )

    async def test_no_onboarding_reminder_when_every_contact_has_left(self):
        self.users_repo.filter_reachable_ids = AsyncMock(return_value=set())
        self.assertEqual(
            await self._event_types_after_moving(
                ApplicationStage.TECH, ApplicationStage.OFFER, [7]
            ),
            ["recruiting.stage_changed"],
        )

    async def test_no_onboarding_reminder_on_any_other_move(self):
        for from_stage, to_stage in (
            (ApplicationStage.TECH, ApplicationStage.REJECTED),
            (ApplicationStage.OFFER, ApplicationStage.HIRED),
            (ApplicationStage.OFFER, ApplicationStage.REJECTED),
        ):
            with self.subTest(from_stage=from_stage, to_stage=to_stage):
                self.assertNotIn(
                    "recruiting.new_member_expected",
                    await self._event_types_after_moving(from_stage, to_stage, [7]),
                )

    async def test_change_stage_offer_to_hired_is_always_allowed(self):
        """Offer is a fixed step before Hired (not a configurable pipeline
        stage) — advancing out of it uses the same generic Advance action
        as any other stage, with no special-casing needed."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("board_review",), kind=JobKind.EMPLOYMENT
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.OFFER
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.HIRED)
        self.assertIsNone(result.sub_status)

    async def test_change_stage_offer_to_rejected_with_declined_reason(self):
        """The owner rejects from Offer the same generic way as any other
        stage, using the "candidate declined" reason."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("board_review",), kind=JobKind.EMPLOYMENT
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.OFFER
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(
            to_stage=ApplicationStage.REJECTED,
            reason="Candidate declined the offer",
        )
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.REJECTED)
        self.assertEqual(
            result.tags["reject"]["reason"], "Candidate declined the offer"
        )
        self.assertEqual(result.tags["reject"]["fromStage"], "offer")

    async def test_change_stage_activity_last_stage_advances_straight_to_hired(self):
        """ACTIVITY jobs have no Offer step: the last configured stage
        advances directly to HIRED (shown as "Admitted" in the UI)."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.HIRED)
        self.assertIsNone(result.sub_status)

    async def test_change_stage_activity_move_to_offer_raises(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.OFFER)
        with self.assertRaises(ValueError):
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

    async def test_change_stage_illegal_transition_raises_without_mutating(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.BEHAVIORAL)
        with self.assertRaises(ValueError):
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.assertEqual(application.stage, ApplicationStage.TECH)
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_change_stage_reject_stores_tags_reject_with_from_stage(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.current_round = 2
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(
            to_stage=ApplicationStage.REJECTED,
            reason=REJECT_REASONS[0],
            note="not a fit",
        )
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.REJECTED)
        self.assertIsNone(result.sub_status)
        reject_tag = result.tags["reject"]
        self.assertEqual(reject_tag["reason"], REJECT_REASONS[0])
        self.assertEqual(reject_tag["note"], "not a fit")
        self.assertEqual(reject_tag["fromStage"], "tech")
        # "at" is an ISO-8601 timestamp; just assert it parses.
        datetime.fromisoformat(reject_tag["at"])
        self.assertEqual(result.current_round, 1)

    async def test_change_stage_non_owner_gets_collapsed_not_found_message(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)
        with self.assertRaises(ValueError) as ctx:
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_change_stage_assignee_but_not_owner_still_raises(self):
        """change_stage is a mutation path — it must stay owner-only. Even
        though the caller is the application's current-stage assignee, that
        must not satisfy `_load_owned_application` here, proving the
        `allow_assignee` default (False) didn't leak into this call site."""
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        assignment = MagicMock(assignee_id=2)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = assignment

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)
        with self.assertRaises(ValueError) as ctx:
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)
        self.assertEqual(str(ctx.exception), "application 10 not found")
        self.assignment_repo.get.assert_not_awaited()

    async def test_change_stage_missing_application_gets_same_message(self):
        self.app_repo.get_by_id = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)
        with self.assertRaises(ValueError) as ctx:
            await self.service.change_stage(
                self.session, self._ctx(user_id=2), 999, dto
            )
        self.assertEqual(str(ctx.exception), "application 999 not found")

    async def test_change_stage_row_locks_the_application(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("tech",), kind=JobKind.EMPLOYMENT
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.OFFER)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.app_repo.get_by_id.assert_awaited_once_with(
            self.session, 10, for_update=True
        )

    async def test_change_stage_to_interview_stage_allows_missing_assignee_id(self):
        """Picking an assignee at advance time is optional: the owner may
        leave the target stage unassigned and use `reassign` once it's
        entered, instead of being forced to pick someone up front."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)  # no assignee_id
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.TECH)
        self.assignment_repo.upsert.assert_not_awaited()
        self.app_repo.update.assert_awaited_once()
        self.session.commit.assert_awaited_once()

    async def test_change_stage_to_interview_stage_rejects_unqualified_assignee(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=99)
        with self.assertRaisesRegex(ValueError, "99"):
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_not_awaited()
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_change_stage_to_interview_stage_persists_assignment(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=42)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 1, 42, 2
        )

    async def test_change_stage_notifies_new_interview_assignee(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.assignment_repo.get = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=5)]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=5)
        await self.service.change_stage(self.session, self._ctx(user_id=9), 10, dto)

        self.record_event.assert_any_await(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=9,
            event_type="recruiting.reassigned",
            details={"stage": "tech", "assigneeId": 5, "round": 1},
        )

    async def test_change_stage_records_the_notification_inside_the_transaction(self):
        # Same setup as test_change_stage_notifies_new_interview_assignee.
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.assignment_repo.get = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=5)]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=5)
        await self.service.change_stage(self.session, self._ctx(user_id=9), 10, dto)

        self.record_event.assert_awaited()
        self.assertEqual(self.call_order[-1], "commit")
        self.assertIn("record", self.call_order[:-1])

    async def test_change_stage_does_not_notify_when_reassigning_same_person(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        existing = MagicMock()
        existing.assignee_id = 5
        self.assignment_repo.get = AsyncMock(return_value=existing)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=5)]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=5)
        await self.service.change_stage(self.session, self._ctx(user_id=9), 10, dto)

        self.notification_repo.create.assert_not_awaited()

    async def test_change_stage_to_hired_ignores_assignee_id(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("tech",), kind=JobKind.EMPLOYMENT
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.OFFER
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)  # no assignee_id
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_not_awaited()
        self.user_permissions_repo.get_active_users_with_permission.assert_not_called()

    async def test_change_stage_advance_without_evaluation_flags_activity(self):
        """Advancing an interview stage with no confirmed evaluation for the
        current round is allowed (soft reminder, not a gate) but leaves an
        advancedWithoutEvaluation marker in the audit log."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.current_round = 2
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)
        result = await self.service.change_stage(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.stage, ApplicationStage.TECH)
        self.evaluation_repo.has_confirmed.assert_awaited_once_with(
            self.session, 10, ApplicationStage.RECRUITER_SCREENING, 2
        )
        self.record_event.assert_any_await(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={
                "fromStage": "recruiter_screening",
                "toStage": "tech",
                "advancedWithoutEvaluation": True,
            },
        )

    async def test_change_stage_advance_with_evaluation_leaves_no_flag(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = True

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_any_await(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={"fromStage": "recruiter_screening", "toStage": "tech"},
        )

    async def test_change_stage_activity_advance_to_hired_still_flags(self):
        """ACTIVITY jobs' final advance (to HIRED, shown as "Admitted") gets
        the same soft-reminder marker as any other advance out of an
        interview stage (2026-07-18 decision)."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_any_await(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={
                "fromStage": "tech",
                "toStage": "hired",
                "advancedWithoutEvaluation": True,
            },
        )

    async def test_change_stage_reject_never_checks_evaluations(self):
        """Rejection stays free of the evaluation reminder entirely -- the
        marker is about advancing without a recorded evaluation."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = StageChangeDto(
            to_stage=ApplicationStage.REJECTED, reason=REJECT_REASONS[0]
        )
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.evaluation_repo.has_confirmed.assert_not_awaited()
        details = self.record_event.await_args.kwargs["details"]
        self.assertNotIn("advancedWithoutEvaluation", details)

    async def test_change_stage_offer_to_hired_never_checks_evaluations(self):
        """OFFER carries no rubric, so advancing out of it has nothing to
        remind about."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("tech",), kind=JobKind.EMPLOYMENT
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.OFFER
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.evaluation_repo.has_confirmed.assert_not_awaited()
        details = self.record_event.await_args.kwargs["details"]
        self.assertNotIn("advancedWithoutEvaluation", details)

    async def test_change_stage_sets_stage_entered_at(self):
        """Every stage-write must stamp stage_entered_at so terminal-lane
        (rejected/hired) ordering has a dedicated timestamp that doesn't
        drift with later non-stage writes (e.g. updated_timestamp would)."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        before = datetime.now(timezone.utc)
        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        saved = self.app_repo.update.call_args.args[1]
        self.assertIsNotNone(saved.stage_entered_at)
        self.assertGreaterEqual(saved.stage_entered_at, before)

    async def test_change_stage_to_hired_hands_the_admission_to_mentorship(self):
        """Admitting to HIRED is what starts the onboarding training and the
        admission email; MentorshipAdmissionService itself decides whether the
        job's kind/role owes either -- change_stage just always calls it."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, user_id=5, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = True

        dto = StageChangeDto(to_stage=ApplicationStage.HIRED)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.mentorship_admission_svc.on_admitted.assert_awaited_once_with(
            session=self.session,
            application=application,
            job=job,
        )

    async def test_change_stage_to_rejected_records_no_admission(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = True

        dto = StageChangeDto(
            to_stage=ApplicationStage.REJECTED, reason=REJECT_REASONS[0]
        )
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.mentorship_admission_svc.on_admitted.assert_not_awaited()

    # -- reassign --

    async def test_reassign_promotes_evaluated_to_scheduled_on_scheduling_stage(self):
        """TECH uses scheduling/scheduled instead of in_progress -- an
        "evaluated" application being reassigned means the interview itself
        already happened, so it drops back to "scheduled" (not
        "scheduling": no new slot needs booking), leaving the new assignee
        to submit their own evaluation."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.sub_status = "evaluated"
        current_sub = self._submission(application_id=10)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        result = await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "scheduled")
        self.assignment_repo.upsert.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 1, 42, 2
        )
        self.app_repo.update.assert_awaited_once()
        self.session.commit.assert_awaited_once()

    async def _reassign_tech_with_interview_ending(self, end_at):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.sub_status = "scheduled"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )
        self.interview_repo.get.return_value = SimpleNamespace(
            start_at=end_at - timedelta(minutes=45), end_at=end_at
        )
        return await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, ReassignDto(assignee_id=42)
        )

    async def test_reassign_refuses_while_a_booked_interview_is_still_ahead(self):
        """The invite names the interviewer, so swapping the assignee under
        it would leave the calendar inviting the wrong person."""
        with self.assertRaises(ValueError) as ctx:
            await self._reassign_tech_with_interview_ending(
                datetime.now(timezone.utc) + timedelta(days=1)
            )
        self.assertEqual(
            str(ctx.exception),
            "Cancel the booked interview before changing the interviewer.",
        )
        self.interview_repo.get.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 1
        )
        self.assignment_repo.upsert.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_reassign_waits_for_the_end_of_a_running_interview(self):
        """A started interview can't be cancelled, so it must not be advised."""
        with self.assertRaisesRegex(ValueError, "after its scheduled end time"):
            await self._reassign_tech_with_interview_ending(
                datetime.now(timezone.utc) + timedelta(minutes=10)
            )
        self.assignment_repo.upsert.assert_not_awaited()

    async def test_reassign_allows_a_new_assignee_once_the_interview_is_over(self):
        await self._reassign_tech_with_interview_ending(
            datetime.now(timezone.utc) - timedelta(hours=1)
        )
        self.assignment_repo.upsert.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 1, 42, 2
        )
        self.session.commit.assert_awaited_once()

    async def test_reassign_promotes_pending_to_scheduling_on_scheduling_stage(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.sub_status = "pending"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        result = await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "scheduling")

    async def test_reassign_leaves_scheduling_unchanged_on_scheduling_stage(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.sub_status = "scheduling"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        result = await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "scheduling")

    async def test_reassign_promotes_pending_to_in_progress_when_available(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "pending"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        result = await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "in_progress")

    async def test_reassign_promotes_evaluated_to_in_progress_when_available(self):
        """A single "evaluated" isn't enough -- reassigning while evaluated
        means the new assignee still owes their own evaluation, so it's
        promoted back to "in_progress" rather than left as if the stage
        were done."""
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "evaluated"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        result = await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "in_progress")

    async def test_reassign_leaves_in_progress_unchanged(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "in_progress"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        result = await self.service.reassign(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "in_progress")

    async def test_reassign_targets_the_applications_current_round(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.current_round = 2
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 2, 42, 2
        )

    async def test_reassign_on_terminal_stage_raises(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.HIRED
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        dto = ReassignDto(assignee_id=42)
        with self.assertRaises(ValueError):
            await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_not_awaited()
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_reassign_rejects_unqualified_assignee(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[]
        )

        dto = ReassignDto(assignee_id=99)
        with self.assertRaisesRegex(ValueError, "99"):
            await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_not_awaited()
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_reassign_non_owner_gets_collapsed_not_found_message(self):
        job = self._job(job_id=1, owner_ids=(9,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        dto = ReassignDto(assignee_id=42)
        with self.assertRaises(ValueError) as ctx:
            await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_reassign_row_locks_the_application(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)

        self.app_repo.get_by_id.assert_awaited_once_with(
            self.session, 10, for_update=True
        )

    async def test_reassign_notifies_new_assignee(self):
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=self._job(job_id=1, owner_ids=(9,))
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        previous = MagicMock()
        previous.assignee_id = 5
        self.assignment_repo.get = AsyncMock(return_value=previous)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=6)]
        )

        dto = ReassignDto(assignee_id=6)
        await self.service.reassign(self.session, self._ctx(user_id=9), 10, dto)

        self.record_event.assert_awaited_once()
        kwargs = self.record_event.await_args.kwargs
        self.assertEqual(kwargs["event_type"], "recruiting.reassigned")
        self.assertEqual(kwargs["subject_id"], 10)
        self.assertEqual(kwargs["actor_id"], 9)
        self.assertEqual(kwargs["details"]["assigneeId"], 6)

    async def test_reassign_records_the_notification_inside_the_transaction(self):
        # Same setup as test_reassign_notifies_new_assignee.
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=self._job(job_id=1, owner_ids=(9,))
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        previous = MagicMock()
        previous.assignee_id = 5
        self.assignment_repo.get = AsyncMock(return_value=previous)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=6)]
        )

        dto = ReassignDto(assignee_id=6)
        await self.service.reassign(self.session, self._ctx(user_id=9), 10, dto)

        self.record_event.assert_awaited()
        self.assertEqual(self.call_order[-1], "commit")
        self.assertIn("record", self.call_order[:-1])

    async def test_reassign_to_same_person_does_not_notify(self):
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(
            return_value=self._job(job_id=1, owner_ids=(9,))
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        previous = MagicMock()
        previous.assignee_id = 6
        self.assignment_repo.get = AsyncMock(return_value=previous)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=6)]
        )

        dto = ReassignDto(assignee_id=6)
        await self.service.reassign(self.session, self._ctx(user_id=9), 10, dto)

        self.notification_repo.create.assert_not_awaited()

    # -- set_sub_status --

    async def test_set_sub_status_valid_switch(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "pending"
        current_sub = self._submission(application_id=10)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=current_sub)

        dto = SubStatusChangeDto(sub_status="in_progress")
        result = await self.service.set_sub_status(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "in_progress")
        self.app_repo.update.assert_awaited_once()
        self.session.commit.assert_awaited_once()

    async def test_set_sub_status_logs_activity(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "pending"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = SubStatusChangeDto(sub_status="in_progress")
        await self.service.set_sub_status(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_awaited_once_with(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.sub_status_changed",
            details={
                "stage": ApplicationStage.RECRUITER_SCREENING.value,
                "fromSubStatus": "pending",
                "toSubStatus": "in_progress",
            },
        )

    async def test_set_sub_status_invalid_value_raises_without_mutating(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "pending"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = SubStatusChangeDto(sub_status="not_a_real_value")
        with self.assertRaises(ValueError):
            await self.service.set_sub_status(
                self.session, self._ctx(user_id=2), 10, dto
            )

        self.assertEqual(application.sub_status, "pending")
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_set_sub_status_non_owner_gets_collapsed_not_found_message(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        dto = SubStatusChangeDto(sub_status="in_progress")
        with self.assertRaises(ValueError) as ctx:
            await self.service.set_sub_status(
                self.session, self._ctx(user_id=2), 10, dto
            )
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_set_sub_status_row_locks_the_application(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "pending"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = SubStatusChangeDto(sub_status="in_progress")
        await self.service.set_sub_status(self.session, self._ctx(user_id=2), 10, dto)

        self.app_repo.get_by_id.assert_awaited_once_with(
            self.session, 10, for_update=True
        )

    async def test_set_sub_status_evaluated_without_confirmed_evaluation_raises(self):
        """ "evaluated" is the one sub_status the owner may not fabricate:
        it means "an evaluator confirmed a scorecard", so setting it by hand
        requires a confirmed evaluation row for the current stage+round."""
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "in_progress"
        application.current_round = 2
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = SubStatusChangeDto(sub_status="evaluated")
        with self.assertRaises(ValueError) as ctx:
            await self.service.set_sub_status(
                self.session, self._ctx(user_id=2), 10, dto
            )

        self.assertEqual(
            str(ctx.exception),
            "sub-status evaluated requires a confirmed evaluation for the current session",
        )
        self.evaluation_repo.has_confirmed.assert_awaited_once_with(
            self.session, 10, ApplicationStage.RECRUITER_SCREENING, 2
        )
        self.assertEqual(application.sub_status, "in_progress")
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_set_sub_status_evaluated_with_confirmed_evaluation_passes(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "in_progress"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(
            return_value=self._submission(application_id=10)
        )
        self.evaluation_repo.has_confirmed.return_value = True

        dto = SubStatusChangeDto(sub_status="evaluated")
        result = await self.service.set_sub_status(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "evaluated")
        self.session.commit.assert_awaited_once()

    async def test_set_sub_status_non_evaluated_targets_never_check_evaluations(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        application.sub_status = "evaluated"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = SubStatusChangeDto(sub_status="in_progress")
        result = await self.service.set_sub_status(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "in_progress")
        self.evaluation_repo.has_confirmed.assert_not_awaited()

    async def test_set_round_advances_to_a_valid_round(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 3})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = RoundChangeDto(round=2, assignee_id=42)
        result = await self.service.set_round(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.current_round, 2)
        self.assignment_repo.upsert.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 2, 42, 2
        )
        self.app_repo.update.assert_awaited_once()
        self.session.commit.assert_awaited_once()

    async def test_set_round_resets_sub_status_to_pending(self):
        """Mirrors reassign/change_stage: advancing to a new round must not
        leave the prior round's "evaluated" sub_status on a round nobody has
        evaluated yet."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 3})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.sub_status = "evaluated"
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = RoundChangeDto(round=2, assignee_id=42)
        result = await self.service.set_round(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.sub_status, "pending")

    async def test_set_round_rejects_round_above_the_stage_configured_max(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 2})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        dto = RoundChangeDto(round=3)
        with self.assertRaises(ValueError):
            await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.assertEqual(application.current_round, 1)
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_set_round_non_owner_gets_collapsed_not_found_message(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        dto = RoundChangeDto(round=1)
        with self.assertRaises(ValueError) as ctx:
            await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_set_round_row_locks_the_application(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 2})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = RoundChangeDto(round=2, assignee_id=42)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.app_repo.get_by_id.assert_awaited_once_with(
            self.session, 10, for_update=True
        )

    async def test_set_round_to_interview_stage_without_assignee_leaves_it_unassigned(
        self,
    ):
        """A round can be left unassigned, mirroring change_stage's
        optional-assignee advance -- picked up later via reassign."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 2})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = RoundChangeDto(round=2)  # no assignee_id
        result = await self.service.set_round(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.current_round, 2)
        self.assignment_repo.upsert.assert_not_awaited()
        self.user_permissions_repo.get_active_users_with_permission.assert_not_called()
        self.app_repo.update.assert_awaited_once()
        self.session.commit.assert_awaited_once()

    async def test_set_round_rejects_unqualified_assignee(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 2})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[]
        )

        dto = RoundChangeDto(round=2, assignee_id=99)
        with self.assertRaisesRegex(ValueError, "99"):
            await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.assignment_repo.upsert.assert_not_awaited()
        self.app_repo.update.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    # -- ghost meetings: cancelling the meeting on the round being left --

    def _setup_behavioral_application(self, current_round=1):
        """An owned two-round behavioral application, mid-pipeline.

        Behavioral is a schedulable stage, so this is the shape where a
        stage/round advance can strand a booked meeting.
        """
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("behavioral", "tech"),
            rounds={"behavioral": 2},
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.BEHAVIORAL
        )
        application.current_round = current_round
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        return application

    async def test_change_stage_cancels_the_left_rounds_meeting_when_asked(self):
        self._setup_behavioral_application(current_round=2)

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, cancel_interview=True)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        # The stage+round being LEFT, not the target: the meeting that just
        # became unreachable in the UI is behavioral round 2's, and the
        # application is about to read tech round 1.
        self.interview_svc.release_for_round.assert_awaited_once_with(
            self.session,
            10,
            ApplicationStage.BEHAVIORAL,
            2,
            2,
            via="stage_changed",
        )

    async def test_change_stage_leaves_the_meeting_alone_when_not_asked(self):
        """The flag defaults to False, so a request that says nothing about the
        meeting never cancels one -- only an explicit opt-in does."""
        self._setup_behavioral_application()

        dto = StageChangeDto(to_stage=ApplicationStage.TECH)
        self.assertFalse(dto.cancel_interview)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_not_awaited()

    async def test_change_stage_reject_cancels_with_the_reject_source(self):
        self._setup_behavioral_application()

        dto = StageChangeDto(
            to_stage=ApplicationStage.REJECTED,
            reason=REJECT_REASONS[0],
            cancel_interview=True,
        )
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_awaited_once_with(
            self.session,
            10,
            ApplicationStage.BEHAVIORAL,
            1,
            2,
            via="rejected",
        )

    async def test_change_stage_cancels_inside_the_same_transaction(self):
        """Mutation check: move the cancel below `session.commit()` in
        change_stage and this must go red. A cancel committed separately
        could delete the row while the stage change rolls back."""
        commits_seen_at_cancel = []

        async def record(*_args, **_kwargs):
            commits_seen_at_cancel.append(self.session.commit.await_count)
            return True

        self.interview_svc.release_for_round = AsyncMock(side_effect=record)
        self._setup_behavioral_application()

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, cancel_interview=True)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.assertEqual(commits_seen_at_cancel, [0])
        self.session.commit.assert_awaited_once()

    async def test_change_stage_never_cancels_when_the_transition_is_illegal(self):
        """The advance is validated first, so a rejected transition must not
        have already deleted the candidate's meeting."""
        self._setup_behavioral_application()

        dto = StageChangeDto(
            to_stage=ApplicationStage.RECRUITER_SCREENING, cancel_interview=True
        )
        with self.assertRaises(ValueError):
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_not_awaited()

    async def test_set_round_cancels_the_left_rounds_meeting_when_asked(self):
        self._setup_behavioral_application(current_round=1)

        dto = RoundChangeDto(round=2, cancel_interview=True)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_awaited_once_with(
            self.session,
            10,
            ApplicationStage.BEHAVIORAL,
            1,
            2,
            via="round_advanced",
        )

    async def test_set_round_leaves_the_meeting_alone_when_not_asked(self):
        self._setup_behavioral_application(current_round=1)

        dto = RoundChangeDto(round=2)
        self.assertFalse(dto.cancel_interview)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_not_awaited()

    async def test_set_round_to_the_same_round_never_cancels(self):
        """Re-setting the current round leaves no round behind, so there is no
        stranded meeting to clean up -- the one still booked is the one the
        application continues to show."""
        self._setup_behavioral_application(current_round=2)

        dto = RoundChangeDto(round=2, cancel_interview=True)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_not_awaited()

    async def test_set_round_moving_backward_cancels_the_round_it_leaves(self):
        """Rescue lanes move an application back a round; the round being left
        is still `from_round`, whichever direction the move goes."""
        self._setup_behavioral_application(current_round=2)

        dto = RoundChangeDto(round=1, cancel_interview=True)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_awaited_once_with(
            self.session,
            10,
            ApplicationStage.BEHAVIORAL,
            2,
            2,
            via="round_advanced",
        )

    async def test_set_round_never_cancels_when_the_round_is_out_of_range(self):
        self._setup_behavioral_application(current_round=1)

        dto = RoundChangeDto(round=9, cancel_interview=True)
        with self.assertRaises(ValueError):
            await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_not_awaited()

    def _track_cancel_order(self):
        manager = MagicMock()
        manager.attach_mock(self.interview_svc.release_for_round, "release")
        manager.attach_mock(self.session.commit, "commit")
        manager.attach_mock(self.interview_svc.delete_calendar_events, "delete")
        return manager

    async def test_change_stage_deletes_the_calendar_event_only_after_commit(self):
        """Google mails the cancellation the moment the event is deleted, so it
        must not happen for a decision that could still roll back."""
        self._setup_behavioral_application(current_round=2)
        manager = self._track_cancel_order()

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, cancel_interview=True)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.assertEqual(
            [c[0] for c in manager.mock_calls], ["release", "commit", "delete"]
        )
        self.interview_svc.delete_calendar_events.assert_awaited_once_with(["evt-1"])

    async def test_change_stage_failing_after_the_release_deletes_no_event(self):
        self._setup_behavioral_application(current_round=2)
        self.app_repo.update = AsyncMock(side_effect=RuntimeError("db down"))

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, cancel_interview=True)
        with self.assertRaises(RuntimeError):
            await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.interview_svc.release_for_round.assert_awaited_once()
        self.session.commit.assert_not_awaited()
        self.interview_svc.delete_calendar_events.assert_not_awaited()

    async def test_change_stage_with_nothing_released_deletes_no_event(self):
        """No upcoming meeting on the round being left: nothing to delete."""
        self._setup_behavioral_application()
        self.interview_svc.release_for_round.return_value = None

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, cancel_interview=True)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.session.commit.assert_awaited_once()
        self.interview_svc.delete_calendar_events.assert_not_awaited()

    async def test_set_round_deletes_the_calendar_event_only_after_commit(self):
        self._setup_behavioral_application(current_round=1)
        manager = self._track_cancel_order()

        dto = RoundChangeDto(round=2, cancel_interview=True)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.assertEqual(
            [c[0] for c in manager.mock_calls], ["release", "commit", "delete"]
        )
        self.interview_svc.delete_calendar_events.assert_awaited_once_with(["evt-1"])

    async def test_set_round_failing_after_the_release_deletes_no_event(self):
        self._setup_behavioral_application(current_round=1)
        self.app_repo.update = AsyncMock(side_effect=RuntimeError("db down"))

        dto = RoundChangeDto(round=2, cancel_interview=True)
        with self.assertRaises(RuntimeError):
            await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.session.commit.assert_not_awaited()
        self.interview_svc.delete_calendar_events.assert_not_awaited()

    # Far from any real "now" in both directions, so these never turn into
    # time bombs.
    UPCOMING = datetime(2099, 8, 5, 21, 0, tzinfo=timezone.utc)
    STARTED = datetime(2000, 8, 5, 21, 0, tzinfo=timezone.utc)

    def _interview_row(
        self,
        application_id=10,
        stage=ApplicationStage.BEHAVIORAL,
        round=1,
        start_at=None,
    ):
        return SimpleNamespace(
            interview_id=900 + application_id,
            application_id=application_id,
            stage=stage,
            round=round,
            google_event_id=f"evt-{application_id}",
            meet_link=None,
            start_at=start_at or self.UPCOMING,
            end_at=(start_at or self.UPCOMING),
            timezone="America/Los_Angeles",
            scheduled_by=2,
        )

    async def test_change_stage_logs_stage_changed_activity(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = StageChangeDto(to_stage=ApplicationStage.TECH, assignee_id=42)
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_any_await(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={
                "fromStage": "recruiter_screening",
                "toStage": "tech",
                "assigneeId": 42,
            },
        )

    async def test_change_stage_reject_logs_reason_and_note_in_activity(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)

        dto = StageChangeDto(
            to_stage=ApplicationStage.REJECTED,
            reason=REJECT_REASONS[0],
            note="not a fit",
        )
        await self.service.change_stage(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_any_await(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={
                "fromStage": "tech",
                "toStage": "rejected",
                "reason": REJECT_REASONS[0],
                "note": "not a fit",
            },
        )

    async def test_reassign_logs_activity_with_from_and_to_assignee(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )
        existing = ApplicationAssignmentEntity(
            application_id=10,
            stage=ApplicationStage.TECH,
            round=1,
            assignee_id=7,
            assigned_by=2,
        )
        self.assignment_repo.get.return_value = existing

        # The real upsert overwrites the row get() returned, in place.
        async def overwrite(session, application_id, stage, round, assignee_id, by):
            existing.assignee_id = assignee_id
            existing.assigned_by = by
            return existing

        self.assignment_repo.upsert.side_effect = overwrite

        dto = ReassignDto(assignee_id=42)
        await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_awaited_once_with(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.reassigned",
            details={
                "stage": "tech",
                "round": 1,
                "fromAssigneeId": 7,
                "toAssigneeId": 42,
                "assigneeId": 42,
            },
        )

    async def test_reassign_logs_none_from_assignee_when_stage_was_unassigned(self):
        job = self._job(
            job_id=1, owner_ids=(2,), stages=("recruiter_screening", "tech")
        )
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = ReassignDto(assignee_id=42)
        await self.service.reassign(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_awaited_once_with(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.reassigned",
            details={
                "stage": "tech",
                "round": 1,
                "fromAssigneeId": None,
                "toAssigneeId": 42,
                "assigneeId": 42,
            },
        )

    async def test_set_round_logs_round_advanced_activity(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 3})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.user_permissions_repo.get_active_users_with_permission = AsyncMock(
            return_value=[self._user(user_id=42)]
        )

        dto = RoundChangeDto(round=2, assignee_id=42)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_awaited_once_with(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.round_advanced",
            details={
                "stage": "tech",
                "fromRound": 1,
                "toRound": 2,
                "assigneeId": 42,
            },
        )

    async def test_set_round_advance_without_evaluation_flags_activity(self):
        """Advancing a round with no confirmed evaluation for the round
        being left is allowed but marked in the audit log, mirroring
        change_stage's soft reminder."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 3})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = RoundChangeDto(round=2)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.evaluation_repo.has_confirmed.assert_awaited_once_with(
            self.session, 10, ApplicationStage.TECH, 1
        )
        self.record_event.assert_awaited_once_with(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.round_advanced",
            details={
                "stage": "tech",
                "fromRound": 1,
                "toRound": 2,
                "advancedWithoutEvaluation": True,
            },
        )

    async def test_set_round_advance_with_evaluation_leaves_no_flag(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 3})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = True

        dto = RoundChangeDto(round=2)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.record_event.assert_awaited_once_with(
            self.session,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.round_advanced",
            details={"stage": "tech", "fromRound": 1, "toRound": 2},
        )

    async def test_set_round_backward_move_never_checks_evaluations(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("tech",), rounds={"tech": 3})
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.TECH
        )
        application.current_round = 3
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.has_confirmed.return_value = False

        dto = RoundChangeDto(round=1)
        await self.service.set_round(self.session, self._ctx(user_id=2), 10, dto)

        self.evaluation_repo.has_confirmed.assert_not_awaited()
        details = self.record_event.await_args.kwargs["details"]
        self.assertNotIn("advancedWithoutEvaluation", details)

    # -- get_application_activity --

    # -- Internal colleagues are named by their preferred name; the candidate
    # -- on the application is named legally.

    async def test_get_board_names_the_reviewer_by_their_preferred_name(self):
        job = self._job(
            job_id=1,
            owner_ids=(2,),
            stages=("recruiter_screening",),
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.app_repo.list_by_job = AsyncMock(
            return_value=[(app, self._user(user_id=3))]
        )
        self.assignment_repo.list_by_application_ids = AsyncMock(
            return_value=[
                self._assignment(10, ApplicationStage.RECRUITER_SCREENING, 1, 42)
            ]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=42, first="Robert", last="Smith", preferred="Bob")
            ]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertEqual(
            result["stages"]["recruiter_screening"]["items"][0].reviewer_name,
            "Bob",
        )

    async def test_get_board_names_the_applicant_by_their_legal_name(self):
        """The candidate's preferred name never replaces their legal name."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("recruiter_screening",))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        applicant = self._user(
            user_id=3, first="Ada", last="Lovelace", preferred="Addy"
        )
        self.app_repo.list_by_job = AsyncMock(return_value=[(app, applicant)])
        self.assignment_repo.list_by_application_ids = AsyncMock(return_value=[])
        self.users_repo.get_all_by_ids = AsyncMock(return_value=[])

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertEqual(
            result["stages"]["recruiter_screening"]["items"][0].applicant_name,
            "Ada Lovelace",
        )

    async def test_get_application_detail_names_the_applicant_by_their_legal_name(
        self,
    ):
        """Detail agrees with the board: the candidate keeps their legal name."""
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        applicant = self._user(
            user_id=3, first="Ada", last="Lovelace", preferred="Addy"
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {
                3: applicant,
                2: self._user(user_id=2),
            }.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.applicant_name, "Ada Lovelace")

    # -- An applicant whose account has no name (an email-code sign-in) is
    # -- named by what they typed into their latest application, else by id.

    def _nameless(self, user_id=3):
        return self._user(user_id=user_id, first="", last="", preferred="Addy")

    def _typed(self, user_id=3):
        self.sub_repo.get_latest_personal_by_user_ids = AsyncMock(
            return_value={user_id: {"firstName": "Typed", "lastName": "Applicant"}}
        )

    async def _board_with(self, *rows):
        job = self._job(job_id=1, owner_ids=(2,), stages=("recruiter_screening",))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.list_by_job = AsyncMock(return_value=list(rows))
        self.assignment_repo.list_by_application_ids = AsyncMock(return_value=[])
        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)
        return result["stages"]["recruiter_screening"]["items"]

    async def test_get_board_names_a_nameless_applicant_by_what_they_typed(self):
        named = self._user(user_id=4, first="Ada", last="Lovelace")
        self._typed(3)

        items = await self._board_with(
            (self._application(application_id=10, user_id=3), self._nameless(3)),
            (self._application(application_id=11, user_id=4), named),
        )

        names = {item.id: item.applicant_name for item in items}
        self.assertEqual(names, {10: "Typed Applicant", 11: "Ada Lovelace"})
        # One query, for the nameless applicant only.
        self.sub_repo.get_latest_personal_by_user_ids.assert_awaited_once_with(
            self.session, [3]
        )

    async def test_get_board_names_an_applicant_who_typed_nothing_by_user_id(self):
        items = await self._board_with((
            self._application(application_id=10, user_id=3),
            self._nameless(3),
        ))

        self.assertEqual(items[0].applicant_name, "User 3")

    async def test_get_board_skips_the_submission_query_when_everyone_has_a_name(
        self,
    ):
        await self._board_with(
            (
                self._application(application_id=10, user_id=3),
                self._user(user_id=3, first="Ada", last="Lovelace"),
            ),
            (
                self._application(application_id=11, user_id=4),
                self._user(user_id=4, first="Grace", last="Hopper"),
            ),
        )

        self.sub_repo.get_latest_personal_by_user_ids.assert_not_awaited()

    async def test_search_applicants_names_a_nameless_applicant_by_what_they_typed(
        self,
    ):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(2,))]
        )
        application, _ = self._hit_row(application_id=10, job_id=1, user_id=5)
        self.app_repo.search_latest_by_jobs = AsyncMock(
            return_value=[(application, self._nameless(5))]
        )
        self._typed(5)

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "typed", job_id=1
        )

        self.assertEqual(result["hits"][0].applicant_name, "Typed Applicant")

    async def test_search_applicants_names_an_applicant_who_typed_nothing_by_id(self):
        self.job_repo.list_all = AsyncMock(
            return_value=[self._job(job_id=1, owner_ids=(2,))]
        )
        application, _ = self._hit_row(application_id=10, job_id=1, user_id=5)
        self.app_repo.search_latest_by_jobs = AsyncMock(
            return_value=[(application, self._nameless(5))]
        )

        result = await self.service.search_applicants(
            self.session, self._ctx(user_id=2), "user", job_id=1
        )

        self.assertEqual(result["hits"][0].applicant_name, "User 5")

    async def _detail_for(self, applicant):
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {
                3: applicant,
                2: self._user(user_id=2),
            }.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        return await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

    async def test_get_application_detail_names_a_nameless_applicant_by_what_they_typed(
        self,
    ):
        self._typed(3)

        result = await self._detail_for(self._nameless(3))

        self.assertEqual(result.applicant_name, "Typed Applicant")

    async def test_get_application_detail_names_an_applicant_who_typed_nothing_by_id(
        self,
    ):
        result = await self._detail_for(self._nameless(3))

        self.assertEqual(result.applicant_name, "User 3")

    async def test_get_application_detail_names_interview_staff_by_preferred_name(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        applicant = self._user(user_id=3, first="C", last="D")
        assignee = self._user(
            user_id=42, first="Ivy", last="Interviewer", preferred="Iv"
        )
        scheduler = self._user(
            user_id=2, first="Rae", last="Recruiter", preferred="Ray"
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        assignment = MagicMock()
        assignment.assignee_id = 42
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {
                3: applicant,
                42: assignee,
                2: scheduler,
            }.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.interview_repo.get.return_value = SimpleNamespace(
            interview_id=77,
            stage=ApplicationStage.BEHAVIORAL,
            round=1,
            start_at=datetime(2026, 8, 5, 21, 0, tzinfo=timezone.utc),
            end_at=datetime(2026, 8, 5, 21, 45, tzinfo=timezone.utc),
            meet_link="https://meet.example/abc",
            scheduled_by=2,
        )

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.interview.assignee_name, "Iv")
        self.assertEqual(result.interview.scheduled_by_name, "Ray")

    async def test_get_application_activity_names_the_actor_by_preferred_name(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.event_repo.list_by_subject = AsyncMock(
            return_value=[
                SimpleNamespace(
                    event_id=1,
                    subject_type="application",
                    subject_id=10,
                    actor_id=42,
                    event_type="recruiting.stage_changed",
                    details={"toStage": "tech"},
                    created_at=datetime(2026, 7, 4, 12, 0, 0),
                )
            ]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(
                    user_id=42, first="Ivan", last="Interviewer", preferred="Van"
                )
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].actor_name, "Van")

    async def test_list_comments_names_author_and_mentions_by_preferred_name(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.comment_repo.list_by_application = AsyncMock(
            return_value=[
                SimpleNamespace(
                    comment_id=1,
                    application_id=10,
                    author_id=42,
                    body="cc @[7]",
                    created_at=datetime(2026, 7, 7, 12, 0, 0),
                )
            ]
        )
        self.comment_mention_repo.get_by_comment_ids = AsyncMock(
            return_value=[SimpleNamespace(comment_id=1, mentioned_user_id=7)]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(
                    user_id=42, first="Ivan", last="Interviewer", preferred="Van"
                ),
                self._user(user_id=7, first="Eve", last="Evaluator", preferred="Evie"),
            ]
        )

        result = await self.service.list_comments(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].author_name, "Van")
        self.assertEqual(result[0].mentions[0].name, "Evie")

    async def test_add_comment_names_the_author_by_their_preferred_name(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.comment_repo.create = AsyncMock(
            return_value=SimpleNamespace(
                comment_id=5,
                application_id=10,
                author_id=2,
                body="Great candidate.",
                created_at=datetime(2026, 7, 7, 12, 0, 0),
            )
        )
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(
                user_id=2, first="Owen", last="Owner", preferred="Oz"
            )
        )

        result = await self.service.add_comment(
            self.session,
            self._ctx(user_id=2),
            10,
            CommentCreateDto(body="Great candidate."),
        )

        self.assertEqual(result.author_name, "Oz")

    async def test_list_mentionable_users_names_them_by_preferred_name(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=7)
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner", preferred="Oz"),
                self._user(user_id=7, first="Eve", last="Evaluator"),
            ]
        )

        result = await self.service.list_mentionable_users(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual([m.name for m in result], ["Eve Evaluator", "Oz"])

    async def test_resolve_mentioned_users_names_them_by_preferred_name(self):
        """@-mention chips name colleagues the same way comments do."""
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=7, first="Eve", last="Evaluator", preferred="Evie")
            ]
        )
        names = await self.service._resolve_mentioned_users(self.session, [7])

        self.assertEqual(names[0].name, "Evie")

    # -- A colleague with no name (an email-code account) is named User <id>
    # -- instead of an empty string, which the pages would hide.

    async def test_get_board_names_a_reviewer_with_no_name_by_user_id(self):
        job = self._job(job_id=1, owner_ids=(2,), stages=("recruiter_screening",))
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        app = self._application(
            application_id=10, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.app_repo.list_by_job = AsyncMock(
            return_value=[(app, self._user(user_id=3))]
        )
        self.assignment_repo.list_by_application_ids = AsyncMock(
            return_value=[
                self._assignment(10, ApplicationStage.RECRUITER_SCREENING, 1, 276)
            ]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=276, first="", last="")]
        )

        result = await self.service.get_board(self.session, self._ctx(user_id=2), 1)

        self.assertEqual(
            result["stages"]["recruiter_screening"]["items"][0].reviewer_name,
            "User 276",
        )

    async def test_get_application_detail_names_interview_staff_with_no_name_by_id(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,), stages=("behavioral",))
        application = self._application(
            application_id=10, job_id=1, user_id=3, stage=ApplicationStage.BEHAVIORAL
        )
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        assignment = MagicMock()
        assignment.assignee_id = 276
        self.assignment_repo.get.return_value = assignment
        self.users_repo.get_user_by_user_id = AsyncMock(
            side_effect=lambda _session, uid: {
                3: self._user(user_id=3, first="C", last="D"),
                276: self._user(user_id=276, first="", last=""),
                2: self._user(user_id=2, first=None, last=None),
            }.get(uid)
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.interview_repo.get.return_value = SimpleNamespace(
            interview_id=77,
            stage=ApplicationStage.BEHAVIORAL,
            round=1,
            start_at=datetime(2026, 8, 5, 21, 0, tzinfo=timezone.utc),
            end_at=datetime(2026, 8, 5, 21, 45, tzinfo=timezone.utc),
            meet_link="https://meet.example/abc",
            scheduled_by=2,
        )

        result = await self.service.get_application_detail(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.interview.assignee_name, "User 276")
        self.assertEqual(result.interview.scheduled_by_name, "User 2")

    async def test_get_application_activity_names_people_with_no_name_by_user_id(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.event_repo.list_by_subject = AsyncMock(
            return_value=[
                SimpleNamespace(
                    event_id=1,
                    subject_type="application",
                    subject_id=10,
                    actor_id=276,
                    event_type="recruiting.stage_changed",
                    details={"toStage": "tech", "assigneeId": 277},
                    created_at=datetime(2026, 7, 4, 12, 0, 0),
                )
            ]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=276, first="", last=""),
                self._user(user_id=277, first="", last=""),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].actor_name, "User 276")
        self.assertEqual(result[0].details["assigneeName"], "User 277")

    async def test_list_comments_names_author_and_mention_with_no_name_by_id(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.comment_repo.list_by_application = AsyncMock(
            return_value=[
                SimpleNamespace(
                    comment_id=1,
                    application_id=10,
                    author_id=276,
                    body="cc @[277]",
                    created_at=datetime(2026, 7, 7, 12, 0, 0),
                )
            ]
        )
        self.comment_mention_repo.get_by_comment_ids = AsyncMock(
            return_value=[SimpleNamespace(comment_id=1, mentioned_user_id=277)]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=276, first="", last=""),
                self._user(user_id=277, first="", last=""),
            ]
        )

        result = await self.service.list_comments(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].author_name, "User 276")
        self.assertEqual(result[0].mentions[0].name, "User 277")

    async def test_add_comment_names_an_author_with_no_name_by_user_id(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.comment_repo.create = AsyncMock(
            return_value=SimpleNamespace(
                comment_id=5,
                application_id=10,
                author_id=2,
                body="Great candidate.",
                created_at=datetime(2026, 7, 7, 12, 0, 0),
            )
        )
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="", last="")
        )

        result = await self.service.add_comment(
            self.session,
            self._ctx(user_id=2),
            10,
            CommentCreateDto(body="Great candidate."),
        )

        self.assertEqual(result.author_name, "User 2")

    async def test_list_mentionable_users_names_one_with_no_name_by_user_id(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=276)
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=276, first="", last=""),
            ]
        )

        result = await self.service.list_mentionable_users(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual([m.name for m in result], ["Owen Owner", "User 276"])

    async def test_get_application_activity_returns_dtos_with_resolved_actor_names(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=42,
            event_type="recruiting.stage_changed",
            details={"toStage": "tech"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=42, first="Ivan", last="Interviewer")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, 1)
        self.assertEqual(result[0].event_type, "recruiting.stage_changed")
        self.assertEqual(result[0].details, {"toStage": "tech"})
        self.assertEqual(result[0].actor_id, 42)
        self.assertEqual(result[0].actor_name, "Ivan Interviewer")

    async def test_get_application_activity_unresolved_actor_falls_back_to_user_id(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=99,
            event_type="recruiting.stage_changed",
            details={},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(return_value=[])

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].actor_name, "User 99")

    async def test_get_application_activity_resolves_assignee_name_for_stage_changed(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={
                "fromStage": "recruiter_screening",
                "toStage": "tech",
                "assigneeId": 42,
            },
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_resolves_assignee_name_for_round_advanced(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.round_advanced",
            details={"stage": "tech", "fromRound": 1, "toRound": 2, "assigneeId": 42},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_resolves_assignee_name_for_auto_assigned(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=3,
            event_type="recruiting.auto_assigned",
            details={"stage": "recruiter_screening", "assigneeId": 42},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=3, first="Alice", last="Smith"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].actor_name, "Alice Smith")
        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_resolves_both_names_for_reassigned(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.reassigned",
            details={
                "stage": "tech",
                "round": 1,
                "fromAssigneeId": 7,
                "toAssigneeId": 42,
                "assigneeId": 42,
            },
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=7, first="Eve", last="Evaluator"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["fromAssigneeName"], "Eve Evaluator")
        self.assertEqual(result[0].details["toAssigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_resolves_assignee_name_for_interview_scheduled(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.interview_scheduled",
            details={
                "stage": "behavioral",
                "round": 1,
                "assigneeId": 42,
                "startAt": "2026-08-05T21:00:00+00:00",
                "endAt": "2026-08-05T21:45:00+00:00",
                "timezone": "America/Los_Angeles",
                "googleEventId": "evt-1",
            },
            created_at=datetime(2026, 8, 5, 20, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_resolves_assignee_name_for_interview_cancelled(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.interview_cancelled",
            details={
                "stage": "behavioral",
                "round": 1,
                "assigneeId": 42,
                "startAt": "2026-08-05T21:00:00+00:00",
                "endAt": "2026-08-05T21:45:00+00:00",
                "timezone": "America/Los_Angeles",
                "googleEventId": "evt-1",
            },
            created_at=datetime(2026, 8, 5, 20, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_resolves_both_names_for_interview_updated(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.interview_updated",
            details={
                "stage": "behavioral",
                "round": 1,
                "assigneeId": 42,
                "startAt": "2026-08-06T22:00:00+00:00",
                "endAt": "2026-08-06T22:45:00+00:00",
                "timezone": "America/Los_Angeles",
                "googleEventId": "evt-1",
                "fromStartAt": "2026-08-05T21:00:00+00:00",
                "fromEndAt": "2026-08-05T21:45:00+00:00",
                "fromAssigneeId": 7,
            },
            created_at=datetime(2026, 8, 6, 21, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=7, first="Eve", last="Evaluator"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")
        self.assertEqual(result[0].details["fromAssigneeName"], "Eve Evaluator")

    async def test_get_application_activity_interview_updated_null_from_assignee_omits_from_name(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.interview_updated",
            details={
                "stage": "behavioral",
                "round": 1,
                "assigneeId": 42,
                "startAt": "2026-08-06T22:00:00+00:00",
                "endAt": "2026-08-06T22:45:00+00:00",
                "timezone": "America/Los_Angeles",
                "googleEventId": "evt-1",
                "fromStartAt": "2026-08-05T21:00:00+00:00",
                "fromEndAt": "2026-08-05T21:45:00+00:00",
                "fromAssigneeId": None,
            },
            created_at=datetime(2026, 8, 6, 21, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertNotIn("fromAssigneeName", result[0].details)
        self.assertEqual(result[0].details["assigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_reassigned_null_from_assignee_omits_from_name(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.reassigned",
            details={
                "stage": "tech",
                "round": 1,
                "fromAssigneeId": None,
                "toAssigneeId": 42,
                "assigneeId": 42,
            },
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertNotIn("fromAssigneeName", result[0].details)
        self.assertEqual(result[0].details["toAssigneeName"], "Ivan Interviewer")

    async def test_get_application_activity_unresolved_assignee_falls_back_to_user_id(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details={"fromStage": "tech", "toStage": "offer", "assigneeId": 999},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["assigneeName"], "User 999")

    async def test_get_application_activity_does_not_mutate_stored_row_details(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        original_details = {
            "fromStage": "recruiter_screening",
            "toStage": "tech",
            "assigneeId": 42,
        }
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.stage_changed",
            details=original_details,
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=42, first="Ivan", last="Interviewer"),
            ]
        )

        await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertNotIn("assigneeName", original_details)
        self.assertEqual(
            original_details,
            {
                "fromStage": "recruiter_screening",
                "toStage": "tech",
                "assigneeId": 42,
            },
        )

    async def test_activity_resolves_screen_rule_label(self):
        job = self._job(job_id=1, owner_ids=(2,))
        job.screen_rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {
                        "source": "email_domain",
                        "operator": "not_in",
                        "value": ["google.com"],
                    },
                    "action": "reject",
                }
            ]
        }
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.auto_rejected",
            details={"reason": "screen_rule", "ruleId": "r1"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            result[0].details["ruleLabel"], "email domain not in google.com"
        )

    async def test_activity_labels_internal_account_rule(self):
        job = self._job(job_id=1, owner_ids=(2,))
        job.screen_rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {"source": "internal_account"},
                    "action": "reject",
                }
            ]
        }
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.auto_rejected",
            details={"reason": "screen_rule", "ruleId": "r1"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            result[0].details["ruleLabel"], "applicant is an internal account"
        )

    async def test_activity_screen_rule_label_falls_back_when_rule_removed(self):
        job = self._job(job_id=1, owner_ids=(2,))
        job.screen_rules = {"rules": []}
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.auto_rejected",
            details={"reason": "screen_rule", "ruleId": "r9"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            result[0].details["ruleLabel"], "rule r9 (no longer configured)"
        )

    async def test_activity_screen_rule_label_uses_question_text(self):
        """An answer rule names its question by text, not by internal id."""
        job = self._job(job_id=1, owner_ids=(2,))
        job.form_schema = {
            "questions": [
                {
                    "id": "q1",
                    "label": "Are you legally authorized to work in the US?",
                }
            ]
        }
        job.screen_rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {
                        "source": "answer",
                        "questionId": "q1",
                        "operator": "equals",
                        "value": "No",
                    },
                    "action": "reject",
                }
            ]
        }
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.auto_rejected",
            details={"reason": "screen_rule", "ruleId": "r1"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            result[0].details["ruleLabel"],
            "answer to 'Are you legally authorized to work in the US?' equals No",
        )

    async def test_activity_screen_rule_label_falls_back_when_question_removed(self):
        """A question dropped by a later revision degrades to its raw id."""
        job = self._job(job_id=1, owner_ids=(2,))
        job.form_schema = {"questions": []}
        job.screen_rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {
                        "source": "answer",
                        "questionId": "q_gone",
                        "operator": "equals",
                        "value": "No",
                    },
                    "action": "reject",
                }
            ]
        }
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.auto_rejected",
            details={"reason": "screen_rule", "ruleId": "r1"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["ruleLabel"], "answer to 'q_gone' equals No")

    async def test_activity_screen_rule_label_survives_missing_form_schema(self):
        """A job with no form_schema at all must not raise."""
        job = self._job(job_id=1, owner_ids=(2,))
        job.form_schema = None
        job.screen_rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {
                        "source": "answer",
                        "questionId": "q1",
                        "operator": "equals",
                        "value": "No",
                    },
                    "action": "reject",
                }
            ]
        }
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.auto_rejected",
            details={"reason": "screen_rule", "ruleId": "r1"},
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].details["ruleLabel"], "answer to 'q1' equals No")

    async def test_activity_resolves_auto_hire_label(self):
        job = self._job(job_id=1, owner_ids=(2,))
        job.screen_rules = {
            "rules": [
                {
                    "id": "r2",
                    "condition": {
                        "source": "answer",
                        "questionId": "q_experience",
                        "operator": "equals",
                        "value": "senior",
                    },
                    "action": "auto_hire",
                }
            ]
        }
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            event_id=1,
            subject_type="application",
            subject_id=10,
            actor_id=2,
            event_type="recruiting.application_submitted",
            details={
                "stage": "hired",
                "screenAutoHireRuleId": "r2",
            },
            created_at=datetime(2026, 7, 4, 12, 0, 0),
        )
        self.event_repo.list_by_subject = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.get_application_activity(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            result[0].details["screenAutoHireRuleLabel"],
            "answer to 'q_experience' equals senior",
        )

    async def test_get_application_activity_non_owner_gets_collapsed_not_found_message(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)

        with self.assertRaises(ValueError):
            await self.service.get_application_activity(
                self.session, self._ctx(user_id=99), 10
            )

        self.event_repo.list_by_subject.assert_not_awaited()

    async def test_get_application_activity_assignee_who_is_not_owner_still_raises(
        self,
    ):
        """Timeline is owner-only, unlike get_application_detail/get_resume —
        the current-stage assignee alone must not be able to read it."""
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = ApplicationAssignmentEntity(
            application_id=10,
            stage=application.stage,
            round=1,
            assignee_id=99,
            assigned_by=2,
        )

        with self.assertRaises(ValueError):
            await self.service.get_application_activity(
                self.session, self._ctx(user_id=99), 10
            )

    # -- list_comments / add_comment --

    async def test_list_comments_returns_dtos_with_resolved_author_names(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            comment_id=1,
            application_id=10,
            author_id=42,
            body="Looks strong.",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.list_by_application = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=42, first="Ivan", last="Interviewer")]
        )

        result = await self.service.list_comments(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, 1)
        self.assertEqual(result[0].body, "Looks strong.")
        self.assertEqual(result[0].author_id, 42)
        self.assertEqual(result[0].author_name, "Ivan Interviewer")

    async def test_list_comments_unresolved_author_falls_back_to_user_id(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            comment_id=1,
            application_id=10,
            author_id=99,
            body="Hi.",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.list_by_application = AsyncMock(return_value=[row])
        self.users_repo.get_all_by_ids = AsyncMock(return_value=[])

        result = await self.service.list_comments(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result[0].author_name, "User 99")

    async def test_list_comments_succeeds_for_current_stage_assignee(self):
        """Unlike get_application_activity, the current-stage assignee (not
        just the owner) can read comments -- same access as
        get_application_detail."""
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10,
            job_id=1,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=2)
        self.comment_repo.list_by_application = AsyncMock(return_value=[])

        result = await self.service.list_comments(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result, [])

    async def test_list_comments_non_owner_non_assignee_gets_collapsed_not_found_message(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None

        with self.assertRaises(ValueError) as ctx:
            await self.service.list_comments(self.session, self._ctx(user_id=99), 10)
        self.assertEqual(str(ctx.exception), "application 10 not found")
        self.comment_repo.list_by_application.assert_not_awaited()

    async def test_add_comment_persists_and_returns_dto_with_authors_own_name(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="Great candidate.",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Owen", last="Owner")
        )

        dto = CommentCreateDto(body="Great candidate.")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.comment_repo.create.assert_awaited_once_with(
            self.session, 10, 2, "Great candidate."
        )
        self.assertEqual(result.id, 5)
        self.assertEqual(result.body, "Great candidate.")
        self.assertEqual(result.author_id, 2)
        self.assertEqual(result.author_name, "Owen Owner")
        self.session.commit.assert_awaited_once()

    async def test_add_comment_succeeds_for_current_stage_assignee(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10,
            job_id=1,
            stage=ApplicationStage.RECRUITER_SCREENING,
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=2)
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="On it.",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Eve", last="Evaluator")
        )

        dto = CommentCreateDto(body="On it.")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.assertEqual(result.author_name, "Eve Evaluator")

    async def test_add_comment_non_owner_non_assignee_gets_collapsed_not_found_message(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None

        dto = CommentCreateDto(body="Sneaking in.")
        with self.assertRaises(ValueError) as ctx:
            await self.service.add_comment(self.session, self._ctx(user_id=99), 10, dto)
        self.assertEqual(str(ctx.exception), "application 10 not found")
        self.comment_repo.create.assert_not_awaited()

    async def test_add_comment_valid_mention_creates_row_and_keeps_token(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=7)
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="ping @[7]",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Owen", last="Owner")
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=7, first="Eve", last="Evaluator")]
        )

        dto = CommentCreateDto(body="ping @[7]")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.comment_repo.create.assert_awaited_once_with(
            self.session, 10, 2, "ping @[7]"
        )
        self.comment_mention_repo.create_mentions.assert_awaited_once_with(
            self.session, 5, [7]
        )
        self.assertEqual(len(result.mentions), 1)
        self.assertEqual(result.mentions[0].user_id, 7)
        self.assertEqual(result.mentions[0].name, "Eve Evaluator")

    async def test_add_comment_mention_of_unauthorized_id_is_stripped(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="ping ",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Owen", last="Owner")
        )

        dto = CommentCreateDto(body="ping @[999]")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.comment_repo.create.assert_awaited_once_with(self.session, 10, 2, "ping ")
        self.comment_mention_repo.create_mentions.assert_not_awaited()
        self.assertEqual(result.mentions, [])

    async def test_add_comment_mention_of_a_deactivated_user_is_stripped(self):
        """The same treatment an unauthorized id gets, for the same reason.

        Both paths read ``_mentionable_user_ids``, so filtering it covers the
        picker and the submitted token together -- a hand-written token cannot
        reach somebody the dropdown refuses to offer. The comment still posts,
        visibly without the mention, rather than silently accepting an @ that
        would reach nobody.
        """
        job = self._job(job_id=1, owner_ids=(2, 3))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        self.users_repo.filter_reachable_ids = AsyncMock(return_value={2})
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="ping ",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Owen", last="Owner")
        )

        dto = CommentCreateDto(body="ping @[3]")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.comment_repo.create.assert_awaited_once_with(self.session, 10, 2, "ping ")
        self.comment_mention_repo.create_mentions.assert_not_awaited()
        self.assertEqual(result.mentions, [])
        self.record_event.assert_not_awaited()

    async def test_add_comment_body_that_is_only_an_invalid_mention_is_rejected(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None

        dto = CommentCreateDto(body="@[999]")
        with self.assertRaises(ValueError) as ctx:
            await self.service.add_comment(self.session, self._ctx(user_id=2), 10, dto)

        self.assertEqual(str(ctx.exception), "comment text is required")
        self.comment_repo.create.assert_not_awaited()
        self.comment_mention_repo.create_mentions.assert_not_awaited()

    async def test_add_comment_duplicate_mention_of_same_user_creates_one_row(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="@[2] and @[2] again",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Owen", last="Owner")
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        dto = CommentCreateDto(body="@[2] and @[2] again")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.comment_mention_repo.create_mentions.assert_awaited_once_with(
            self.session, 5, [2]
        )
        self.assertEqual(len(result.mentions), 1)

    async def test_add_comment_no_mention_syntax_behaves_as_before(self):
        """Regression: a plain comment is untouched by the mention parser."""
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="Great candidate.",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Owen", last="Owner")
        )

        dto = CommentCreateDto(body="Great candidate.")
        result = await self.service.add_comment(
            self.session, self._ctx(user_id=2), 10, dto
        )

        self.comment_mention_repo.create_mentions.assert_not_awaited()
        self.assertEqual(result.mentions, [])

    async def test_add_comment_notifies_each_mentioned_user(self):
        job = self._job(job_id=1, owner_ids=(9, 7))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get = AsyncMock(return_value=None)
        comment_row = MagicMock(
            comment_id=100,
            application_id=10,
            author_id=9,
            body="hi @[7]",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=comment_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=9)
        )

        dto = CommentCreateDto(body="hi @[7]")
        await self.service.add_comment(self.session, self._ctx(user_id=9), 10, dto)

        self.record_event.assert_awaited_once()
        kwargs = self.record_event.await_args.kwargs
        self.assertEqual(kwargs["event_type"], "recruiting.mentioned")
        self.assertEqual(kwargs["subject_id"], 10)
        self.assertEqual(kwargs["actor_id"], 9)
        self.assertEqual(kwargs["details"]["mentionedIds"], [7])
        self.assertEqual(kwargs["details"]["commentId"], 100)

    async def test_add_comment_records_the_notification_inside_the_transaction(self):
        # Same setup as test_add_comment_notifies_each_mentioned_user.
        job = self._job(job_id=1, owner_ids=(9, 7))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get = AsyncMock(return_value=None)
        comment_row = MagicMock(
            comment_id=100,
            application_id=10,
            author_id=9,
            body="hi @[7]",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=comment_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=9)
        )

        dto = CommentCreateDto(body="hi @[7]")
        await self.service.add_comment(self.session, self._ctx(user_id=9), 10, dto)

        self.record_event.assert_awaited()
        self.assertEqual(self.call_order[-1], "commit")
        self.assertIn("record", self.call_order[:-1])

    async def test_add_comment_skips_self_mention(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get = AsyncMock(return_value=None)
        comment_row = MagicMock(
            comment_id=100,
            application_id=10,
            author_id=9,
            body="hi @[9]",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=comment_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=9)
        )

        dto = CommentCreateDto(body="hi @[9]")
        await self.service.add_comment(self.session, self._ctx(user_id=9), 10, dto)

        self.notification_repo.create.assert_not_awaited()

    async def test_list_comments_includes_resolved_mentions(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        row = SimpleNamespace(
            comment_id=1,
            application_id=10,
            author_id=42,
            body="cc @[7]",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.list_by_application = AsyncMock(return_value=[row])
        self.comment_mention_repo.get_by_comment_ids = AsyncMock(
            return_value=[SimpleNamespace(comment_id=1, mentioned_user_id=7)]
        )
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=42, first="Ivan", last="Interviewer"),
                self._user(user_id=7, first="Eve", last="Evaluator"),
            ]
        )

        result = await self.service.list_comments(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(len(result[0].mentions), 1)
        self.assertEqual(result[0].mentions[0].user_id, 7)
        self.assertEqual(result[0].mentions[0].name, "Eve Evaluator")

    # -- list_mentionable_users --

    async def test_list_mentionable_users_returns_owners_and_current_assignee(self):
        job = self._job(job_id=1, owner_ids=(2, 3))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=7)
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[
                self._user(user_id=2, first="Owen", last="Owner"),
                self._user(user_id=3, first="Ozzy", last="Owner"),
                self._user(user_id=7, first="Eve", last="Evaluator"),
            ]
        )

        result = await self.service.list_mentionable_users(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual({u.user_id for u in result}, {2, 3, 7})

    async def test_list_mentionable_users_no_assignee_returns_owners_only(self):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.list_mentionable_users(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual({u.user_id for u in result}, {2})

    async def test_list_mentionable_users_excludes_deactivated_and_blocked(self):
        """An owner who can no longer sign in is not offered as a mention.

        Ownership lives in the job's pipeline_config and is not rewritten when
        an account is turned off, so the raw candidate set still names them.
        Offering the pick would let somebody @ a person who can neither read
        the comment nor be notified about it.
        """
        job = self._job(job_id=1, owner_ids=(2, 3))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = MagicMock(assignee_id=7)
        self.users_repo.filter_reachable_ids = AsyncMock(return_value={2})
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=2, first="Owen", last="Owner")]
        )

        result = await self.service.list_mentionable_users(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual({u.user_id for u in result}, {2})
        self.users_repo.get_all_by_ids.assert_awaited_once_with(self.session, [2])

    async def test_list_mentionable_users_non_owner_non_assignee_gets_collapsed_not_found_message(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(2,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None

        with self.assertRaises(ValueError) as ctx:
            await self.service.list_mentionable_users(
                self.session, self._ctx(user_id=99), 10
            )
        self.assertEqual(str(ctx.exception), "application 10 not found")

    async def test_list_comments_succeeds_for_read_all_non_owner_non_assignee(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        self.comment_repo.list_by_application = AsyncMock(return_value=[])
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.list_comments(self.session, ctx, 10)

        self.assertEqual(result, [])

    async def test_add_comment_succeeds_for_read_all_non_owner_non_assignee(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(
            application_id=10, job_id=1, stage=ApplicationStage.RECRUITER_SCREENING
        )
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        created_row = SimpleNamespace(
            comment_id=5,
            application_id=10,
            author_id=2,
            body="On it.",
            created_at=datetime(2026, 7, 7, 12, 0, 0),
        )
        self.comment_repo.create = AsyncMock(return_value=created_row)
        self.users_repo.get_user_by_user_id = AsyncMock(
            return_value=self._user(user_id=2, first="Hank", last="HR")
        )
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        dto = CommentCreateDto(body="On it.")
        result = await self.service.add_comment(self.session, ctx, 10, dto)

        self.assertEqual(result.author_name, "Hank HR")

    async def test_list_mentionable_users_succeeds_for_read_all_non_owner_non_assignee(
        self,
    ):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.assignment_repo.get.return_value = None
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=9, first="Owen", last="Owner")]
        )
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.list_mentionable_users(self.session, ctx, 10)

        self.assertEqual({u.user_id for u in result}, {9})

    async def test_get_application_activity_succeeds_for_read_all_non_owner(self):
        job = self._job(job_id=1, owner_ids=(9,))
        application = self._application(application_id=10, job_id=1, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=application)
        self.job_repo.get_by_job_id = AsyncMock(return_value=job)
        self.users_repo.get_all_by_ids = AsyncMock(return_value=[])
        self.event_repo.list_by_subject.return_value = []
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=2,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.get_application_activity(self.session, ctx, 10)

        self.assertEqual(result, [])
        self.event_repo.list_by_subject.assert_awaited_once_with(
            self.session, "application", 10
        )

    # -- get_other_applications --

    async def test_get_other_applications_returns_every_sibling_application(self):
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
        )
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(len(result.other_jobs), 1)
        self.assertEqual(result.other_jobs[0].application.id, 11)
        self.assertEqual(result.other_jobs[0].job_title, "Job 2")
        self.app_repo.list_by_user.assert_awaited_once_with(self.session, 3)

    async def test_other_application_carries_its_own_job_form_schema(self):
        """Another application's answers can be labeled with its own job's
        form -- it belongs to a job the detail page's own form_schema knows
        nothing about."""
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        schema = {
            "questions": [{"id": "q9", "type": "short_text", "label": "Availability?"}]
        }
        other_job.form_schema = schema
        entry_app = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
        )
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(result.other_jobs[0].form_schema, schema)

    async def test_get_other_applications_routes_same_job_prior_attempt_to_history(
        self,
    ):
        """A prior rejected attempt on the SAME job is history for the
        detail page, not the cross-posting panel — it must never appear in
        ``other_jobs`` even though list_by_user returns every attempt ever
        made. It surfaces instead in ``previous_same_job``."""
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        rejected_same_job = self._application(
            application_id=9,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        entry_app = self._application(
            application_id=10,
            job_id=1,
            user_id=3,
        )
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[
                (rejected_same_job, entry_job),
                (entry_app, entry_job),
                (other_app, other_job),
            ]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual([r.application.id for r in result.other_jobs], [11])
        self.assertEqual([r.application.id for r in result.previous_same_job], [9])

    async def test_aggregate_splits_same_job_history_from_other_jobs(self):
        """Candidate rows: current app (job A), one prior rejected attempt
        (job A), one application to job B — the current application must
        appear in neither list."""
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        prior_a = self._application(
            application_id=9,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        app_b = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[
                (prior_a, entry_job),
                (entry_app, entry_job),
                (app_b, other_job),
            ]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            [o.application.id for o in result.previous_same_job],
            [prior_a.application_id],
        )
        self.assertEqual(
            [o.application.id for o in result.other_jobs],
            [app_b.application_id],
        )

    async def test_same_job_history_is_newest_first(self):
        """Two prior rejected attempts on job A come back newest
        (higher application_id) first."""
        entry_job = self._job(job_id=1, owner_ids=(2,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        prior_older = self._application(
            application_id=7,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        prior_newer = self._application(
            application_id=9,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[
                (prior_older, entry_job),
                (entry_app, entry_job),
                (prior_newer, entry_job),
            ]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual(
            [o.application.id for o in result.previous_same_job],
            [9, 7],
        )

    async def test_get_other_applications_includes_evaluations_and_resume_flag(self):
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        other_sub = ApplicationSubmissionEntity(
            application_id=11,
            version=1,
            submission={"answers": {"q1": "yes"}},
            resume_object_key="resumes/xyz.pdf",
        )
        other_eval = EvaluationEntity(
            application_id=11,
            stage=ApplicationStage.TECH,
            round=1,
            evaluator_id=7,
            responses={"overall": {"value": 5}},
            is_confirmed=True,
        )
        other_eval.evaluation_id = 900
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=other_sub)
        self.evaluation_repo.list_by_application.return_value = [other_eval]

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.other_jobs[0].resume_available)
        self.assertEqual(len(result.other_jobs[0].evaluations), 1)
        self.assertEqual(result.other_jobs[0].evaluations[0].id, 900)

    async def test_get_other_applications_leaves_out_draft_evaluations(self):
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )

        def evaluation(evaluation_id, evaluator_id, is_confirmed):
            row = EvaluationEntity(
                application_id=11,
                stage=ApplicationStage.TECH,
                round=1,
                evaluator_id=evaluator_id,
                responses={"overall": {"value": 3}},
                is_confirmed=is_confirmed,
            )
            row.evaluation_id = evaluation_id
            return row

        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = [
            evaluation(901, evaluator_id=7, is_confirmed=False),
            evaluation(902, evaluator_id=2, is_confirmed=False),
            evaluation(903, evaluator_id=8, is_confirmed=True),
        ]

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertEqual([e.id for e in result.other_jobs[0].evaluations], [903])

    async def test_get_other_applications_raises_when_caller_lacks_entry_gate(self):
        entry_job = self._job(job_id=1, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None

        with self.assertRaises(ValueError):
            await self.service.get_other_applications(
                self.session, self._ctx(user_id=2), 10
            )

        self.app_repo.list_by_user.assert_not_called()

    async def test_get_other_applications_owner_gets_activity_and_comments(self):
        """An owner of the entry job gets each other application's audit
        timeline and comments embedded in its aggregate entry, with actor/
        author names resolved and screen-rule labels resolved against the
        OTHER application's own job config (not the entry job's)."""
        entry_job = self._job(job_id=1, owner_ids=(2,))
        entry_job.screen_rules = {"rules": []}
        other_job = self._job(job_id=2, owner_ids=(9,), kind=JobKind.EMPLOYMENT)
        other_job.screen_rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {
                        "source": "email_domain",
                        "operator": "not_in",
                        "value": ["google.com"],
                    },
                    "action": "reject",
                }
            ]
        }
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.event_repo.list_by_subject.return_value = [
            SimpleNamespace(
                event_id=2,
                subject_type="application",
                subject_id=11,
                actor_id=9,
                event_type="recruiting.stage_changed",
                details={
                    "fromStage": "tech",
                    "toStage": "rejected",
                    "reason": "Not a fit",
                    "note": "Weak coding round",
                },
                created_at=datetime(2026, 7, 5, 12, 0, 0),
            ),
            SimpleNamespace(
                event_id=1,
                subject_type="application",
                subject_id=11,
                actor_id=9,
                event_type="recruiting.auto_rejected",
                details={"reason": "screen_rule", "ruleId": "r1"},
                created_at=datetime(2026, 7, 4, 12, 0, 0),
            ),
        ]
        self.comment_repo.list_by_application.return_value = [
            SimpleNamespace(
                comment_id=5,
                application_id=11,
                author_id=9,
                body="Discussed with the panel.",
                created_at=datetime(2026, 7, 6, 12, 0, 0),
            )
        ]
        self.users_repo.get_all_by_ids = AsyncMock(
            return_value=[self._user(user_id=9, first="Olga", last="Owner")]
        )

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        entry = result.other_jobs[0]
        self.assertEqual(entry.job_kind, JobKind.EMPLOYMENT)
        self.assertEqual([a.id for a in entry.activity], [2, 1])
        self.assertEqual(entry.activity[0].actor_name, "Olga Owner")
        self.assertEqual(entry.activity[0].details["reason"], "Not a fit")
        self.assertEqual(entry.activity[0].details["note"], "Weak coding round")
        self.assertEqual(
            entry.activity[1].details["ruleLabel"],
            "email domain not in google.com",
        )
        self.assertEqual(len(entry.comments), 1)
        self.assertEqual(entry.comments[0].body, "Discussed with the panel.")
        self.assertEqual(entry.comments[0].author_name, "Olga Owner")
        self.event_repo.list_by_subject.assert_awaited_once_with(
            self.session, "application", 11
        )
        self.comment_repo.list_by_application.assert_awaited_once_with(self.session, 11)

    async def test_get_other_applications_assignee_only_caller_gets_no_history(self):
        """A caller who passes the entry gate only as the current-stage
        assignee gets the aggregate WITHOUT activity/comments — the timeline
        is an owner-facing audit view an assignee can't read even on the
        application they're grading, so the aggregate must not hand them
        other applications' timelines either."""
        entry_job = self._job(job_id=1, owner_ids=(9,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = self._assignment(
            10, ApplicationStage.RECRUITER_SCREENING, 1, assignee_id=5
        )
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=5), 10
        )

        self.assertEqual(result.other_jobs[0].activity, [])
        self.assertEqual(result.other_jobs[0].comments, [])
        self.event_repo.list_by_subject.assert_not_called()
        self.comment_repo.list_by_application.assert_not_called()

    async def test_get_other_applications_read_all_caller_gets_history(self):
        """A read.all holder (not an owner, not an assignee) gets the
        embedded activity/comments, same as an owner — mirroring
        get_application_activity's own gate."""
        entry_job = self._job(job_id=1, owner_ids=(9,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.event_repo.list_by_subject.return_value = [
            SimpleNamespace(
                event_id=1,
                subject_type="application",
                subject_id=11,
                actor_id=9,
                event_type="recruiting.application_submitted",
                details={"stage": "recruiter_screening"},
                created_at=datetime(2026, 7, 4, 12, 0, 0),
            )
        ]
        self.comment_repo.list_by_application.return_value = []
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=5,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.get_other_applications(self.session, ctx, 10)

        self.assertEqual([a.id for a in result.other_jobs[0].activity], [1])
        self.assertEqual(result.other_jobs[0].comments, [])

    async def test_get_other_applications_exposes_emails_with_the_rest_of_history(
        self,
    ):
        """``emails_visible`` follows ``include_history``: an owner of the
        ENTRY job gets the flag on every entry, including a posting they
        have no standing on of their own — same rule that already hands
        them that posting's timeline and comments."""
        entry_job = self._job(job_id=1, owner_ids=(2,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        prior_app = self._application(
            application_id=9,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[
                (entry_app, entry_job),
                (prior_app, entry_job),
                (other_app, other_job),
            ]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []
        self.event_repo.list_by_subject.return_value = []
        self.comment_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=2), 10
        )

        self.assertTrue(result.other_jobs[0].emails_visible)
        self.assertTrue(result.previous_same_job[0].emails_visible)

    async def test_get_other_applications_read_all_caller_sees_every_conversation(self):
        """``read.all`` clears the flag everywhere, matching the read gate on
        get_application_conversation."""
        entry_job = self._job(job_id=1, owner_ids=(9,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = None
        self.app_repo.list_by_user = AsyncMock(
            return_value=[(entry_app, entry_job), (other_app, other_job)]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []
        self.event_repo.list_by_subject.return_value = []
        self.comment_repo.list_by_application.return_value = []
        ctx = UserContextDto(
            sub="s",
            primary_email="hr@b.com",
            user_id=5,
            permissions=frozenset({Permission.RECRUITING_APPLICATION_READ_ALL}),
        )

        result = await self.service.get_other_applications(self.session, ctx, 10)

        self.assertTrue(result.other_jobs[0].emails_visible)

    async def test_get_other_applications_assignee_only_caller_gets_no_emails(self):
        """A pure assignee passes the entry gate but is not an owner, so mail
        is withheld along with the timeline and comments. The frontend never
        renders the tab for this caller anyway; the flag must still be
        honest about it."""
        entry_job = self._job(job_id=1, owner_ids=(9,))
        other_job = self._job(job_id=2, owner_ids=(9,))
        entry_app = self._application(application_id=10, job_id=1, user_id=3)
        prior_app = self._application(
            application_id=9,
            job_id=1,
            user_id=3,
            stage=ApplicationStage.REJECTED,
        )
        other_app = self._application(
            application_id=11,
            job_id=2,
            user_id=3,
            stage=ApplicationStage.TECH,
        )
        self.app_repo.get_by_id = AsyncMock(return_value=entry_app)
        self.job_repo.get_by_job_id = AsyncMock(return_value=entry_job)
        self.assignment_repo.get.return_value = self._assignment(
            10, ApplicationStage.RECRUITER_SCREENING, 1, assignee_id=5
        )
        self.app_repo.list_by_user = AsyncMock(
            return_value=[
                (entry_app, entry_job),
                (prior_app, entry_job),
                (other_app, other_job),
            ]
        )
        self.sub_repo.get_current = AsyncMock(return_value=None)
        self.evaluation_repo.list_by_application.return_value = []

        result = await self.service.get_other_applications(
            self.session, self._ctx(user_id=5), 10
        )

        self.assertFalse(result.other_jobs[0].emails_visible)
        self.assertFalse(result.previous_same_job[0].emails_visible)


if __name__ == "__main__":
    unittest.main()
