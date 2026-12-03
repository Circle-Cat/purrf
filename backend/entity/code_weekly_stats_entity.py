from datetime import date, datetime

from sqlalchemy import (
    DDL,
    CheckConstraint,
    Date,
    DateTime,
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


class CodeWeeklyStatsEntity(Base):
    """One person's code activity in one repository for one week.

    Gerrit and GitHub share this table. Each keeps its own identifier in
    ``account``: the ldap for Gerrit, the numeric GitHub user id (as text) for
    GitHub. Nothing here names a Purrf user; the ``code_weekly_stats_by_user``
    view works out the user at query time, because which person a GitHub
    account belongs to changes when someone fills in or corrects their profile.

    Gerrit rows are a one-off archive and are never rewritten. GitHub rows for
    recent weeks are recomputed and overwritten by the daily sync.

    ``week_start`` is the Monday of the week (UTC), the same weeks Gerrit's
    Redis buckets used.
    """

    __tablename__ = "code_weekly_stats"

    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    account: Mapped[str] = mapped_column(String(255), primary_key=True)
    repo: Mapped[str] = mapped_column(String(255), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)

    merged: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    loc_merged: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    reviewed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    closed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("source IN ('gerrit', 'github')", name="source_check"),
        CheckConstraint(
            "EXTRACT(ISODOW FROM week_start) = 1",
            name="week_start_is_monday",
        ),
        # Every read is a date range across all accounts.
        Index("code_weekly_stats_week_start_idx", "week_start"),
    )


# Every row of code_weekly_stats with the Purrf user it counts towards, found
# from the row's own identifier rather than by picking one ldap per user, so a
# person holding two company addresses keeps all of their rows. A GitHub row
# goes through users.github_user_id; a Gerrit row's account is an ldap, whose
# company address names the user. Each join matches at most one row:
# github_user_id and user_emails.email are both unique. With no such user,
# user_id is NULL.
#
# Real environments get this view from migration f320a5c564a7, which keeps its
# own copy of the statement. The listener below is for databases built with
# create_all (tools/init_db, CI): autogenerate does not track views, so nothing
# else would create it there.
BY_USER_VIEW_NAME = "code_weekly_stats_by_user"
CREATE_BY_USER_VIEW = f"""
CREATE OR REPLACE VIEW {BY_USER_VIEW_NAME} AS
SELECT s.source, s.account, s.repo, s.week_start,
       s.merged, s.loc_merged, s.reviewed, s.closed,
       CASE WHEN s.source = 'github' THEN gh.user_id ELSE gr.user_id END AS user_id
FROM code_weekly_stats s
LEFT JOIN users gh
  ON s.source = 'github' AND gh.github_user_id::text = s.account
LEFT JOIN user_emails gr
  ON s.source = 'gerrit'
 AND gr.otp_confirmed
 AND lower(gr.email) = lower(s.account) || '@circlecat.org'
"""

# After every table exists, since the view reads users and user_emails too.
event.listen(Base.metadata, "after_create", DDL(CREATE_BY_USER_VIEW))
event.listen(
    Base.metadata, "before_drop", DDL(f"DROP VIEW IF EXISTS {BY_USER_VIEW_NAME}")
)

# The view's columns, for queries. A lightweight table() is not registered on
# Base.metadata, so create_all and autogenerate never treat it as a table.
code_weekly_stats_by_user = table(
    BY_USER_VIEW_NAME,
    column("source"),
    column("account"),
    column("repo"),
    column("week_start"),
    column("merged"),
    column("loc_merged"),
    column("reviewed"),
    column("closed"),
    column("user_id"),
)
