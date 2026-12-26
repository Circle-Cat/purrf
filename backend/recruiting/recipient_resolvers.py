"""Who needs to know about each recruiting event.

Recipients are derived from data already in the database -- job owners,
current assignees, and the participants named on a review or a comment --
rather than from a subscription table.

Every recipient resolved *here* is internal staff -- the notifications that
reach outside the company are mentorship's, resolved in
``backend/mentorship/recipient_resolvers.py``. The only recipient
``record_event`` subtracts is the actor. An internal member who owns a
posting and applies to it is therefore still resolved as an owner of their
own application; the legacy write sites excluded that case explicitly.

Importing this module registers every resolver. ``fast_app_factory`` imports
it once at startup for that side effect.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.recruiting_enums import RecruitingEvent
from backend.communication.thread_recipients import (
    thread_senders,
    thread_senders_else,
)
from backend.entity.event_entity import EventEntity
from backend.notification_management.recipient_registry import (
    Resolver,
    register_recipients,
)
from backend.recruiting.pipeline_owners import (
    normalized_owner_ids,
    onboarding_contact_ids,
)
from backend.repository.application_assignment_repository import (
    ApplicationAssignmentRepository,
)
from backend.repository.application_comment_mention_repository import (
    ApplicationCommentMentionRepository,
)
from backend.repository.job_repository import JobRepository
from backend.repository.approval_request_repository import (
    ApprovalRequestRepository,
)

# Stateless, so one module-level instance serves every resolver.
_assignment_repository = ApplicationAssignmentRepository()
_job_repository = JobRepository()
_approval_request_repository = ApprovalRequestRepository()
_mention_repository = ApplicationCommentMentionRepository()


def _required_id(event: EventEntity, key: str) -> int:
    """Read an id that the event must carry in ``details``.

    Args:
        event (EventEntity): The event being recorded.
        key (str): The details key naming the row the recipients come from.

    Returns:
        int: The id stored under ``key``.

    Raises:
        ValueError: If the key is absent or null. An event of this type
            without its pointer can only resolve to nobody, and this is the
            one place that can still say so out loud -- a write site that
            spells the key differently would otherwise notify no one, with no
            exception and no log.
    """
    value = event.details.get(key)
    if value is None:
        raise ValueError(f"{event.event_type!r} requires details[{key!r}]")
    return value


async def _review_participant(
    session: AsyncSession, event: EventEntity, field: str
) -> set[int]:
    """Resolve one participant of the review the event names.

    The review row is the truth about who opened it and who is waiting on it,
    so the event carries only its id.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``details["reviewId"]``
            names the review.
        field (str): The approval request attribute holding the user id
            wanted -- ``"reviewer_id"`` or ``"raised_by"``.

    Returns:
        set[int]: The single user id in that field.

    Raises:
        ValueError: If the event carries no review id, or names a review that
            does not exist.
    """
    review_id = _required_id(event, "reviewId")
    review = await _approval_request_repository.get(session, review_id)
    if review is None:
        raise ValueError(f"{event.event_type!r} names unknown review {review_id}")
    return {getattr(review, field)}


async def _owners_only(session: AsyncSession, event: EventEntity) -> set[int]:
    """Resolve recipients as just the job's owners.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id.

    Returns:
        set[int]: The job's owner user ids.
    """
    job = await _job_repository.get_by_application_id(session, event.subject_id)
    return set() if job is None else set(normalized_owner_ids(job.pipeline_config))


async def _owners_and_assignees(session: AsyncSession, event: EventEntity) -> set[int]:
    """Resolve recipients as the job's owners plus whoever is responsible now.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id.

    Two reads rather than one. They were a single statement once, the
    assignee ids riding along as a subquery on the owners' select, which
    saved a round trip at the cost of one query that no repository owns --
    it spanned job, application, application_assignment and users. Each half
    is now a plain read of the table it is about. This runs once per event
    recorded, immediately before an email leaves the process, so the second
    round trip buys the boundary for nothing that can be measured.

    Returns:
        set[int]: Union of owner user ids and current assignee user ids.
    """
    return await _owners_only(session, event) | await _assignees_only(session, event)


async def _assignees_only(session: AsyncSession, event: EventEntity) -> set[int]:
    """Resolve recipients as whoever is responsible for the application now.

    Owners are excluded: the events resolved this way accompany another event
    that already reaches them, and notifying them twice for one action reads
    as duplicate applications in the bell.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id.

    Returns:
        set[int]: Current assignee user ids (empty if nobody active holds it).
    """
    return await _assignment_repository.get_current_assignee_ids(
        session, event.subject_id
    )


@register_recipients(RecruitingEvent.NEW_MEMBER_EXPECTED, subject_type="application")
async def _onboarding_contacts(session: AsyncSession, event: EventEntity) -> set[int]:
    """The people the posting names to follow up on a new member's onboarding.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id.

    Returns:
        set[int]: The posting's onboarding contacts.
    """
    job = await _job_repository.get_by_application_id(session, event.subject_id)
    return set() if job is None else set(onboarding_contact_ids(job.pipeline_config))


@register_recipients(RecruitingEvent.REVIEW_OPENED, subject_type="job")
async def _review_opened(session: AsyncSession, event: EventEntity) -> set[int]:
    """Whoever can decide the review, read off the review row.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is a job
            id and ``details["reviewId"]`` names the review.

    Returns:
        set[int]: The reviewer's user id.

    Raises:
        ValueError: If the event carries no review id, or names no review.
    """
    return await _review_participant(session, event, "reviewer_id")


@register_recipients(RecruitingEvent.REVIEW_REASSIGNED, subject_type="job")
async def _review_reassigned(session: AsyncSession, event: EventEntity) -> set[int]:
    """Whoever the review now waits on, read off the row it was just moved on.

    The same column ``_review_opened`` reads, because the question is the
    same: who has to decide this. The previous reviewer is not told -- the
    reassignment exists for the case where they can no longer sign in, and
    this is the submitter redirecting their own question rather than anybody
    being relieved of a duty. ``details["previousReviewerId"]`` is there for
    the timeline, not for the fan-out.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is a job
            id and ``details["reviewId"]`` names the review.

    Returns:
        set[int]: The new reviewer's user id.

    Raises:
        ValueError: If the event carries no review id, or names no review.
    """
    return await _review_participant(session, event, "reviewer_id")


@register_recipients(RecruitingEvent.REVIEW_DECIDED, subject_type="job")
async def _review_decided(session: AsyncSession, event: EventEntity) -> set[int]:
    """Whoever the closing of the review is news to: the submitter waiting on
    the verdict, or, when the submitter withdrew it, the reviewer it was
    waiting on.

    Not the job's owners: submitting for review is gated on permission rather
    than ownership, so the person waiting need not be an owner of the posting
    they sent up.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is a job
            id and ``details["reviewId"]`` names the review.

    Returns:
        set[int]: The submitter's user id, or the reviewer's for a withdrawal.

    Raises:
        ValueError: If the event carries no review id, or names no review.
    """
    if event.details.get("decision") == "withdrawn":
        return await _review_participant(session, event, "reviewer_id")
    return await _review_participant(session, event, "raised_by")


@register_recipients(RecruitingEvent.MENTIONED, subject_type="application")
async def _mentioned(session: AsyncSession, event: EventEntity) -> set[int]:
    """The users named in the comment, read off the mention rows.

    ``add_comment`` persists one ``application_comment_mention`` row per
    mention in the same transaction, so the comment id is all the event needs
    to carry. The author is not excluded here -- ``record_event`` already
    subtracts the actor.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id and ``details["commentId"]`` names the comment.

    Returns:
        set[int]: The mentioned user ids.

    Raises:
        ValueError: If the event carries no comment id, or the comment has no
            mention rows -- an @-mention event that reaches nobody is a write
            site bug, not a state worth recording silently.
    """
    comment_id = _required_id(event, "commentId")
    rows = await _mention_repository.get_by_comment_ids(session, [comment_id])
    mentioned = {row.mentioned_user_id for row in rows}
    if not mentioned:
        raise ValueError(
            f"{event.event_type!r} names comment {comment_id}, which mentions nobody"
        )
    return mentioned


@register_recipients(RecruitingEvent.EMAIL_BOUNCED, subject_type="application")
async def _email_senders(session: AsyncSession, event: EventEntity) -> set[int]:
    """Whoever sent a message in the thread the reply arrived on, through Purrf.

    Told because they are the one waiting on the answer, whether or not they
    still own the posting. A bounce goes to the same people: it is their
    message that did not arrive. Nobody when every message in the thread was sent
    from the Gmail web UI, which records no sender -- that is a state, not a
    write-site bug.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id and ``details["threadId"]`` names the thread.

    Returns:
        set[int]: The senders' user ids.

    Raises:
        ValueError: If the event carries no thread id.
    """
    return await thread_senders(session, _required_id(event, "threadId"))


@register_recipients(RecruitingEvent.EMAIL_RECEIVED, subject_type="application")
async def _email_senders_else_owners(
    session: AsyncSession, event: EventEntity
) -> set[int]:
    """Whoever sent into the thread through Purrf, else the job's owners.

    A thread nobody has written into through Purrf -- an Inbox inquiry
    assigned to the application before anyone replied, or one answered only
    from the Gmail web UI -- has no one waiting on the reply, so the owners
    are told instead of nobody.

    Args:
        session (AsyncSession): Session inside the caller's open transaction.
        event (EventEntity): The event being recorded; ``subject_id`` is an
            application id and ``details["threadId"]`` names the thread.

    Returns:
        set[int]: The senders' user ids, or the job's owner user ids (empty
            when the application has no job or the job no owners).

    Raises:
        ValueError: If the event carries no thread id.
    """
    return await thread_senders_else(
        session,
        _required_id(event, "threadId"),
        lambda: _owners_only(session, event),
    )


_APPLICATION_RESOLVERS: dict[str, Resolver] = {
    RecruitingEvent.APPLICATION_SUBMITTED: _owners_only,
    RecruitingEvent.AUTO_REJECTED: _owners_only,
    RecruitingEvent.BLACKLISTED: _owners_only,
    RecruitingEvent.SUB_STATUS_CHANGED: _owners_only,
    RecruitingEvent.EVALUATION_CONFIRMED: _owners_only,
    RecruitingEvent.STAGE_CHANGED: _owners_and_assignees,
    RecruitingEvent.ROUND_ADVANCED: _owners_and_assignees,
    RecruitingEvent.REASSIGNED: _owners_and_assignees,
    RecruitingEvent.INTERVIEW_SCHEDULED: _owners_and_assignees,
    RecruitingEvent.INTERVIEW_UPDATED: _owners_and_assignees,
    RecruitingEvent.INTERVIEW_CANCELLED: _owners_and_assignees,
    RecruitingEvent.AUTO_ASSIGNED: _assignees_only,
}


def _register_application_resolvers() -> None:
    """Register every event type whose subject is an application.

    The wiring is a table, one row per event type, so which shape an event
    gets is read rather than traced. Types whose subject is something else
    use the ``register_recipients`` decorator directly.
    """
    for event_type, resolver in _APPLICATION_RESOLVERS.items():
        register_recipients(event_type, subject_type="application")(resolver)


_register_application_resolvers()
