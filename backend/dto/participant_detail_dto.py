"""What the admin console's page for one person in one round reads and
writes."""

from datetime import datetime

from pydantic import Field

from backend.common.mentorship_enums import ParticipantNoteTag
from backend.dto.base_dto import BaseDto
from backend.dto.base_request_dto import BaseRequestDto
from backend.dto.block_dto import PendingBlockRequestDto
from backend.dto.mentorship_approval_dto import ApprovalPairDto, ApprovalPersonDto
from backend.dto.participant_search_dto import (
    MarkCountsDto,
    ParticipantRowDto,
    PersonRowDto,
)
from backend.dto.round_feedback_dto import ParticipantFeedbackDto

NOTE_MAX_LENGTH = 5000


class DetailRoundDto(BaseDto):
    round_id: int
    name: str
    required_meetings: int | None = None
    # Writes on the page are offered only while this is true.
    in_progress: bool
    # "First contact with mentor": a live pair with no meeting held by then
    # is flagged on the page.
    first_meeting_deadline_at: datetime | None = None


class ParticipantNoteDto(BaseDto):
    note_id: int
    tag: ParticipantNoteTag | None = None
    body: str
    pair_id: int | None = None
    # Set when an approval wrote the note.
    request_id: int | None = None
    # The notification a ``notified`` note records.
    notification_stage: str | None = None
    author: ApprovalPersonDto
    created_at: datetime


class PendingRequestDto(BaseDto):
    """A request about this person in this round waiting on a reviewer. Who
    raised it is included: only they may withdraw or reassign it."""

    request_id: int
    action: str
    raised_by: ApprovalPersonDto
    reviewer: ApprovalPersonDto
    pair_id: int | None = None
    pair: ApprovalPairDto | None = None
    reason: str | None = None
    created_at: datetime | None = None


class RejectedRequestDto(BaseDto):
    """A request about this person in this round that was rejected, for their
    timeline. Only the named reviewer may decide, so ``reviewer`` is who
    rejected it and ``decision_comment`` is their reason."""

    request_id: int
    action: str
    raised_by: ApprovalPersonDto
    reviewer: ApprovalPersonDto
    pair_id: int | None = None
    pair: ApprovalPairDto | None = None
    reason: str | None = None
    decision_comment: str | None = None
    decided_at: datetime | None = None


class ParticipationHistoryRowDto(ParticipantRowDto):
    """A participation history row with the search row's exemption status."""


class ParticipantDetailDto(BaseDto):
    person: PersonRowDto
    round: DetailRoundDto
    # None when the person has not registered for the round.
    registration: ParticipantRowDto | None = None
    exempted: bool
    # Effective marks in the viewed round, including for unregistered people.
    marks: MarkCountsDto = Field(default_factory=MarkCountsDto)
    # None when the round asks no feedback of them: they had no pair in it.
    feedback: ParticipantFeedbackDto | None = None
    notes: list[ParticipantNoteDto]
    pending_block_request: PendingBlockRequestDto | None = None
    pending_requests: list[PendingRequestDto]
    # Rejected ones leave no note, so the timeline reads them from here.
    rejected_requests: list[RejectedRequestDto] = []
    # Rounds they registered for that ended before this one, newest first.
    history: list[ParticipationHistoryRowDto]


class ParticipantNoteCreateDto(BaseRequestDto):
    body: str = Field(min_length=1, max_length=NOTE_MAX_LENGTH)
