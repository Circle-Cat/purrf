from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.common.base import Base


class MeetingWeeklyStatsEntity(Base):
    """One person's Google Meet time on one calendar for one week.

    ``ldap`` is the attendee as the attendance records name them.
    ``calendar_id`` is the shared calendar the meeting is on, or ``personal``
    for a meeting on a member's own calendar, as the calendar sync files it.
    A meeting counts in the week it starts (UTC), even when it runs past
    midnight on Sunday.

    ``seconds`` adds up every stretch the person was in the meeting, and
    ``meetings`` counts the meetings they joined.

    The daily calendar sync recomputes and overwrites the recent weeks; an
    older week's row is only ever replaced by one with more time.
    ``week_start`` is the Monday of the week (UTC).
    """

    __tablename__ = "meeting_weekly_stats"

    ldap: Mapped[str] = mapped_column(String(255), primary_key=True)
    calendar_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)

    seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    meetings: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "EXTRACT(ISODOW FROM week_start) = 1",
            name="week_start_is_monday",
        ),
        # Every read is a date range across all people.
        Index("meeting_weekly_stats_week_start_idx", "week_start"),
    )
