import re
from typing import Literal

from pydantic import field_validator, model_validator

from backend.dto.base_request_dto import BaseRequestDto

QuestionType = Literal[
    "short_text", "long_text", "single_choice", "multi_choice", "exact_text"
]

# Which optional fields each question type is allowed to carry.
_ALLOWED_FIELDS: dict[str, set[str]] = {
    "short_text": set(),
    "long_text": {"max_length"},
    "single_choice": {"options"},
    "multi_choice": {"options", "max_selections"},
    "exact_text": {"expected_value"},
}

# The character ceiling a text answer can never exceed, whatever the posting
# says. `short_text` carries no length configuration at all -- picking that
# type is the author's answer to "how long" -- so 255 is simply what a short
# text is: the VARCHAR(255) default that holds a name, a job title, a company,
# a city, a URL or a one-line answer.
SHORT_TEXT_MAX_LENGTH = 255

# The fallback for a `long_text` question whose author set no budget, and the
# upper bound on the budget they may set. Not an expected value -- an author
# who wants a smaller one says so.
LONG_TEXT_MAX_LENGTH = 5000


def question_seq_floor(question_ids) -> int:
    """Lowest next_seq value that cannot recycle a question id already in use.

    Answers are keyed by question id and every prior application's schema
    snapshot still refers to a retired one, so an id must never be handed out
    twice. Shared by ``FormSchemaDto``'s validator and the service layer's
    counter resolution so the two cannot drift apart.

    Args:
        question_ids (Iterable[str]): Ids of the questions currently on the
            form. Non-string and non-``q<digits>`` ids are ignored — they were
            hand-authored and never came from the counter.

    Returns:
        int: One past the highest ``q<digits>`` suffix present, or 1 when the
        form carries no numbered ids at all (including an empty form).
    """
    used = [
        int(m.group(1))
        for qid in question_ids
        if isinstance(qid, str) and (m := re.fullmatch(r"q(\d+)", qid))
    ]
    return max(used) + 1 if used else 1


class ShowWhenDto(BaseRequestDto):
    """Conditional-visibility rule on a question.

    Renders the owning question only when the referenced question's answer
    matches ``equals`` (exact match for scalar answers; membership for
    multi_choice) *and* the referenced question is itself rendered -- rules
    may chain, and ``backend/recruiting/form_visibility.py`` resolves the
    chain through to its root. That module also enforces the rule at submit
    time: answers to questions the form was not showing are dropped, and
    ``required`` is checked only against the ones it was.
    """

    question_id: str
    equals: str


class QuestionDto(BaseRequestDto):
    """One submission-form question (self-written compact model, no @rjsf)."""

    id: str
    type: QuestionType
    label: str
    # Optional explanatory text shown to the applicant under the label.
    # Universal across all question types, so it is intentionally excluded
    # from the per-type foreign-field check in validate_type_fields.
    description: str | None = None
    required: bool = False
    show_when: ShowWhenDto | None = None
    # Universal like ``description``: who the question is shown to. Absent
    # means everyone.
    audience: Literal["internal", "external"] | None = None
    options: list[str] | None = None
    max_selections: int | None = None
    # Characters, not words: a word count splits on whitespace and so means
    # nothing for an answer written in Chinese, where one limit would bind
    # for some candidates and never for others.
    max_length: int | None = None
    expected_value: str | None = None

    @field_validator("label")
    @classmethod
    def label_nonempty(cls, v: str) -> str:
        """Reject blank labels (whitespace already stripped by BaseRequestDto).

        Args:
            v (str): The candidate label.

        Returns:
            str: The validated, non-empty label.

        Raises:
            ValueError: If the label is empty.
        """
        if not v:
            raise ValueError("Question label must be non-empty")
        return v

    @model_validator(mode="after")
    def validate_type_fields(self) -> "QuestionDto":
        """Enforce per-type field presence/bounds and reject foreign fields.

        Returns:
            QuestionDto: self, when valid.

        Raises:
            ValueError: If a field is set that the type does not allow, or a
                required-by-type field is missing/invalid.
        """
        allowed = _ALLOWED_FIELDS[self.type]
        present = {
            name
            for name in (
                "options",
                "max_selections",
                "max_length",
                "expected_value",
            )
            if getattr(self, name) is not None
        }
        foreign = present - allowed
        if foreign:
            raise ValueError(f"{self.type} question may not set {sorted(foreign)}")

        if self.type in ("single_choice", "multi_choice"):
            if not self.options:
                raise ValueError(f"{self.type} requires a non-empty options list")
            if any(not opt or not opt.strip() for opt in self.options):
                raise ValueError("options entries must be non-empty")
            # Options are referenced by their text -- a showWhen rule stores it
            # in ``equals`` -- so two options reading the same are one option
            # wearing two rows: whichever the candidate picks, every rule on
            # either fires.
            if len(self.options) != len(set(self.options)):
                raise ValueError("options entries must be unique")
        if self.type == "multi_choice" and self.max_selections is not None:
            if not (1 <= self.max_selections <= len(self.options)):
                raise ValueError("max_selections must be within [1, len(options)]")
        if self.type == "long_text":
            # Required rather than defaulted here: the budget is a judgement
            # about the answer this question wants, and a number picked by the
            # server would bind the candidate to a limit no author chose. The
            # editor seeds one on every long text it creates, so an author
            # reaches this only by clearing the field.
            if self.max_length is None:
                raise ValueError("long_text requires a max_length")
            if not (1 <= self.max_length <= LONG_TEXT_MAX_LENGTH):
                raise ValueError(
                    f"max_length must be within [1, {LONG_TEXT_MAX_LENGTH}]"
                )
        if self.type == "exact_text":
            if not self.expected_value or not self.expected_value.strip():
                raise ValueError("exact_text requires a non-empty expected_value")
        return self


