from datetime import date, datetime

from sqlalchemy import (
    DDL,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    column,
    event,
    func,
    table,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.common.base import Base


class IssueWeeklyStatsEntity(Base):
    """One person's finished tasks in one project for one week.

    Jira and Linear share this table, and a person's tasks from both add up.
    Each keeps its own identifier in ``account``: the assignee's ldap for
    Jira, the assignee's email address (lowercase) for Linear. ``project`` is
    the Jira project id, or the Linear project id (``NO_PROJECT`` for a Linear
    issue in none). Nothing here names a Purrf user; the
    ``issue_weekly_stats_by_user`` view works out the user at query time.

    Only finished tasks are counted by week: tasks in progress or still to do
    are a count of right now, kept with the detail. ``done_points`` is Jira's
    story points; Linear's teams do not estimate, so its rows carry 0.

    The daily syncs recompute and overwrite the recent weeks; older weeks stay
    as they were last written. ``week_start`` is the Monday of the week (UTC).
    """

    __tablename__ = "issue_weekly_stats"

    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    account: Mapped[str] = mapped_column(String(255), primary_key=True)
    project: Mapped[str] = mapped_column(String(255), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)

    done: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    done_points: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="0"
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("source IN ('jira', 'linear')", name="source_check"),
        CheckConstraint(
            "EXTRACT(ISODOW FROM week_start) = 1",
            name="week_start_is_monday",
        ),
        # Every read is a date range across all accounts.
        Index("issue_weekly_stats_week_start_idx", "week_start"),
    )


# Every row of issue_weekly_stats with the Purrf user it counts towards, found
# from the row's own identifier. A Jira row's account is an ldap, whose company
# address names the user; a Linear row's account is the address itself. Either
# way it must be a confirmed address of the user. user_emails.email is unique,
# so each row matches at most one user; with none, user_id is NULL.
#
# Real environments get this view from the migration that adds the table,
# which keeps its own copy of the statement. The listener below is for
# databases built with create_all (tools/init_db, CI): autogenerate does not
# track views, so nothing else would create it there.
BY_USER_VIEW_NAME = "issue_weekly_stats_by_user"
CREATE_BY_USER_VIEW = f"""
CREATE OR REPLACE VIEW {BY_USER_VIEW_NAME} AS
SELECT s.source, s.account, s.project, s.week_start,
       s.done, s.done_points, e.user_id
FROM issue_weekly_stats s
LEFT JOIN user_emails e
  ON e.otp_confirmed
 AND lower(e.email) = CASE WHEN s.source = 'jira'
                           THEN lower(s.account) || '@circlecat.org'
                           ELSE lower(s.account) END
"""

# After every table exists, since the view reads user_emails too.
event.listen(Base.metadata, "after_create", DDL(CREATE_BY_USER_VIEW))
event.listen(
    Base.metadata, "before_drop", DDL(f"DROP VIEW IF EXISTS {BY_USER_VIEW_NAME}")
)

# The view's columns, for queries. A lightweight table() is not registered on
# Base.metadata, so create_all and autogenerate never treat it as a table.
issue_weekly_stats_by_user = table(
    BY_USER_VIEW_NAME,
    column("source"),
    column("account"),
    column("project"),
    column("week_start"),
    column("done"),
    column("done_points"),
    column("user_id"),
)
