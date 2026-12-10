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


class ChatWeeklyStatsEntity(Base):
    """One person's chat messages in one place for one week.

    Google Chat and Teams share this table, and a person's messages from both
    add up. ``ldap`` is the sender as the message indexes name them.
    ``space`` is the Google Chat space id; Teams messages are not kept by
    chat, so their rows carry an empty ``space``. A message counts in the
    week it was sent (UTC), and only while it is not deleted.

    The weekly recount overwrites the recent weeks; older weeks stay as they
    were last written. ``week_start`` is the Monday of the week (UTC).
    """

    __tablename__ = "chat_weekly_stats"

    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    ldap: Mapped[str] = mapped_column(String(255), primary_key=True)
    space: Mapped[str] = mapped_column(String(255), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)

    messages: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("source IN ('google', 'microsoft')", name="source_check"),
        CheckConstraint(
            "EXTRACT(ISODOW FROM week_start) = 1",
            name="week_start_is_monday",
        ),
        # Every read is a date range across all people.
        Index("chat_weekly_stats_week_start_idx", "week_start"),
    )