class FormSchemaDto(BaseRequestDto):
    """A posting's submission form: an ordered list of questions."""

    questions: list[QuestionDto] = []
    # One past the highest question number ever used on this form. Persisted
    # so a delete cannot hand a recycled id to the next question added:
    # answers are keyed by question id and every prior application's snapshot
    # still refers to the retired one. None on forms authored before this
    # field existed; the client derives a starting value from the live ids.
    next_seq: int | None = None

    @model_validator(mode="after")
    def validate_schema(self) -> "FormSchemaDto":
        """Enforce unique ids, resolvable showWhen references, and a
        non-recycling next_seq.

        Returns:
            FormSchemaDto: self, when valid.

        Raises:
            ValueError: On duplicate ids, a showWhen referencing a missing
                question or itself, or a next_seq low enough to recycle a
                question id already in use.
        """
        ids = [q.id for q in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("question ids must be unique within a form")
        by_id = {q.id: q for q in self.questions}
        for q in self.questions:
            if q.show_when is None:
                continue
            target = q.show_when.question_id
            if target == q.id:
                raise ValueError(f"question {q.id} showWhen cannot reference itself")
            if target not in by_id:
                raise ValueError(
                    f"question {q.id} showWhen references unknown question {target}"
                )
            # A rule is matched against a recorded answer, so on a choice
            # question the only values that can ever match are its options. One
            # that cannot hides the question from every candidate, for good and
            # without a word -- and since submit now drops the answers to
            # whatever the form did not show, a returning candidate's earlier
            # answer to it goes too. The screen-rule side of this cross-check
            # already exists in JobCreateDto.
            gate = by_id[target]
            if gate.type in (
                "single_choice",
                "multi_choice",
            ) and q.show_when.equals not in (gate.options or []):
                raise ValueError(
                    f"question {q.id} showWhen value {q.show_when.equals!r} "
                    f"not in options of {target}"
                )
        if self.next_seq is not None:
            floor = question_seq_floor(q.id for q in self.questions)
            if self.next_seq < floor:
                raise ValueError(
                    f"nextSeq must be at least {floor} so ids are never recycled"
                )
        return self


PipelineStage = Literal["recruiter_screening", "behavioral", "tech", "board_review"]
_ASSIGNABLE_DEFAULT_STAGES = {"recruiter_screening", "behavioral"}


class PipelineStageDto(BaseRequestDto):
    """One stage selected into a posting's pipeline."""

    stage: PipelineStage
    rounds: int
    default_assignee_id: int | None = None

    @field_validator("rounds")
    @classmethod
    def rounds_positive(cls, v: int) -> int:
        """Require at least one round.

        Args:
            v (int): The candidate round count.

        Returns:
            int: The validated round count.

        Raises:
            ValueError: If fewer than one round.
        """
        if v < 1:
            raise ValueError("rounds must be >= 1")
        return v

    @model_validator(mode="after")
    def assignee_stage_restriction(self) -> "PipelineStageDto":
        """default_assignee_id may only be pre-set on screening/behavioral.

        Returns:
            PipelineStageDto: self, when valid.

        Raises:
            ValueError: If default_assignee_id is set on tech/board_review.
        """
        if (
            self.default_assignee_id is not None
            and self.stage not in _ASSIGNABLE_DEFAULT_STAGES
        ):
            raise ValueError(
                "default_assignee_id is only allowed on recruiter_screening/behavioral"
            )
        return self


class PipelineConfigDto(BaseRequestDto):
    """A posting's interview pipeline: owners plus ordered selected stages."""

    owner_ids: list[int] = []
    # Deprecated single-owner input; merged into owner_ids by the validator
    # so postings saved before multi-owner keep round-tripping.
    owner_id: int | None = None
    # Who is told when a candidate reaches the offer stage; None tells nobody.
    onboarding_contact_ids: list[int] | None = None
    stages: list[PipelineStageDto] = []

    @model_validator(mode="after")
    def merge_legacy_owner(self) -> "PipelineConfigDto":
        """Fold legacy ``ownerId`` into ``owner_ids`` and reject duplicates.

        Returns:
            PipelineConfigDto: self, when valid.

        Raises:
            ValueError: On a duplicate owner id.
        """
        # Guard the reset with the same condition as the merge: BaseRequestDto
        # has validate_assignment=True, so an unconditional `self.owner_id =
        # None` re-triggers this validator on every assignment and never
        # bottoms out (RecursionError). Only assign when there is a legacy
        # value to clear.
        if self.owner_id is not None:
            if self.owner_id not in self.owner_ids:
                self.owner_ids = [*self.owner_ids, self.owner_id]
            self.owner_id = None
        if len(self.owner_ids) != len(set(self.owner_ids)):
            raise ValueError("owner_ids must not contain duplicates")
        return self

    @field_validator("onboarding_contact_ids")
    @classmethod
    def distinct_onboarding_contacts(cls, v: list[int] | None) -> list[int] | None:
        """Reject the same contact listed twice, and read an empty list as None
        so a posting without contacts stores no key.

        Args:
            v (list[int] | None): The contact ids.

        Returns:
            list[int] | None: The ids, or None when there are none.

        Raises:
            ValueError: On a duplicate contact id.
        """
        if v and len(v) != len(set(v)):
            raise ValueError("onboarding_contact_ids must not contain duplicates")
        return v or None

    @model_validator(mode="after")
    def no_duplicate_stages(self) -> "PipelineConfigDto":
        """Reject the same stage selected twice.

        Returns:
            PipelineConfigDto: self, when valid.

        Raises:
            ValueError: On a duplicate stage.
        """
        seen = [s.stage for s in self.stages]
        if len(seen) != len(set(seen)):
            raise ValueError("a stage may appear at most once in the pipeline")
        return self


class ScreenRuleConditionDto(BaseRequestDto):
    """The matching condition of a machine-screening rule."""

    source: Literal["email_domain", "answer", "internal_account"]
    operator: Literal["equals", "in", "not_in"] | None = None
    value: str | list[str] | None = None
    question_id: str | None = None

    @model_validator(mode="after")
    def validate_source_shape(self) -> "ScreenRuleConditionDto":
        """internal_account takes no operands; email_domain forbids question_id;
        answer requires question_id.

        email_domain also requires a non-empty value: an empty value paired
        with ``not_in`` would match every domain (``domain not in []`` is
        always true), which for a ``reject`` action means auto-rejecting
        every applicant — a dangerous silent-footgun state a blank/cleared
        "Domains" field could produce.

        Returns:
            ScreenRuleConditionDto: self, when valid.

        Raises:
            ValueError: On an illegal source/operator/question_id combination,
                or an empty email_domain value.
        """
        if self.source == "internal_account":
            if (
                self.operator is not None
                or self.value is not None
                or self.question_id is not None
            ):
                raise ValueError(
                    "internal_account condition takes no operator, value or question_id"
                )
            return self
        if self.operator is None or self.value is None:
            raise ValueError(f"{self.source} condition requires operator and value")
        if self.source == "email_domain":
            if self.question_id is not None:
                raise ValueError("email_domain condition must not set question_id")
            if self.operator not in ("equals", "in", "not_in"):
                raise ValueError("email_domain operator must be equals, in, or not_in")
            domains = self.value if isinstance(self.value, list) else [self.value]
            if not any(d.strip() for d in domains):
                raise ValueError("email_domain condition requires a non-empty value")
        else:  # answer
            if not self.question_id:
                raise ValueError("answer condition requires question_id")
            # Same footgun as the email_domain branch above, plus a sharper
            # one: ``screen_rules`` reads ``value[0]`` for the equals
            # operator, so an empty list raises IndexError inside submit and
            # every application to the posting fails with a 500.
            values = self.value if isinstance(self.value, list) else [self.value]
            if not any(str(v).strip() for v in values):
                raise ValueError("answer condition requires a non-empty value")
        return self


class ScreenRuleDto(BaseRequestDto):
    """A single machine-screening rule (condition -> action)."""

    id: str
    condition: ScreenRuleConditionDto
    action: Literal["reject", "auto_hire"]


class ScreenRulesDto(BaseRequestDto):
    """The configurable machine-screening rule set (pre-screening gate)."""

    rules: list[ScreenRuleDto] = []

    @model_validator(mode="after")
    def unique_ids(self) -> "ScreenRulesDto":
        """Reject duplicate rule ids.

        Returns:
            ScreenRulesDto: self, when valid.

        Raises:
            ValueError: On a duplicate rule id.
        """
        ids = [r.id for r in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("screen-rule ids must be unique")
        return self


class ProfileConfigDto(BaseRequestDto):
    """Per-posting profile-section requirement levels."""

    education: Literal["required", "optional", "off"] = "optional"
    work_experience: Literal["required", "optional", "off"] = "optional"
    resume: Literal["required", "optional", "off"] = "optional"
