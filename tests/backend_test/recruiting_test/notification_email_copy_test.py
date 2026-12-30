import unittest
from datetime import datetime, timezone

from types import SimpleNamespace

from backend.common.recruiting_enums import (
    ApplicationStage,
    JobKind,
)
from backend.recruiting import notification_email_copy


def _dto(**overrides):
    """The display fields the copy functions read.

    A plain namespace, because that is what the renderers hand them: the
    fields are resolved per event rather than read off a notification row.
    """
    defaults = dict(
        id=1,
        round=1,
        job_title="Backend Engineer",
        job_kind=JobKind.EMPLOYMENT,
        applicant_name="Ada Lovelace",
        applicant_email="ada@example.com",
        actor_name="Grace Hopper",
        assignee_name="Linus Torvalds",
        created_at=datetime(2026, 7, 30, tzinfo=timezone.utc),
        # Read only by the templates that mention them; harmless elsewhere.
        reason="Not a fit",
        review_comment=None,
        review_kind=None,
        to_sub_status="scheduled",
        start_at=datetime(2026, 8, 5, 21, tzinfo=timezone.utc),
        auto_assignee_name=None,
        unavailable_default_assignee_id=None,
        email_from="Ada <ada@example.com>",
        email_subject="Re: Interview",
        email_failed_recipients="bad@example.com",
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _every_template():
    """Every copy function in the module, by name.

    Swept rather than listed so a template added later cannot quietly skip
    the rules below.
    """
    import inspect

    return [
        (name, value)
        for name, value in vars(notification_email_copy).items()
        if name.startswith("_")
        and callable(value)
        and not name.startswith("__")
        and getattr(value, "__module__", "") == notification_email_copy.__name__
        # A template takes (dto, stage); the module's small helpers do not.
        and list(inspect.signature(value).parameters) == ["dto", "stage"]
    ]


class TestStageLabel(unittest.TestCase):
    def test_humanizes_a_snake_case_stage(self):
        self.assertEqual(
            notification_email_copy.stage_label(
                ApplicationStage.RECRUITER_SCREENING, JobKind.EMPLOYMENT
            ),
            "Recruiter screening",
        )

    def test_renames_hired_to_admitted_for_an_activity_posting(self):
        self.assertEqual(
            notification_email_copy.stage_label(
                ApplicationStage.HIRED, JobKind.ACTIVITY
            ),
            "Admitted",
        )

    def test_keeps_hired_for_an_employment_posting(self):
        self.assertEqual(
            notification_email_copy.stage_label(
                ApplicationStage.HIRED, JobKind.EMPLOYMENT
            ),
            "Hired",
        )

    def test_returns_empty_string_for_no_stage(self):
        self.assertEqual(
            notification_email_copy.stage_label(None, JobKind.EMPLOYMENT), ""
        )


class TestRender(unittest.TestCase):
    def test_assigned_to_evaluate_names_the_actor_stage_and_destination(self):
        subject, body = notification_email_copy._assigned_to_evaluate(
            _dto(), ApplicationStage.TECH
        )

        self.assertEqual(
            subject, "Interviewer assigned: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn(
            "Grace Hopper assigned Linus Torvalds to interview Ada Lovelace for "
            "Backend Engineer.",
            body,
        )
        self.assertIn("Stage: Tech.", body)
        self.assertIn("open My Interview Evaluations in Purrf", body)

    def test_assigned_to_evaluate_never_says_you_when_someone_assigned_it(self):
        """The posting owners get this email too, so it must be true for them."""
        _, body = notification_email_copy._assigned_to_evaluate(
            _dto(), ApplicationStage.TECH
        )

        self.assertNotIn("assigned you", body)
        self.assertIn("If you are the interviewer", body)

    def test_assigned_to_evaluate_without_a_resolved_evaluator(self):
        _, body = notification_email_copy._assigned_to_evaluate(
            _dto(assignee_name=""), ApplicationStage.TECH
        )

        self.assertIn("Grace Hopper assigned someone to interview", body)

    def test_assigned_to_evaluate_appends_the_round_only_past_the_first(self):
        _, body = notification_email_copy._assigned_to_evaluate(
            _dto(round=2), ApplicationStage.TECH
        )

        self.assertIn("Stage: Tech, session 2.", body)

    def test_assigned_to_evaluate_says_automatic_without_an_actor(self):
        _, body = notification_email_copy._assigned_to_evaluate(
            _dto(actor_name=None), ApplicationStage.RECRUITER_SCREENING
        )

        self.assertIn("You were automatically assigned to evaluate", body)

    def test_assigned_to_evaluate_says_when_a_met_stage_can_be_submitted(self):
        for stage in (ApplicationStage.BEHAVIORAL, ApplicationStage.TECH):
            for actor_name in ("Grace Hopper", None):
                with self.subTest(stage=stage, actor_name=actor_name):
                    _, body = notification_email_copy._assigned_to_evaluate(
                        _dto(actor_name=actor_name), stage
                    )
                    self.assertIn("once the interview has started", body)
                    self.assertIn(
                        "Please submit it within 24 hours after the interview ends.",
                        body,
                    )

    def test_assigned_to_evaluate_mentions_no_interview_for_a_paper_stage(self):
        for stage in (
            ApplicationStage.RECRUITER_SCREENING,
            ApplicationStage.BOARD_REVIEW,
        ):
            with self.subTest(stage=stage):
                _, body = notification_email_copy._assigned_to_evaluate(_dto(), stage)
                self.assertIn("assigned Linus Torvalds to evaluate", body)
                self.assertNotIn("interview has started", body)
                self.assertNotIn("24 hours", body)
                self.assertIn("to submit your evaluation", body)

    def test_a_booked_interview_says_when_the_evaluation_is_due(self):
        for template in (
            notification_email_copy._interview_scheduled,
            notification_email_copy._interview_updated,
        ):
            with self.subTest(template=template.__name__):
                _, body = template(_dto(), ApplicationStage.TECH)
                self.assertIn(
                    "If you are the interviewer, please submit your evaluation "
                    "within 24 hours after the interview ends.",
                    body,
                )

    def test_a_cancelled_interview_asks_for_no_evaluation(self):
        _, body = notification_email_copy._interview_cancelled(
            _dto(), ApplicationStage.TECH
        )

        self.assertNotIn("24 hours", body)

    def test_round_advanced_numbers_the_session_within_the_stage(self):
        subject, body = notification_email_copy._round_advanced(
            _dto(round=2), ApplicationStage.TECH
        )

        self.assertEqual(subject, "Session advanced: Ada Lovelace (Backend Engineer)")
        self.assertIn(
            "Grace Hopper advanced Ada Lovelace's Tech round for Backend Engineer "
            "to session 2.",
            body,
        )

    def test_mentioned_points_at_the_comments_tab(self):
        subject, body = notification_email_copy._mentioned(_dto(), None)

        self.assertEqual(
            subject, "Grace Hopper mentioned you: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn("Comments tab", body)

    def test_job_review_requested_avoids_claiming_the_posting_is_unpublished(self):
        subject, body = notification_email_copy._job_review_requested(_dto(), None)

        self.assertEqual(subject, "Posting review requested: Backend Engineer")
        self.assertIn("waiting on your decision", body)
        self.assertIn("Open Job Postings in Purrf", body)
        # A CLOSE or REOPEN review is not about publishing, so the copy must
        # not promise anything about publication.
        self.assertNotIn("publish", body.lower())

    def test_job_review_withdrawn_tells_the_reviewer_nothing_waits(self):
        subject, body = notification_email_copy._job_review_withdrawn(_dto(), None)

        self.assertTrue(subject.startswith("Posting review withdrawn:"))
        self.assertIn("withdrew their request to review the posting", body)
        self.assertIn("Nothing is waiting on you any more.", body)

    def test_job_review_approved_and_rejected_name_the_actor(self):
        _, approved = notification_email_copy._job_review_approved(_dto(), None)
        subject, rejected = notification_email_copy._job_review_rejected(_dto(), None)

        self.assertIn("Grace Hopper approved your submission", approved)
        self.assertIn("Open Job Postings in Purrf", approved)
        self.assertEqual(subject, "Posting rejected: Backend Engineer")
        self.assertIn("Open Job Postings in Purrf", rejected)
        # reject_comment is nullable, so the copy must hedge.
        self.assertIn("any comment", rejected)

    def test_job_review_rejected_quotes_the_reviewer_s_reason(self):
        """The reason is required to reject, so the email carries it rather
        than sending the submitter off to look for it."""
        _, body = notification_email_copy._job_review_rejected(
            _dto(review_comment="Add a salary range <today>"), None
        )

        self.assertIn("<p>Their reason: Add a salary range &lt;today&gt;</p>", body)
        self.assertIn("Open Job Postings in Purrf to see the outcome.", body)
        self.assertNotIn("any comment", body)

    def test_application_submitted_explains_why_the_owner_got_it(self):
        subject, body = notification_email_copy._application_submitted(
            _dto(),
            ApplicationStage.RECRUITER_SCREENING,
        )

        self.assertEqual(subject, "New application: Ada Lovelace for Backend Engineer")
        self.assertIn("waiting for review at the Recruiter screening stage", body)
        self.assertIn("because you own this posting", body)
        self.assertIn("Open the Applications Board in Purrf", body)

    def test_application_submitted_names_the_auto_assignee(self):
        _, body = notification_email_copy._application_submitted(
            _dto(auto_assignee_name="Grace Hopper"),
            ApplicationStage.RECRUITER_SCREENING,
        )

        self.assertIn(
            "It was assigned to Grace Hopper automatically, the stage's default "
            "interviewer.",
            body,
        )
        self.assertNotIn("unavailable", body)

    def test_application_submitted_says_the_default_could_not_be_assigned(self):
        _, body = notification_email_copy._application_submitted(
            _dto(unavailable_default_assignee_id=42),
            ApplicationStage.RECRUITER_SCREENING,
        )

        self.assertIn(
            "The stage's default interviewer (User 42 — unavailable) can no "
            "longer be assigned, so it is unassigned. Assign someone from the "
            "Applications Board, and update the default on the posting so later "
            "applications are not affected.",
            body,
        )
        self.assertNotIn("automatically", body)

    def test_application_submitted_without_a_default_adds_nothing(self):
        _, body = notification_email_copy._application_submitted(
            _dto(), ApplicationStage.RECRUITER_SCREENING
        )

        self.assertNotIn("default interviewer", body)
        self.assertTrue(body.endswith("Applications Board in Purrf to review it.</p>"))

    def test_application_auto_rejected_says_no_human_review(self):
        subject, body = notification_email_copy._application_auto_rejected(_dto(), None)

        self.assertEqual(
            subject, "Application auto-rejected: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn("rejected automatically, with no human review", body)
        self.assertIn("timeline", body)

    def test_application_auto_hired_says_admitted_for_an_activity_posting(self):
        subject, body = notification_email_copy._application_auto_hired(
            _dto(
                job_kind=JobKind.ACTIVITY,
            ),
            None,
        )

        self.assertEqual(
            subject, "Application auto-admitted: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn("admitted automatically", body)

    def test_application_auto_hired_says_hired_for_an_employment_posting(self):
        subject, body = notification_email_copy._application_auto_hired(
            _dto(
                job_kind=JobKind.EMPLOYMENT,
            ),
            None,
        )

        self.assertEqual(
            subject, "Application auto-hired: Ada Lovelace (Backend Engineer)"
        )
        self.assertIn("hired automatically", body)

    def test_falls_back_to_placeholders_for_missing_names(self):
        _, body = notification_email_copy._mentioned(
            _dto(actor_name="", applicant_name=""), None
        )

        self.assertIn("Someone", body)
        self.assertIn("A candidate", body)

    def test_no_body_describes_a_nested_menu_path(self):
        """The sidebar is one flat list, so "A -> B" points at nothing.

        Guards the specific mistake this copy shipped with: bodies read
        "Open Recruiting -> Postings", but Sidebar.jsx has no Recruiting
        group to open. Every destination has to be a top-level nav label.
        """
        for name, template in _every_template():
            with self.subTest(template=name):
                _, body = template(_dto(), ApplicationStage.TECH)
                self.assertNotIn("&rarr;", body)


class TestReviewKindWording(unittest.TestCase):
    """Each kind of posting review is named in the subject and first sentence.

    Every kind gets its own title and actor, so a template that read another
    kind's phrase, or the wrong field, would not match.
    """

    _CASES = {
        "initial": ("Backend Engineer", "Grace Hopper"),
        "revision": ("Data Analyst", "Rae Kim"),
        "close": ("Product Designer", "Tom Lee"),
        "reopen": ("QA Lead", "Mia Chen"),
    }

    def _render(self, template, kind, **overrides):
        title, actor = self._CASES[kind]
        return template(
            _dto(review_kind=kind, job_title=title, actor_name=actor, **overrides),
            None,
        )

    def test_requested_names_the_kind(self):
        expected = {
            "initial": (
                "Posting review requested: Backend Engineer",
                'Grace Hopper submitted the posting "Backend Engineer" for your review.',
            ),
            "revision": (
                "Posting changes to review: Data Analyst",
                'Rae Kim submitted changes to "Data Analyst" for your review.',
            ),
            "close": (
                "Posting close requested: Product Designer",
                'Tom Lee asked to close "Product Designer".',
            ),
            "reopen": (
                "Posting reopen requested: QA Lead",
                'Mia Chen asked to reopen "QA Lead".',
            ),
        }
        for kind, (subject, sentence) in expected.items():
            with self.subTest(kind=kind):
                got_subject, body = self._render(
                    notification_email_copy._job_review_requested, kind
                )
                self.assertEqual(got_subject, subject)
                self.assertTrue(
                    body.startswith(
                        f"<p>{sentence} It is waiting on your decision.</p>"
                        "<p>Open Job Postings in Purrf to approve or reject it.</p>"
                    ),
                    body,
                )

    def test_reassigned_names_the_kind(self):
        expected = {
            "initial": 'Grace Hopper moved the review of the posting "Backend Engineer" to you.',
            "revision": 'Rae Kim moved the review of the changes to "Data Analyst" to you.',
            "close": 'Tom Lee moved the request to close "Product Designer" to you.',
            "reopen": 'Mia Chen moved the request to reopen "QA Lead" to you.',
        }
        for kind, sentence in expected.items():
            with self.subTest(kind=kind):
                subject, body = self._render(
                    notification_email_copy._job_review_reassigned, kind
                )
                title, _ = self._CASES[kind]
                self.assertEqual(subject, f"Posting review reassigned: {title}")
                self.assertTrue(
                    body.startswith(
                        f"<p>{sentence} It is waiting on your decision.</p>"
                    ),
                    body,
                )

    def test_approved_names_the_kind(self):
        expected = {
            "initial": (
                "Posting approved: Backend Engineer",
                'Grace Hopper approved your submission for the posting "Backend Engineer".',
            ),
            "revision": (
                "Posting changes approved: Data Analyst",
                'Rae Kim approved your changes to "Data Analyst".',
            ),
            "close": (
                "Posting close approved: Product Designer",
                'Tom Lee approved closing "Product Designer".',
            ),
            "reopen": (
                "Posting reopen approved: QA Lead",
                'Mia Chen approved reopening "QA Lead".',
            ),
        }
        for kind, (subject, sentence) in expected.items():
            with self.subTest(kind=kind):
                got_subject, body = self._render(
                    notification_email_copy._job_review_approved, kind
                )
                self.assertEqual(got_subject, subject)
                self.assertTrue(
                    body.startswith(
                        f"<p>{sentence}</p>"
                        "<p>Open Job Postings in Purrf to see its current state.</p>"
                    ),
                    body,
                )

    def test_rejected_names_the_kind_and_keeps_the_reason(self):
        expected = {
            "initial": (
                "Posting rejected: Backend Engineer",
                'Grace Hopper rejected your submission for the posting "Backend Engineer".',
            ),
            "revision": (
                "Posting changes rejected: Data Analyst",
                'Rae Kim rejected your changes to "Data Analyst".',
            ),
            "close": (
                "Posting close rejected: Product Designer",
                'Tom Lee rejected closing "Product Designer".',
            ),
            "reopen": (
                "Posting reopen rejected: QA Lead",
                'Mia Chen rejected reopening "QA Lead".',
            ),
        }
        for kind, (subject, sentence) in expected.items():
            with self.subTest(kind=kind):
                got_subject, body = self._render(
                    notification_email_copy._job_review_rejected,
                    kind,
                    review_comment=f"Reason for {kind}",
                )
                self.assertEqual(got_subject, subject)
                self.assertTrue(
                    body.startswith(
                        f"<p>{sentence}</p><p>Their reason: Reason for {kind}</p>"
                        "<p>Open Job Postings in Purrf to see the outcome.</p>"
                    ),
                    body,
                )

    def test_withdrawn_names_the_kind(self):
        expected = {
            "initial": (
                "Posting review withdrawn: Backend Engineer",
                "Grace Hopper withdrew their request to review the posting "
                '"Backend Engineer".',
            ),
            "revision": (
                "Posting changes withdrawn: Data Analyst",
                'Rae Kim withdrew the changes to "Data Analyst".',
            ),
            "close": (
                "Posting close request withdrawn: Product Designer",
                'Tom Lee withdrew the request to close "Product Designer".',
            ),
            "reopen": (
                "Posting reopen request withdrawn: QA Lead",
                'Mia Chen withdrew the request to reopen "QA Lead".',
            ),
        }
        for kind, (subject, sentence) in expected.items():
            with self.subTest(kind=kind):
                got_subject, body = self._render(
                    notification_email_copy._job_review_withdrawn, kind
                )
                self.assertEqual(got_subject, subject)
                self.assertTrue(
                    body.startswith(
                        f"<p>{sentence} Nothing is waiting on you any more.</p>"
                    ),
                    body,
                )

    def test_a_missing_or_unknown_kind_reads_as_a_first_publication(self):
        templates = (
            notification_email_copy._job_review_requested,
            notification_email_copy._job_review_reassigned,
            notification_email_copy._job_review_approved,
            notification_email_copy._job_review_rejected,
            notification_email_copy._job_review_withdrawn,
        )
        for kind in (None, "archive"):
            for template in templates:
                with self.subTest(kind=kind, template=template.__name__):
                    self.assertEqual(
                        template(_dto(review_kind=kind), None),
                        template(_dto(review_kind="initial"), None),
                    )

    def test_a_title_with_markup_is_escaped_in_every_kind(self):
        for kind in self._CASES:
            with self.subTest(kind=kind):
                subject, body = notification_email_copy._job_review_requested(
                    _dto(review_kind=kind, job_title="<b>R&D</b>"), None
                )
                self.assertIn("&lt;b&gt;R&amp;D&lt;/b&gt;", body)
                self.assertNotIn("<b>", body)
                self.assertTrue(subject.endswith(": <b>R&D</b>"))


class TestCandidateLine(unittest.TestCase):
    """The address exists in the copy to survive a renamed candidate.

    A display name is mutable and not unique, so an owner reading mail about
    "Ada Lovelace" may not be able to tell which application it means. The
    address is the handle they can paste into the board's search.
    """

    # The four job-scoped templates: a posting under review has no
    # candidate, so there is no address to print.
    _NO_CANDIDATE = {
        "_job_review_requested",
        "_job_review_reassigned",
        "_job_review_approved",
        "_job_review_rejected",
        "_job_review_withdrawn",
    }

    def test_names_the_candidate_and_the_address(self):
        _, body = notification_email_copy._stage_changed(_dto(), ApplicationStage.TECH)

        self.assertIn("Candidate: Ada Lovelace (ada@example.com)", body)

    def test_prints_the_address_alone_when_the_name_resolves_to_nothing(self):
        """The case the line exists for: no name to show, address still known."""
        _, body = notification_email_copy._stage_changed(
            _dto(applicant_name=""), ApplicationStage.TECH
        )

        self.assertIn("Candidate: ada@example.com", body)
        self.assertNotIn("()", body)

    def test_omits_the_line_when_there_is_no_address(self):
        """A name-only line would repeat what the body already says."""
        _, body = notification_email_copy._stage_changed(
            _dto(applicant_email=None), ApplicationStage.TECH
        )

        self.assertNotIn("Candidate:", body)

    def test_omits_the_line_when_neither_is_known(self):
        _, body = notification_email_copy._stage_changed(
            _dto(applicant_name="", applicant_email=None), ApplicationStage.TECH
        )

        self.assertNotIn("Candidate:", body)

    def test_every_candidate_template_prints_the_line(self):
        """Swept, not listed, so a template added later cannot skip it.

        A template that forgot the line would send mail identifying its
        candidate by a mutable name only, and nothing else would notice.
        """
        for name, template in _every_template():
            if name in self._NO_CANDIDATE:
                continue
            with self.subTest(template=name):
                _, body = template(_dto(), ApplicationStage.TECH)
                self.assertIn("Candidate: Ada Lovelace (ada@example.com)", body)

    def test_no_job_scoped_template_prints_the_line(self):
        for name in self._NO_CANDIDATE:
            with self.subTest(template=name):
                _, body = getattr(notification_email_copy, name)(
                    _dto(), ApplicationStage.TECH
                )
                self.assertNotIn("Candidate:", body)


class TestEscaping(unittest.TestCase):
    """Bodies are HTML; subjects are not.

    Every value these templates interpolate is written by a person: a
    blacklist reason a recruiter typed, a name a candidate chose, a posting
    title. Recipients never saw the form it was typed into, so a body has to
    carry that text as text -- while the subject, which a mail client shows
    as plain text, has to carry it verbatim or the reader sees "&amp;".
    """

    _MARKUP = '<script>alert("xss")</script>'
    _ESCAPED = "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;"

    def test_a_reason_containing_markup_is_escaped_in_the_body(self):
        """The reachable path: the reason travels from a block request into
        mail sent to every owner of every posting the target applied to."""
        _, body = notification_email_copy._blacklisted(_dto(reason=self._MARKUP), None)

        self.assertIn(self._ESCAPED, body)
        self.assertNotIn("<script", body)

    def test_an_applicant_name_containing_markup_is_escaped_in_the_body(self):
        """A candidate types their own name, so it is attacker-controlled."""
        _, body = notification_email_copy._application_submitted(
            _dto(applicant_name=self._MARKUP), ApplicationStage.RECRUITER_SCREENING
        )

        self.assertIn(self._ESCAPED, body)
        self.assertNotIn("<script", body)

    def test_an_auto_assignee_name_containing_markup_is_escaped_in_the_body(self):
        subject, body = notification_email_copy._application_submitted(
            _dto(auto_assignee_name=self._MARKUP), ApplicationStage.RECRUITER_SCREENING
        )

        self.assertIn(f"assigned to {self._ESCAPED} automatically", body)
        self.assertNotIn("<script", body)
        self.assertNotIn("script", subject)

    def test_an_actor_name_containing_markup_is_escaped_in_the_body(self):
        _, body = notification_email_copy._mentioned(
            _dto(actor_name=self._MARKUP), None
        )

        self.assertIn(self._ESCAPED, body)
        self.assertNotIn("<script", body)

    def test_the_candidate_line_escapes_the_name_and_the_address(self):
        """A helper that interpolates a field is a body site like any other."""
        _, body = notification_email_copy._stage_changed(
            _dto(applicant_name=self._MARKUP, applicant_email="<b>a@b.c</b>"),
            ApplicationStage.TECH,
        )

        self.assertIn(f"Candidate: {self._ESCAPED} (&lt;b&gt;a@b.c&lt;/b&gt;)", body)
        self.assertNotIn("<b>", body)

    def test_the_subject_keeps_an_ampersand_as_typed(self):
        """Escaping a subject would show "&amp;" in the mail client's list."""
        subject, body = notification_email_copy._blacklisted(
            _dto(applicant_name="Ada & Co", job_title="Tools & Dies"), None
        )

        self.assertEqual(subject, "Application blacklisted: Ada & Co (Tools & Dies)")
        self.assertNotIn("&amp;", subject)
        self.assertIn("Ada &amp; Co", body)

    def test_no_subject_is_escaped(self):
        """Swept, so a template added later cannot escape its subject either."""
        for name, template in _every_template():
            with self.subTest(template=name):
                subject, _ = template(
                    _dto(job_title="Tools & Dies"), ApplicationStage.TECH
                )
                self.assertIn("Tools & Dies", subject)
                self.assertNotIn("&amp;", subject)

    def test_no_body_carries_markup_a_person_wrote(self):
        """Swept, so a template added later cannot forget to escape.

        A template that interpolated a raw field would deliver whatever a
        recruiter or a candidate typed as live markup, and nothing else here
        would notice.
        """
        hostile = _dto(
            job_title=self._MARKUP,
            applicant_name=self._MARKUP,
            applicant_email=self._MARKUP,
            actor_name=self._MARKUP,
            reason=self._MARKUP,
            email_from=self._MARKUP,
            email_subject=self._MARKUP,
            to_sub_status=self._MARKUP,
        )

        for name, template in _every_template():
            with self.subTest(template=name):
                _, body = template(hostile, ApplicationStage.TECH)
                self.assertNotIn("<script", body)
                self.assertIn("&lt;script&gt;", body)
                # The markup the module writes itself stays markup.
                self.assertIn("<p>", body)

    def test_ordinary_text_renders_exactly_as_before(self):
        """The change has to be invisible to every normal notification."""
        subject, body = notification_email_copy._blacklisted(_dto(), None)

        self.assertEqual(
            subject, "Application blacklisted: Ada Lovelace (Backend Engineer)"
        )
        self.assertEqual(
            body,
            "<p>Grace Hopper blacklisted Ada Lovelace and rejected their "
            'application for Backend Engineer, with the reason: "Not a fit".</p>'
            "<p>Candidate: Ada Lovelace (ada@example.com)</p>",
        )

    def test_a_missing_name_still_falls_back_to_its_placeholder(self):
        """The fallbacks moved onto the escaped view, so they are tested there."""
        _, body = notification_email_copy._blacklisted(
            _dto(actor_name="", applicant_name=""), None
        )

        self.assertIn("<p>Someone blacklisted A candidate", body)


class TestReviewSummary(unittest.TestCase):
    """The bell's line for a posting review is the email's phrase after the actor."""

    def summary(self, event_type, details, actor="Rae Kim", title="Backend Engineer"):
        return notification_email_copy.review_summary(event_type, details, actor, title)

    def test_each_kind_and_action_uses_the_email_phrase(self):
        cases = [
            (
                "recruiting.review_opened",
                {"kind": "initial"},
                'Rae Kim submitted the posting "Backend Engineer" for your review',
            ),
            (
                "recruiting.review_opened",
                {"kind": "revision"},
                'Rae Kim submitted changes to "Backend Engineer" for your review',
            ),
            (
                "recruiting.review_opened",
                {"kind": "close"},
                'Rae Kim asked to close "Backend Engineer"',
            ),
            (
                "recruiting.review_opened",
                {"kind": "reopen"},
                'Rae Kim asked to reopen "Backend Engineer"',
            ),
            (
                "recruiting.review_reassigned",
                {"kind": "initial"},
                'Rae Kim moved the review of the posting "Backend Engineer" to you',
            ),
            (
                "recruiting.review_reassigned",
                {"kind": "close"},
                'Rae Kim moved the request to close "Backend Engineer" to you',
            ),
            (
                "recruiting.review_decided",
                {"kind": "initial", "decision": "approved"},
                'Rae Kim approved your submission for the posting "Backend Engineer"',
            ),
            (
                "recruiting.review_decided",
                {"kind": "revision", "decision": "rejected"},
                'Rae Kim rejected your changes to "Backend Engineer"',
            ),
            (
                "recruiting.review_decided",
                {"kind": "reopen", "decision": "withdrawn"},
                'Rae Kim withdrew the request to reopen "Backend Engineer"',
            ),
        ]
        for event_type, details, expected in cases:
            with self.subTest(event_type=event_type, details=details):
                self.assertEqual(self.summary(event_type, details), expected)

    def test_a_missing_or_unknown_kind_reads_as_initial(self):
        for details in ({}, None, {"kind": "archive"}):
            with self.subTest(details=details):
                self.assertEqual(
                    self.summary("recruiting.review_opened", details),
                    'Rae Kim submitted the posting "Backend Engineer" for your review',
                )

    def test_an_unnamed_decision_reads_as_a_rejection_as_the_email_does(self):
        self.assertEqual(
            self.summary(
                "recruiting.review_decided", {"kind": "close", "decision": "x"}
            ),
            'Rae Kim rejected closing "Backend Engineer"',
        )

    def test_a_blank_actor_reads_as_someone(self):
        for actor in ("", None):
            with self.subTest(actor=actor):
                self.assertEqual(
                    self.summary(
                        "recruiting.review_opened", {"kind": "close"}, actor=actor
                    ),
                    'Someone asked to close "Backend Engineer"',
                )

    def test_other_events_have_no_summary(self):
        self.assertIsNone(self.summary("recruiting.mentioned", {"kind": "initial"}))


if __name__ == "__main__":
    unittest.main()
