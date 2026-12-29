import unittest
from datetime import datetime, timedelta, timezone

from backend.common.mentorship_enums import CommunicationMethod
from backend.common.recruiting_enums import ApplicationStage, JobKind, JobStatus
from backend.entity.application_entity import ApplicationEntity
from backend.entity.application_submission_entity import ApplicationSubmissionEntity
from backend.entity.event_entity import EventEntity
from backend.entity.job_entity import JobEntity
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.users_entity import UsersEntity
from backend.notification_management import recipient_registry, render_registry
from backend.recruiting import notification_renderers  # noqa: F401 (registers)
from backend.recruiting import recipient_resolvers  # noqa: F401 (registers)
from tests.backend_test.repository_test.base_repository_test_lib import (
    BaseRepositoryTestLib,
)


def _make_user(first_name="U", last_name="Ser", preferred_name=None) -> UsersEntity:
    return UsersEntity(
        first_name=first_name,
        last_name=last_name,
        preferred_name=preferred_name,
        timezone="America/Los_Angeles",
        timezone_updated_at=datetime.now(timezone.utc),
        communication_channel=CommunicationMethod.EMAIL,
        is_active=True,
        updated_timestamp=datetime.now(timezone.utc),
    )


class NotificationRenderersTest(BaseRepositoryTestLib):
    """DB-backed tests for the recruiting event_type -> email-copy wiring.

    Mirrors ``recipient_resolvers_test.py``'s ``BaseRepositoryTestLib``
    pattern (no ``tests/backend_test/helpers`` fixtures module exists in
    this repo).
    """

    async def _make_job(self, kind=JobKind.EMPLOYMENT) -> JobEntity:
        job = JobEntity(kind=kind, title="Backend Engineer", status=JobStatus.PUBLISHED)
        await self.insert_entities([job])
        return job

    async def _make_application(
        self, job_id: int, candidate: UsersEntity, stage=ApplicationStage.APPLIED
    ) -> ApplicationEntity:
        application = ApplicationEntity(
            job_id=job_id, user_id=candidate.user_id, stage=stage
        )
        await self.insert_entities([application])
        return application

    async def _make_event(
        self,
        event_type: str,
        subject_type: str,
        subject_id: int,
        actor: UsersEntity | None,
        details: dict | None = None,
    ) -> EventEntity:
        event = EventEntity(
            subject_type=subject_type,
            subject_id=subject_id,
            actor_id=None if actor is None else actor.user_id,
            event_type=event_type,
            details=details or {},
        )
        await self.insert_entities([event])
        return event

    async def test_application_submitted_names_the_applicant_job_and_stage(self):
        owner, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([owner, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.application_submitted",
            "application",
            application.application_id,
            owner,
            details={"stage": ApplicationStage.RECRUITER_SCREENING.value},
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(subject, "New application: Ada Lovelace for Backend Engineer")
        self.assertIn("Recruiter screening stage", body)

    async def test_application_submitted_names_the_auto_assignee(self):
        """The assignee is a colleague, so their preferred name is used."""
        candidate = _make_user("Ada", "Lovelace")
        assignee = _make_user("Grace", "Hopper", preferred_name="<b>Amazing</b>")
        await self.insert_entities([candidate, assignee])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.application_submitted",
            "application",
            application.application_id,
            candidate,
            details={
                "stage": ApplicationStage.RECRUITER_SCREENING.value,
                "autoAssigneeId": assignee.user_id,
            },
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn(
            "It was assigned to &lt;b&gt;Amazing&lt;/b&gt; automatically", body
        )

    async def test_application_submitted_labels_an_unavailable_default_by_id(self):
        """Only the id: the reason the default dropped out is not the
        owners' to read, and a name would suggest the person is still there."""
        candidate = _make_user("Ada", "Lovelace")
        stale = _make_user("Grace", "Hopper")
        await self.insert_entities([candidate, stale])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.application_submitted",
            "application",
            application.application_id,
            candidate,
            details={
                "stage": ApplicationStage.RECRUITER_SCREENING.value,
                "unavailableDefaultAssigneeId": stale.user_id,
            },
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn(f"(User {stale.user_id} — unavailable)", body)
        self.assertNotIn("Grace", body)

    async def test_base_dto_resolves_the_candidate_primary_address(self):
        """The primary address wins over an older claim.

        A candidate typically has more than one row: the address seeded from
        their first login, plus whatever they later made primary. Picking the
        first row found would name the stale one, so this asserts the mail
        goes through the same primary-else-oldest rule the board and the
        blacklist page read.
        """
        candidate = _make_user("Ada", "Lovelace")
        await self.insert_entities([candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        await self.insert_entities([
            UserEmailsEntity(
                user_id=candidate.user_id,
                email="old@example.com",
                otp_confirmed=True,
                is_primary=False,
            ),
            UserEmailsEntity(
                user_id=candidate.user_id,
                email="ada@example.com",
                otp_confirmed=True,
                is_primary=True,
            ),
        ])
        event = await self._make_event(
            "recruiting.application_submitted",
            "application",
            application.application_id,
            candidate,
            details={"stage": ApplicationStage.RECRUITER_SCREENING.value},
        )

        dto = await notification_renderers._base_dto(self.session, event)

        self.assertEqual(dto.applicant_email, "ada@example.com")

        # And it reaches the body: the copy tests prove the line's shape from
        # a hand-built dto, which cannot catch the renderer failing to feed it.
        _, body = await render_registry.render(self.session, event)
        self.assertIn("Candidate: Ada Lovelace (ada@example.com)", body)

    async def test_base_dto_leaves_the_address_none_when_there_is_none(self):
        """A candidate with no email rows, and a job-scoped event that has no
        candidate at all, both resolve to None rather than "" -- the copy
        decides what to print from that."""
        candidate = _make_user("Ada", "Lovelace")
        await self.insert_entities([candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        application_event = await self._make_event(
            "recruiting.application_submitted",
            "application",
            application.application_id,
            candidate,
            details={"stage": ApplicationStage.RECRUITER_SCREENING.value},
        )
        job_event = await self._make_event(
            "recruiting.review_decided",
            "job",
            job.job_id,
            candidate,
            details={"kind": "initial", "decision": "approved", "comment": None},
        )

        self.assertIsNone(
            (
                await notification_renderers._base_dto(self.session, application_event)
            ).applicant_email
        )
        self.assertIsNone(
            (
                await notification_renderers._base_dto(self.session, job_event)
            ).applicant_email
        )

    async def test_application_submitted_reads_as_auto_hired_when_a_rule_hired_it(
        self,
    ):
        """A screen rule hiring outright is the same event, worded differently.

        Both land as ``application_submitted``; the auto-hire marker in the
        details is the only thing separating "someone applied, go look" from
        "this is already decided". Without it an owner would be sent chasing
        work a rule already finished.
        """
        owner, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([owner, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.application_submitted",
            "application",
            application.application_id,
            owner,
            details={
                "stage": ApplicationStage.HIRED.value,
                "screenAutoHireRuleId": "rule-1",
            },
        )

        subject, body = await render_registry.render(self.session, event)

        # Same stage, no marker: the marker is then the only difference
        # between the two renders, so this cannot pass on stage wording alone.
        plain_subject, plain_body = await render_registry.render(
            self.session,
            await self._make_event(
                "recruiting.application_submitted",
                "application",
                application.application_id,
                owner,
                details={"stage": ApplicationStage.HIRED.value},
            ),
        )
        self.assertNotEqual(subject, plain_subject)
        self.assertNotEqual(body, plain_body)

    async def test_mentioned_names_the_actor_and_applicant(self):
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.mentioned", "application", application.application_id, actor
        )

        subject, _ = await render_registry.render(self.session, event)

        self.assertEqual(
            subject, "Grace Hopper mentioned you: Ada Lovelace (Backend Engineer)"
        )

    async def test_mentioned_names_the_actor_by_preference_the_candidate_legally(self):
        """One line, two rules: the colleague acting and the candidate named.

        Both go through the same renderer, so a single resolver applied to
        both would silently pull the candidate's preferred name into mail
        that is a record of their application.
        """
        actor = _make_user("Grace", "Hopper", preferred_name="Amazing Grace")
        candidate = _make_user("Ada", "Lovelace", preferred_name="Addy")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.mentioned", "application", application.application_id, actor
        )

        subject, _ = await render_registry.render(self.session, event)

        self.assertEqual(
            subject, "Amazing Grace mentioned you: Ada Lovelace (Backend Engineer)"
        )

    async def test_mentioned_names_a_nameless_candidate_by_what_they_typed(self):
        """An email-code account has no name; the one they typed stands in."""
        actor = _make_user("Grace", "Hopper")
        candidate = _make_user("", "", preferred_name="Addy")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        await self.insert_entities([
            ApplicationSubmissionEntity(
                application_id=application.application_id,
                version=1,
                submission={"personal": {"firstName": "Typed", "lastName": "Name"}},
            )
        ])
        event = await self._make_event(
            "recruiting.mentioned", "application", application.application_id, actor
        )

        subject, _ = await render_registry.render(self.session, event)

        self.assertEqual(
            subject, "Grace Hopper mentioned you: Typed Name (Backend Engineer)"
        )

    async def test_mentioned_names_a_candidate_who_typed_nothing_by_user_id(self):
        actor = _make_user("Grace", "Hopper")
        candidate = _make_user("", "", preferred_name="Addy")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.mentioned", "application", application.application_id, actor
        )

        subject, _ = await render_registry.render(self.session, event)

        self.assertEqual(
            subject,
            f"Grace Hopper mentioned you: User {candidate.user_id} (Backend Engineer)",
        )

    async def test_auto_assigned_reads_as_automatic_when_the_event_has_no_actor(self):
        """A null actor must reach the "nobody did this" branch of the copy.

        ``_display_name`` answers "" for a user it cannot resolve, which is
        also what a deleted actor looks like -- and the copy deliberately
        words that case as "Someone assigned you", because claiming an
        assignment was automatic when a person made it would be a lie. So a
        null actor has to arrive as None, not as "": resolving it first
        collapses the two and mislabels the pipeline's own rule as a person.
        """
        candidate = _make_user("Ada", "Lovelace")
        await self.insert_entities([candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.auto_assigned",
            "application",
            application.application_id,
            None,
            details={"stage": ApplicationStage.RECRUITER_SCREENING.value, "round": 1},
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn("You were automatically assigned", body)
        self.assertIn("default assignee", body)
        self.assertNotIn("Someone", body)

    async def test_review_decided_dispatches_to_approved_or_rejected_by_details(self):
        actor = _make_user("Grace", "Hopper")
        await self.insert_entities([actor])
        job = await self._make_job()
        approved_event = await self._make_event(
            "recruiting.review_decided",
            "job",
            job.job_id,
            actor,
            details={"kind": "initial", "decision": "approved", "comment": None},
        )
        rejected_event = await self._make_event(
            "recruiting.review_decided",
            "job",
            job.job_id,
            actor,
            details={
                "kind": "initial",
                "decision": "rejected",
                "comment": "Add a salary range",
            },
        )

        approved_subject, approved_body = await render_registry.render(
            self.session, approved_event
        )
        rejected_subject, rejected_body = await render_registry.render(
            self.session, rejected_event
        )

        self.assertEqual(approved_subject, "Posting approved: Backend Engineer")
        self.assertIn("Grace Hopper approved your submission", approved_body)
        self.assertEqual(rejected_subject, "Posting rejected: Backend Engineer")
        self.assertIn("Their reason: Add a salary range", rejected_body)

    async def test_review_decided_by_withdrawal_tells_the_reviewer_it_is_off(self):
        """A withdrawal is no verdict: it must not read as a rejection, which
        is where any decision other than approval used to land."""
        actor = _make_user("Grace", "Hopper")
        await self.insert_entities([actor])
        job = await self._make_job()
        event = await self._make_event(
            "recruiting.review_decided",
            "job",
            job.job_id,
            actor,
            details={"kind": "initial", "decision": "withdrawn", "comment": None},
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(subject, "Posting review withdrawn: Backend Engineer")
        self.assertIn("Grace Hopper withdrew their request", body)
        self.assertIn("Backend Engineer", body)
        self.assertNotIn("rejected", body)

    async def test_review_reassigned_tells_the_new_reviewer_it_is_theirs_now(self):
        """Its own copy, not review_opened's.

        The recipient did not receive the original request, so "submitted the
        posting for your review" would be their first news of a posting that
        has been waiting elsewhere. The line has to say a handover happened.
        """
        actor = _make_user("Grace", "Hopper")
        await self.insert_entities([actor])
        job = await self._make_job()
        event = await self._make_event(
            "recruiting.review_reassigned",
            "job",
            job.job_id,
            actor,
            details={"kind": "initial", "reviewId": 1, "previousReviewerId": 9},
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(subject, "Posting review reassigned: Backend Engineer")
        self.assertIn("Grace Hopper", body)
        self.assertIn("Backend Engineer", body)

    async def test_review_events_read_the_kind_from_details(self):
        """The renderers hand the event's kind to the copy, for every event."""
        actor = _make_user("Rae", "Kim")
        await self.insert_entities([actor])
        job = await self._make_job()
        expected = {
            "revision": {
                "recruiting.review_opened": (
                    "Posting changes to review",
                    'Rae Kim submitted changes to "Backend Engineer" for your review.',
                ),
                "recruiting.review_reassigned": (
                    "Posting review reassigned",
                    'Rae Kim moved the review of the changes to "Backend Engineer" to you.',
                ),
                "approved": (
                    "Posting changes approved",
                    'Rae Kim approved your changes to "Backend Engineer".',
                ),
                "rejected": (
                    "Posting changes rejected",
                    'Rae Kim rejected your changes to "Backend Engineer".',
                ),
                "withdrawn": (
                    "Posting changes withdrawn",
                    'Rae Kim withdrew the changes to "Backend Engineer".',
                ),
            },
            "close": {
                "recruiting.review_opened": (
                    "Posting close requested",
                    'Rae Kim asked to close "Backend Engineer".',
                ),
                "recruiting.review_reassigned": (
                    "Posting review reassigned",
                    'Rae Kim moved the request to close "Backend Engineer" to you.',
                ),
                "approved": (
                    "Posting close approved",
                    'Rae Kim approved closing "Backend Engineer".',
                ),
                "rejected": (
                    "Posting close rejected",
                    'Rae Kim rejected closing "Backend Engineer".',
                ),
                "withdrawn": (
                    "Posting close request withdrawn",
                    'Rae Kim withdrew the request to close "Backend Engineer".',
                ),
            },
            "reopen": {
                "recruiting.review_opened": (
                    "Posting reopen requested",
                    'Rae Kim asked to reopen "Backend Engineer".',
                ),
                "recruiting.review_reassigned": (
                    "Posting review reassigned",
                    'Rae Kim moved the request to reopen "Backend Engineer" to you.',
                ),
                "approved": (
                    "Posting reopen approved",
                    'Rae Kim approved reopening "Backend Engineer".',
                ),
                "rejected": (
                    "Posting reopen rejected",
                    'Rae Kim rejected reopening "Backend Engineer".',
                ),
                "withdrawn": (
                    "Posting reopen request withdrawn",
                    'Rae Kim withdrew the request to reopen "Backend Engineer".',
                ),
            },
        }
        for kind, by_event in expected.items():
            for which, (subject_prefix, sentence) in by_event.items():
                with self.subTest(kind=kind, event=which):
                    if which.startswith("recruiting."):
                        event_type, details = which, {"kind": kind, "reviewId": 1}
                    else:
                        event_type = "recruiting.review_decided"
                        details = {"kind": kind, "decision": which, "comment": "x"}
                    event = await self._make_event(
                        event_type, "job", job.job_id, actor, details=details
                    )

                    subject, body = await render_registry.render(self.session, event)

                    self.assertEqual(subject, f"{subject_prefix}: Backend Engineer")
                    self.assertIn(f"<p>{sentence}", body)

    async def test_review_events_without_a_kind_read_as_a_first_publication(self):
        """Events recorded before the kind was carried keep the old copy."""
        actor = _make_user("Grace", "Hopper")
        await self.insert_entities([actor])
        job = await self._make_job()
        opened = await self._make_event(
            "recruiting.review_opened", "job", job.job_id, actor, details={}
        )
        approved = await self._make_event(
            "recruiting.review_decided",
            "job",
            job.job_id,
            actor,
            details={"decision": "approved", "comment": None},
        )

        opened_subject, opened_body = await render_registry.render(self.session, opened)
        approved_subject, approved_body = await render_registry.render(
            self.session, approved
        )

        self.assertEqual(opened_subject, "Posting review requested: Backend Engineer")
        self.assertIn(
            'Grace Hopper submitted the posting "Backend Engineer" for your review.',
            opened_body,
        )
        self.assertEqual(approved_subject, "Posting approved: Backend Engineer")
        self.assertIn("Grace Hopper approved your submission", approved_body)

    async def test_reassigned_names_the_evaluator_rather_than_you(self):
        """The posting owners get this email too, so it names the evaluator."""
        actor = _make_user("Grace", "Hopper")
        candidate = _make_user("Ada", "Lovelace")
        evaluator = _make_user("Linus", "Torvalds")
        await self.insert_entities([actor, candidate, evaluator])
        job = await self._make_job()
        application = await self._make_application(
            job.job_id, candidate, stage=ApplicationStage.TECH
        )
        event = await self._make_event(
            "recruiting.reassigned",
            "application",
            application.application_id,
            actor,
            details={"stage": "tech", "assigneeId": evaluator.user_id, "round": 1},
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn(
            "Grace Hopper assigned Linus Torvalds to interview Ada Lovelace", body
        )
        self.assertNotIn("assigned you", body)

    async def test_reassigned_names_a_nameless_evaluator_by_user_id(self):
        actor = _make_user("Grace", "Hopper")
        candidate = _make_user("Ada", "Lovelace")
        evaluator = _make_user("", "")
        await self.insert_entities([actor, candidate, evaluator])
        job = await self._make_job()
        application = await self._make_application(
            job.job_id, candidate, stage=ApplicationStage.TECH
        )
        event = await self._make_event(
            "recruiting.reassigned",
            "application",
            application.application_id,
            actor,
            details={"stage": "tech", "assigneeId": evaluator.user_id, "round": 1},
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn(f"Grace Hopper assigned User {evaluator.user_id} to", body)

    async def test_blacklisted_carries_the_reason_and_names_no_page(self):
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.blacklisted",
            "application",
            application.application_id,
            actor,
            details={"fromStage": "tech", "reason": "fabricated credentials"},
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(
            subject, "Application blacklisted: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn("fabricated credentials", body)
        # The Blacklist page this used to point at is being retired, and its
        # replacement needs a permission these recipients do not hold.
        self.assertNotIn("Blacklist page", body)

    async def test_blacklisted_escapes_the_reason_and_the_names_it_resolves(self):
        """The whole path, end to end: whoever requested the block typed the
        reason, the candidate typed their own name, and the body goes to every
        owner of every posting the candidate applied to. The subject is not
        HTML, so it keeps the name as typed."""
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("<b>Ada", "&Co")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.blacklisted",
            "application",
            application.application_id,
            actor,
            details={"fromStage": "tech", "reason": "<script>alert(1)</script>"},
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(
            subject, "Application blacklisted: <b>Ada &Co (Backend Engineer)"
        )
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)
        self.assertIn("&lt;b&gt;Ada &amp;Co", body)
        self.assertNotIn("<script", body)
        self.assertNotIn("<b>", body)

    async def test_email_received_names_the_application_and_who_wrote(self):
        """From and subject are the candidate's own text, so they are escaped."""
        sender, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([sender, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.email_received",
            "application",
            application.application_id,
            candidate,
            details={
                "threadId": 1,
                "from": "Ada <ada@example.com>",
                "subject": "Re: <b>Interview</b>",
            },
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(subject, "New email reply: Ada Lovelace (Backend Engineer)")
        self.assertIn(
            "A candidate replied to an email about Ada Lovelace's "
            "application for Backend Engineer.",
            body,
        )
        # Job owners who sent nothing get this too, so it must not say "you sent".
        self.assertNotIn("you sent", body)
        self.assertIn("<p>From: Ada &lt;ada@example.com&gt;</p>", body)
        self.assertIn("<p>Subject: Re: &lt;b&gt;Interview&lt;/b&gt;</p>", body)
        self.assertIn("Emails tab", body)

    async def test_email_received_leaves_out_what_the_message_did_not_carry(self):
        candidate = _make_user("Ada", "Lovelace")
        await self.insert_entities([candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.email_received",
            "application",
            application.application_id,
            candidate,
            details={"threadId": 1, "from": None, "subject": None},
        )

        _, body = await render_registry.render(self.session, event)

        self.assertNotIn("From:", body)
        self.assertNotIn("Subject:", body)

    async def test_email_bounced_names_the_application_and_the_failed_addresses(self):
        candidate = _make_user("Ada", "Lovelace")
        await self.insert_entities([candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.email_bounced",
            "application",
            application.application_id,
            None,
            details={
                "threadId": 1,
                "failedRecipients": ["bad@example.com", "<b>@example.com"],
            },
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(
            subject, "Email not delivered: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn(
            "An email you sent about Ada Lovelace's application for Backend "
            "Engineer could not be delivered to bad@example.com, "
            "&lt;b&gt;@example.com.",
            body,
        )
        self.assertIn("Emails tab", body)

    async def test_email_bounced_without_addresses_names_nobody(self):
        candidate = _make_user("Ada", "Lovelace")
        await self.insert_entities([candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.email_bounced",
            "application",
            application.application_id,
            None,
            details={"threadId": 1, "failedRecipients": []},
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn(
            "An email you sent about Ada Lovelace's application for Backend "
            "Engineer could not be delivered.",
            body,
        )

    async def test_new_member_expected_says_who_to_expect_and_what_to_do(self):
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([actor, candidate])
        await self.insert_entities([
            UserEmailsEntity(
                user_id=candidate.user_id,
                email="ada@example.com",
                otp_confirmed=True,
                is_primary=True,
            )
        ])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.new_member_expected",
            "application",
            application.application_id,
            actor,
        )

        subject, body = await render_registry.render(self.session, event)

        self.assertEqual(
            subject,
            "Action needed: new member expected, Ada Lovelace (Backend Engineer)",
        )
        self.assertTrue(
            body.startswith(
                "<p>Ada Lovelace has reached the offer stage for Backend Engineer.</p>"
                "<p>Candidate: Ada Lovelace (ada@example.com)</p>"
                "<p>Please watch for their onboarding form email over the next few "
                "days, and set up their accounts once it arrives.</p>"
            ),
            body,
        )
        self.assertIn("Replies to this address aren't monitored", body)

    async def test_rendered_emails_carry_the_automated_footer(self):
        """Each renderer appends the footer itself -- nothing downstream of
        here adds one -- so a renderer that skipped it would send a body with
        no footer and nothing else would notice."""
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        event = await self._make_event(
            "recruiting.blacklisted",
            "application",
            application.application_id,
            actor,
            details={"fromStage": "tech", "reason": "fabricated credentials"},
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn("Replies to this address aren't monitored", body)

    async def test_stage_changed_reads_the_snapshot_not_the_live_stage(self):
        """The application may have moved on again by the time this email
        renders (redelivery up to the 24h EXPIRY). The body must report the
        stage the event recorded, not whatever the row says right now."""
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(
            job.job_id, candidate, stage=ApplicationStage.TECH
        )
        event = await self._make_event(
            "recruiting.stage_changed",
            "application",
            application.application_id,
            actor,
            details={
                "fromStage": ApplicationStage.RECRUITER_SCREENING.value,
                "toStage": ApplicationStage.BEHAVIORAL.value,
            },
        )
        # The application has since moved on to a stage the event never saw.
        application.stage = ApplicationStage.BOARD_REVIEW
        await self.session.flush()

        _, body = await render_registry.render(self.session, event)

        self.assertIn("Behavioral stage", body)
        self.assertNotIn("Board review", body)

    async def test_interview_scheduled_formats_the_start_time_in_utc(self):
        actor, candidate = _make_user("Grace", "Hopper"), _make_user("Ada", "Lovelace")
        await self.insert_entities([actor, candidate])
        job = await self._make_job()
        application = await self._make_application(job.job_id, candidate)
        start_at = datetime(2026, 8, 12, 15, 0, tzinfo=timezone.utc)
        event = await self._make_event(
            "recruiting.interview_scheduled",
            "application",
            application.application_id,
            actor,
            details={
                "stage": ApplicationStage.TECH.value,
                "round": 2,
                "startAt": start_at.isoformat(),
                "endAt": (start_at + timedelta(hours=1)).isoformat(),
            },
        )

        _, body = await render_registry.render(self.session, event)

        self.assertIn("2026-08-12 15:00 UTC", body)
        self.assertIn("Tech, session 2", body)


class RegistrationCoverageTest(unittest.TestCase):
    """Every recipient-notifying recruiting event type must also render.

    A recipient with no renderer is the exact silent-non-delivery failure
    the whole design exists to prevent: ``record_event`` picks a recipient,
    the notification row is written and published, and delivery permanently
    fails with ``KeyError`` (a ``LookupError``) the first time anyone tries
    to send it.
    """

    def test_every_notifying_event_type_has_a_renderer(self):
        notifying = {
            event_type
            for event_type in recipient_registry._RESOLVERS
            if event_type.startswith("recruiting.")
        }
        registered = set(render_registry._RENDERERS)
        self.assertEqual(notifying - registered, set())

    def test_no_recruiting_renderer_is_registered_outside_what_notifies(self):
        notifying = {
            event_type
            for event_type in recipient_registry._RESOLVERS
            if event_type.startswith("recruiting.")
        }
        registered_recruiting = {
            event_type
            for event_type in render_registry._RENDERERS
            if event_type.startswith("recruiting.")
        }
        self.assertEqual(registered_recruiting - notifying, set())


if __name__ == "__main__":
    unittest.main()
