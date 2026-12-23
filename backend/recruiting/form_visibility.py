"""Which submission-form questions a candidate actually saw.

Python twin of ``frontend/src/pages/Recruiting/postings/questionVisibility.js``.
The two must agree exactly, because this side *deletes* what it leaves out:
the renderer decides what the candidate is shown, and this module decides
which answers survive the write. Were this side the stricter of the two, an
answer the candidate gave to a question the form displayed would be dropped
silently, with no earlier version to recover it from; were it the looser, a
key the renderer will not show would be stored and surface as a stray entry
in the reviewer's "Other recorded answers" group.

Form schemas live in a JSONB column and are stored camelCase — their contents
never pass through a request DTO's alias generator — so keys are read here as
``showWhen`` / ``questionId``.

The two are pinned to one another by the shared cases in
``tests/shared/form_visibility_vectors.json``, which both test suites load.
"""


def _matches(answer, target) -> bool:
    """Whether a recorded answer satisfies a showWhen rule's ``equals``."""
    if isinstance(answer, list):
        return target in answer
    return answer == target


def _is_evaluable(rule) -> bool:
    """Whether a showWhen rule states a condition at all.

    A rule has to name both the gate to read and the value to compare against.
    Anything else -- no rule, an empty object, a half-written one, a non-dict
    left by a hand-edited row -- expresses no condition, so the question it
    sits on is unconditional.

    A rule that names both but points at a question that is not on the form
    *does* state a condition, one nothing can satisfy, and so hides its
    question. The distinction matters because this module deletes the answers
    to whatever it leaves out: an unreadable rule must not be the reason an
    answer disappears.

    Args:
        rule: The question's ``showWhen`` value, whatever the column holds.

    Returns:
        bool: True when the rule can be resolved against an answer.
    """
    return isinstance(rule, dict) and "questionId" in rule and "equals" in rule


def _audience_allows(question: dict, is_internal: bool) -> bool:
    """Whether the question's ``audience`` admits this viewer.

    ``"internal"`` is for internal accounts only and ``"external"`` for the
    rest. Any other value, or none, restricts nothing: an unreadable audience
    must not be the reason an answer disappears.
    """
    audience = question.get("audience")
    if audience == "internal":
        return is_internal
    if audience == "external":
        return not is_internal
    return True


def visible_questions(
    form_schema: dict | None, answers: dict, *, is_internal: bool
) -> list[dict]:
    """The questions the form displays for these answers, in schema order.

    Visibility is transitive: a question is shown when its own rule matches
    *and* the question that rule points at is itself shown. A rule may target
    another gated question, so resolving each rule in isolation would keep a
    question whose own gate is hidden, and would decide that from the stale
    answer still sitting under the hidden gate. Since ``prune_answers``
    deletes that stale answer, the next write would then resolve the same
    form differently and drop one more layer -- evaluating the chain through
    to its root is what makes pruning idempotent.

    A question whose ``audience`` excludes the viewer is hidden before its
    ``showWhen`` is read, and hides whatever is gated on it.

    Args:
        form_schema (dict | None): The job's live form schema.
        answers (dict): Answers keyed by question id.
        is_internal (bool): Whether the applicant is an internal account.

    Returns:
        list[dict]: The visible subset of ``form_schema["questions"]``.
    """
    questions = (form_schema or {}).get("questions") or []
    by_id = {q.get("id"): q for q in questions}
    resolved: dict = {}

    def visible(question: dict) -> bool:
        if not _audience_allows(question, is_internal):
            return False
        show_when = question.get("showWhen")
        if not _is_evaluable(show_when):
            return True
        question_id = question.get("id")
        if question_id in resolved:
            return resolved[question_id]
        # Seed False before recursing so a cycle terminates. The schema
        # validator rejects a self-reference but not a longer loop, and
        # nothing in a loop has a reachable gate, so none of it is shown.
        resolved[question_id] = False
        gate = by_id.get(show_when.get("questionId"))
        shown = (
            gate is not None
            and visible(gate)
            and _matches(answers.get(gate.get("id")), show_when.get("equals"))
        )
        resolved[question_id] = shown
        return shown

    return [q for q in questions if visible(q)]


def audience_schema(form_schema: dict | None, *, is_internal: bool) -> dict | None:
    """The form schema as this viewer's account type may ever see it.

    Drops each question whose ``audience`` excludes the viewer, and every
    question gated (directly or through a chain) on one of them, since no
    answer can ever show it. ``showWhen`` between the questions that remain
    is left for the client to resolve. Other schema keys are kept as is.

    Args:
        form_schema (dict | None): The job's live form schema.
        is_internal (bool): Whether the viewer is an internal account.

    Returns:
        dict | None: A new schema dict, or ``form_schema`` itself when empty.
    """
    if not form_schema:
        return form_schema
    questions = form_schema.get("questions") or []
    by_id = {q.get("id"): q for q in questions}
    reachable: dict = {}

    def keep(question: dict) -> bool:
        if not _audience_allows(question, is_internal):
            return False
        show_when = question.get("showWhen")
        if not _is_evaluable(show_when):
            return True
        question_id = question.get("id")
        if question_id in reachable:
            return reachable[question_id]
        reachable[question_id] = False
        gate = by_id.get(show_when.get("questionId"))
        reachable[question_id] = gate is not None and keep(gate)
        return reachable[question_id]

    return {**form_schema, "questions": [q for q in questions if keep(q)]}


def prune_answers(
    form_schema: dict | None, answers: dict, *, is_internal: bool
) -> dict:
    """Answers narrowed to what the form was showing when they were written.

    The client keeps its answer state without cropping it, so a candidate who
    changes an answer that hides a dependent question — or who resumes a draft
    after an owner deletes a question — submits the stale value underneath.
    Only the current state is meaningful, so the stale keys are dropped at
    write time rather than stored and explained away later.

    Idempotent: pruning an already-pruned set of answers is a no-op.

    Args:
        form_schema (dict | None): The job's live form schema.
        answers (dict): Answers keyed by question id, as submitted.
        is_internal (bool): Whether the applicant is an internal account.

    Returns:
        dict: The kept answers — one entry per visible question that has a
        recorded value.
    """
    kept = {}
    for question in visible_questions(form_schema, answers, is_internal=is_internal):
        question_id = question.get("id")
        # A schema question with no id cannot own an answer. Unreachable on
        # this side -- JSONB keys are strings, so ``None`` never matches one --
        # and kept only to mirror the JS twin, where the same lookup coerces
        # a missing id to the string "undefined" and would resurrect a stray
        # key of that name. The shared vector covers the JS half.
        if question_id is None:
            continue
        if question_id in answers:
            kept[question_id] = answers[question_id]
    return kept
