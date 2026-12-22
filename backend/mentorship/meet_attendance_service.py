import asyncio
from datetime import datetime, timezone, timedelta
from dateutil.parser import isoparse
from intervaltree import Interval, IntervalTree
from itertools import combinations
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from backend.dto.google_meeting_detail_dto import GoogleMeetingDetailDto
from backend.dto.meeting_slot_request_dto import ALLOWED_DURATION_MINUTES
from backend.entity.users_entity import UsersEntity

# Configuration Constants
LATE_THRESHOLD = timedelta(minutes=5)
# Ignore "noise" records shorter than 60 seconds
MIN_VALID_SESSION_STRICT = 60
# Specific meeting room hardware ID CN-CAN-BAOLI-5-519-Lihua (5) [GVC]
EXCLUDED_GOOGLE_USER_IDS = {"100580340666352382634"}
# Required overlapping duration ratio for a "successful" meeting
MIN_INTERACTION_RATIO = 0.8
ATTENDANCE_WINDOW_DELTA = timedelta(hours=3)
# The longest meeting anyone can create: ALLOWED_DURATION_MINUTES is enforced
# by the shared meeting-slot DTO base, which the batch-create and reschedule
# DTOs both use, so this is a real ceiling rather than a guess. Derived from
# that set instead of restated, so the two cannot drift.
MAX_MEETING_DURATION = timedelta(minutes=max(ALLOWED_DURATION_MINUTES))
# The columns that together make up one attendance result.
ATTENDANCE_RESULT_COLUMNS = (
    "is_completed",
    "absent_user_id",
    "late_user_ids",
    "has_unknown_absent",
    "has_unknown_late",
    "has_insufficient_duration",
)
# Top N anonymous participants ranked by total time spent
TOP_ANONYMOUS_USERS = 3


class MeetAttendanceService:
    """
    Service for synchronizing and analyzing Google Meet attendance for mentorship pairs.

    Logic:
        - Prioritizes identified users (by email or Google UID) and falls back to anonymous
          participant data when identity cannot be resolved.
        - Lateness is measured against a fixed anchor at the scheduled start time.
        - Meeting success is defined by the overlapping presence of mentor and mentee
          exceeding the required interaction ratio.
        - Both mentor and mentee can independently be marked as late.
    """

    def __init__(
        self,
        logger,
        google_service,
        mentorship_pairs_repository,
        mentorship_round_repository,
        users_repository,
        user_identities_repository,
        user_emails_repository,
        mentorship_meeting_repository,
    ):
        """
        Args:
            logger: Logging instance for error and info tracking.
            google_service: Interface for Google Workspace Meet API.
            mentorship_pairs_repository: Repository for mentorship pair data.
            mentorship_round_repository: Repository for mentorship round data.
            users_repository: Repository for user profile data.
            user_identities_repository: Repository for user identity rows, used to
                resolve mentor/mentee Google subject identifiers.
            user_emails_repository: Repository for user email rows, used to match
                participants against a mentor/mentee's alternative (non-primary)
                emails.
            mentorship_meeting_repository: Data access for individual
                mentorship meeting rows (``mentorship_meeting`` table). The
                sweep reads pending GOOGLE rows through this and writes its
                findings directly onto them, instead of rewriting
                ``mentorship_pairs.meeting_log``.
        """
        self.logger = logger
        self.google_service = google_service
        self.mentorship_pairs_repository = mentorship_pairs_repository
        self.mentorship_round_repository = mentorship_round_repository
        self.users_repository = users_repository
        self.user_identities_repository = user_identities_repository
        self.user_emails_repository = user_emails_repository
        self.mentorship_meeting_repository = mentorship_meeting_repository

    async def sync_attendance(self, session: AsyncSession, lookback_hours: int) -> dict:
        """
        Reconciles pending Google meetings against Meet, for every currently
        selectable round.

        The sweep starts from OUR rows, not from Google's: for each selectable
        round it takes that round's pending GOOGLE meetings whose slot is worth
        checking now, then asks Meet for each one by the meeting code already
        stored on that row. It no longer lists every conference the service
        account can see -- that enumerated other teams' interviews too, cost a
        second API call per space just to learn its meeting code, and threw
        nearly all of that away. Each selected meeting now costs exactly one
        Meet call, and the 3-hour affinity window travels to Google as a filter
        instead of being applied to a wider result set here.

        Only meetings starting inside their OWN round's meeting window -- match
        notification through the meetings-completion deadline -- are synced.
        Pairs may schedule as many meetings as they like; anything starting
        after the deadline is a private arrangement Purrf does not track.

        Rounds are still not supposed to overlap, and more than one selectable
        round is still reported -- at INFO now, since every one of them is
        synced, each against its own window, so it is routine rather than an
        anomaly. Syncing only one would silently strand the
        others' meetings: a round stays selectable for ``grace`` past its
        deadline, so a round starting the moment another ends is selectable
        alongside it, and a meeting at the very start of the newer window would
        drop out of this sweep's reach before that round ever got a turn. That
        is exactly the loss the round-window filter exists to prevent, so the
        seam between two rounds must not reintroduce it.

        Args:
            session: SQLAlchemy database session for transactional operations.
            lookback_hours: How far back from now this run reaches. A meeting is
                selected when its own affinity window overlaps that interval, so
                the selection bounds are wider than the lookback on both sides.

        Returns:
            A summary dict. Every count below is a TOTAL across all rounds
            processed by this run:
                - round_ids (list[int]): IDs of the rounds processed, in the
                  order they were processed (ascending round_id).
                - pairs_updated (int): Number of distinct pairs whose
                  completed_count was recomputed and committed. Counted once
                  per pair for the whole sweep, not once per round.
                - meetings_selected (int): Number of pending meetings this run
                  picked up. Equals reconciled + not_yet_due + in_progress +
                  no_show + set_by_admin + failed.
                - meetings_reconciled (int): Number of meetings that had a
                  conference record and were written back.
                - meetings_completed (int): Of those, how many came out
                  successfully completed.
                - meetings_absent (int): Of those, how many recorded an absence.
                - meetings_not_yet_due (int): Meetings with no conference
                  record yet, but whose 3-hour grace period has not closed --
                  a conference may still appear on a later run. Pure noise,
                  since every upcoming meeting is selected up to
                  ATTENDANCE_WINDOW_DELTA ahead of now.
                - meetings_in_progress (int): Meetings with a conference
                  record right now, just not one Meet will hand back yet
                  because it has no end_time. Also noise -- it resolves
                  itself once the call ends.
                - meetings_no_show (int): Meetings whose slot and full grace
                  period have both passed with no conference ever recorded --
                  nobody joined. This is the only actionable count; it is
                  also logged at INFO per meeting.
                - meetings_set_by_admin (int): Meetings skipped because an
                  admin has set their attendance -- one the selection query
                  already excluded never gets here, so in practice this counts
                  corrections an admin saved while this run was calling Meet.
                - meetings_changed_meanwhile (int): Meetings not written
                  because they were moved or deleted while this run was
                  calling Meet, so the result no longer fits them.
                - meetings_failed (int): Number of meetings that raised while
                  being processed, plus every meeting a failed round had
                  already selected but not yet classified.
                - rounds_failed (int): Number of rounds that raised outside the
                  per-meeting handler (their pair fetch, selection query or
                  user preload). Such a round is abandoned, the remaining
                  rounds still run, and its selected-but-unclassified meetings
                  are charged to meetings_failed so the invariant below holds
                  on that path too.
            The additive invariant holds on the aggregate on every path:
            meetings_selected == meetings_reconciled + meetings_not_yet_due +
            meetings_in_progress + meetings_no_show + meetings_set_by_admin +
            meetings_changed_meanwhile + meetings_failed.
            Returns an empty dict when no round is currently selectable.
        """
        # The grace only widens which ROUNDS stay selectable, never which
        # meetings do -- it has to cover the latest still-reconcilable meeting:
        # one starting right at the deadline, running the longest allowed
        # duration, whose conference may begin up to ATTENDANCE_WINDOW_DELTA
        # after that, and which a run reaching `lookback_hours` back can still
        # pick up. Do not pass it to the meeting selection below: that would
        # re-admit exactly the post-deadline meetings the round window exists
        # to exclude.
        grace = (
            timedelta(hours=lookback_hours)
            + ATTENDANCE_WINDOW_DELTA
            + MAX_MEETING_DURATION
        )
        running_rounds = await self.mentorship_round_repository.get_running_rounds(
            session, grace
        )
        if not running_rounds:
            self.logger.info(
                "[MeetAttendanceService] sync_attendance: not in meeting window, skipping"
            )
            return {}
        if len(running_rounds) > 1:
            # INFO, not WARNING: now that every selectable round is synced,
            # more than one being selectable at once is routine -- it happens
            # at every round boundary during the post-deadline grace below --
            # not an anomaly to flag. Naming them keeps the situation
            # diagnosable, and note a round can be selectable while its meeting
            # window is already shut, sitting out its post-deadline grace.
            self.logger.info(
                "[MeetAttendanceService] %d rounds are selectable at once "
                "(overlapping timelines, or one still inside its post-deadline "
                "grace); syncing all of them: %s",
                len(running_rounds),
                [r.round_id for r in running_rounds],
            )
        self.logger.debug(
            "[MeetAttendanceService] sync_attendance: round_ids=%s, lookback_hours=%s",
            [r.round_id for r in running_rounds],
            lookback_hours,
        )

        # One clock for the whole sweep, so every round is measured against the
        # same instant and the run cannot straddle a boundary mid-loop.
        now = datetime.now(timezone.utc)
        lookback = timedelta(hours=lookback_hours)

        summary = {
            # Appended as each round is entered, unconditionally and before
            # that round's own try -- so this is every round this run
            # selected, whether or not it went on to raise. `rounds_failed`
            # is what distinguishes the ones that died.
            "round_ids": [],
            "pairs_updated": 0,
            "meetings_selected": 0,
            "meetings_reconciled": 0,
            "meetings_completed": 0,
            "meetings_absent": 0,
            "meetings_not_yet_due": 0,
            "meetings_in_progress": 0,
            "meetings_no_show": 0,
            "meetings_set_by_admin": 0,
            "meetings_changed_meanwhile": 0,
            "meetings_failed": 0,
            "rounds_failed": 0,
        }

        # All three accumulate across EVERY round in this sweep. A pair belongs
        # to exactly one round, but writing, recomputing and committing are a
        # property of the run, not of a round: one locked write pass and one
        # recompute pass over the union at the end, one commit, however many
        # rounds contributed to it.
        pair_by_id = {}
        touched_pair_ids = set()
        pending_writes = []

        for current_round in running_rounds:
            round_id = current_round.round_id
            summary["round_ids"].append(round_id)
            # Per-round bookkeeping for the round-level failure path: whatever
            # this round selected but never classified gets charged to
            # meetings_failed, since meetings_selected already counted it.
            round_selected = 0
            round_accounted = 0
            try:
                # Load this round's active pairs, then batch-fetch every
                # pending GOOGLE meeting row across all of them in a single
                # call -- looping per pair here would reintroduce the N+1 that
                # get_pending_google_meetings_in_window exists to avoid (this
                # was flagged as untested in PR A's review).
                pairs = (
                    await self.mentorship_pairs_repository.get_active_pairs_by_round(
                        session, round_id
                    )
                )
                pair_by_id.update({p.pair_id: p for p in pairs})

                # A meeting is in scope when its own attendance affinity window
                # [start - 3h, end + 3h] overlaps this run's lookback interval
                # [now - lookback, now]. Two intervals overlap when each one's
                # start is no later than the other's end, which is exactly
                # these two bounds. The lower bound is what stops a meeting
                # nobody joined -- it never completes, so it would otherwise be
                # re-queried for the whole round -- from accumulating; the
                # upper bound keeps meetings that have not happened yet out.
                pending_meetings = await self.mentorship_meeting_repository.get_pending_google_meetings_in_window(
                    session=session,
                    pair_ids=[p.pair_id for p in pairs],
                    ends_after=now - lookback - ATTENDANCE_WINDOW_DELTA,
                    starts_before=now + ATTENDANCE_WINDOW_DELTA,
                    # THIS round's OWN window, un-widened by `grace`. These two
                    # say whether a meeting belongs to the round at all; the
                    # two above say whether this run is the one to look at it.
                    round_window_start=current_round.window_start,
                    round_window_end=current_round.window_end,
                )
                round_selected = len(pending_meetings)
                summary["meetings_selected"] += round_selected
                if not pending_meetings:
                    self.logger.info(
                        "[MeetAttendanceService] sync_attendance: round_id=%s, no "
                        "meeting in the reconciliation window, nothing to do",
                        round_id,
                    )
                    continue
                self.logger.debug(
                    "[MeetAttendanceService] round_id=%s: selected %d pending "
                    "meeting(s) across %d pair(s)",
                    round_id,
                    len(pending_meetings),
                    len(pairs),
                )

                # Pre-load user entities to reduce database queries
                active_uids = {
                    uid
                    for meeting in pending_meetings
                    for uid in (
                        pair_by_id[meeting.pair_id].mentor_id,
                        pair_by_id[meeting.pair_id].mentee_id,
                    )
                }
                users = await self.users_repository.get_all_by_ids(
                    session, list(active_uids)
                )
                user_by_id = {u.user_id: u for u in users}
                # Every known address per user (primary and secondary), used to
                # match a participant whichever address they signed in with.
                emails_by_id = await self.user_emails_repository.get_emails_by_user_ids(
                    session, list(active_uids)
                )
                self.logger.debug(
                    "[MeetAttendanceService] Loaded %d users for %d active UIDs",
                    len(users),
                    len(active_uids),
                )

                for meeting in pending_meetings:
                    try:
                        pair = pair_by_id[meeting.pair_id]
                        self.logger.debug(
                            "[MeetAttendanceService] meeting_id=%s: pair_id=%s, mentor_id=%s, mentee_id=%s, code=%s",
                            meeting.meeting_id,
                            pair.pair_id,
                            pair.mentor_id,
                            pair.mentee_id,
                            meeting.google_meeting_code,
                        )
                        mentor = user_by_id.get(pair.mentor_id)
                        mentee = user_by_id.get(pair.mentee_id)

                        # The selection query already excludes these; this
                        # keeps the sweep from ever overwriting an admin's
                        # correction if a row reaches it some other way.
                        if meeting.attendance_set_by_admin_at is not None:
                            summary["meetings_set_by_admin"] += 1
                            continue

                        # get_pending_google_meetings_in_window already restricts to
                        # is_completed=False rows -- no "already completed" re-check
                        # is needed (or wanted) here.
                        scheduled_start = meeting.start_datetime
                        scheduled_end = meeting.end_datetime

                        # Define the valid attendance window: 3h before scheduled start to 3h after scheduled end
                        affinity_start = scheduled_start - ATTENDANCE_WINDOW_DELTA
                        affinity_end = scheduled_end + ATTENDANCE_WINDOW_DELTA

                        # The affinity window goes to Meet as a filter instead of being
                        # applied to a wider result set in Python. Same predicate as the
                        # old `affinity_start <= c_start <= affinity_end` loop, evaluated
                        # server-side -- which is why there is no second filter here.
                        # The old pipeline ALSO carried an end_time bound, inherited
                        # from list_ended_conferences' own filter; this one does not,
                        # and that bound was what kept still-running conferences out.
                        # list_conferences_by_meeting_code drops those at its own
                        # boundary instead, so everything reaching the interval-tree
                        # code below is guaranteed to have a parseable end_time.
                        (
                            conf_list,
                            in_progress_count,
                        ) = await self.google_service.list_conferences_by_meeting_code(
                            meeting.google_meeting_code,
                            affinity_start.isoformat(),
                            affinity_end.isoformat(),
                        )
                        if not conf_list:
                            # An empty ended-conference list is ambiguous by itself,
                            # so it is split three ways instead of being lumped into
                            # one counter nobody could alert on:
                            #   - in_progress: Meet has a live conference for this
                            #     code right now (it just has no end_time yet). Check
                            #     this FIRST -- a conference still running past
                            #     affinity_end is still in progress, not a no-show.
                            #   - not_yet_due: the 3h grace period hasn't closed, so a
                            #     conference may still show up later. Pure noise --
                            #     every upcoming meeting is selected this way.
                            #   - no_show: the slot and its full grace period are
                            #     both behind us and Meet never saw a conference.
                            #     This is the only one an operator can act on; do not
                            #     re-merge these back together.
                            if in_progress_count > 0:
                                summary["meetings_in_progress"] += 1
                                self.logger.debug(
                                    "[MeetAttendanceService] meeting_id=%s code=%s: "
                                    "conference in progress in [%s, %s]",
                                    meeting.meeting_id,
                                    meeting.google_meeting_code,
                                    affinity_start,
                                    affinity_end,
                                )
                            elif now < affinity_end:
                                summary["meetings_not_yet_due"] += 1
                                self.logger.debug(
                                    "[MeetAttendanceService] meeting_id=%s code=%s: no "
                                    "conference record yet, grace period open until %s",
                                    meeting.meeting_id,
                                    meeting.google_meeting_code,
                                    affinity_end,
                                )
                            else:
                                summary["meetings_no_show"] += 1
                                self.logger.info(
                                    "[MeetAttendanceService] meeting_id=%s pair_id=%s "
                                    "code=%s: no-show -- no conference record ever "
                                    "appeared in [%s, %s]",
                                    meeting.meeting_id,
                                    pair.pair_id,
                                    meeting.google_meeting_code,
                                    affinity_start,
                                    affinity_end,
                                )
                            continue

                        # Fetch and resolve identities for this meeting's conferences
                        raw_by_conf = {}
                        for c in conf_list:
                            raw_by_conf[
                                c["name"]
                            ] = await self.google_service.fetch_participants_for_record(
                                c["name"]
                            )

                        identity_map = await self._resolve_identities(
                            session, raw_by_conf, [mentor, mentee]
                        )

                        target_secs = max(
                            (scheduled_end - scheduled_start).total_seconds(), 60
                        )
                        self.logger.debug(
                            "[MeetAttendanceService] meeting_id=%s: scheduled=%s to %s, target_secs=%.0f",
                            meeting.meeting_id,
                            scheduled_start,
                            scheduled_end,
                            target_secs,
                        )

                        # Map participant logs into Time Interval Trees for overlap calculation
                        role_trees, anon_trees = self._build_attendee_interval_trees(
                            conf_list,
                            raw_by_conf,
                            identity_map,
                            mentor,
                            mentee,
                            emails_by_id,
                        )
                        self.logger.debug(
                            "[MeetAttendanceService] meeting_id=%s: mentor_intervals=%d, mentee_intervals=%d, anon_keys=%s",
                            meeting.meeting_id,
                            len(role_trees["mentor"]),
                            len(role_trees["mentee"]),
                            list(anon_trees.keys()),
                        )

                        # Core attendance logic. _analyze_attendance's contract is a
                        # GoogleMeetingDetailDto (ISO-string datetimes) -- build one
                        # from this row rather than changing that method's signature
                        # or the matching algorithm it implements.
                        meet_detail = GoogleMeetingDetailDto(
                            meeting_id=meeting.meeting_id,
                            meet_link=meeting.meet_link,
                            start_datetime=scheduled_start.isoformat(),
                            end_datetime=scheduled_end.isoformat(),
                            created_datetime=meeting.created_datetime.isoformat(),
                            is_completed=meeting.is_completed,
                            entry_points=meeting.entry_points or [],
                            conference_id=meeting.google_meeting_code,
                            has_unknown_absent=meeting.has_unknown_absent,
                            absent_user_id=meeting.absent_user_id,
                            late_user_id=meeting.late_user_ids,
                            has_unknown_late=meeting.has_unknown_late,
                            has_insufficient_duration=meeting.has_insufficient_duration,
                        )
                        result = self._analyze_attendance(
                            role_trees,
                            anon_trees,
                            target_secs,
                            pair.mentor_id,
                            pair.mentee_id,
                            meet_detail,
                        )
                        self.logger.debug(
                            "[MeetAttendanceService] meeting_id=%s: result=%s",
                            meeting.meeting_id,
                            result.model_dump(),
                        )

                        # Written after every round has been through Meet,
                        # under the pair lock -- see below. The slot is kept as
                        # it was read, which is what this result was worked out
                        # against.
                        pending_writes.append((
                            meeting,
                            pair,
                            result,
                            scheduled_start,
                            scheduled_end,
                        ))
                    except Exception as e:
                        summary["meetings_failed"] += 1
                        self.logger.error(
                            "[MeetAttendanceService] Failed to process meeting_id=%s: %s",
                            meeting.meeting_id,
                            e,
                        )
                    finally:
                        # Every path through the meeting body above lands in
                        # exactly one bucket, including the `continue`s, so
                        # this counts meetings the round finished accounting
                        # for. The round-level handler charges the difference.
                        round_accounted += 1
            except Exception as e:
                # This isolates the round only for failures that do not poison
                # the session -- a Meet API error, a bad payload. There is no
                # session.rollback() here, so a DATABASE failure (the pair
                # fetch, the selection query) leaves the session in
                # pending-rollback: every later round's query fails the same
                # way, and the unguarded commit at the end of sync_attendance
                # raises, taking the whole run down. Anything this round had
                # already selected but not yet classified is charged to
                # meetings_failed -- it is counted in meetings_selected and
                # nothing else will ever account for it, so this is what keeps
                # the additive invariant true on the failure path too.
                unaccounted = round_selected - round_accounted
                summary["rounds_failed"] += 1
                summary["meetings_failed"] += unaccounted
                self.logger.error(
                    "[MeetAttendanceService] Failed to process round_id=%s: %s "
                    "(%d selected meeting(s) charged to meetings_failed)",
                    round_id,
                    e,
                    unaccounted,
                )

        # Every result was worked out from rows read before the Meet calls,
        # and those take long enough for an admin to correct a meeting, or for
        # it to be moved or deleted, in the meantime. So the rows are re-read
        # under the pair locks and only what is unchanged is written. Every
        # other writer of these rows -- the admin meeting batch, reschedule,
        # the meeting delete, ending a pair, withdrawal and blocking -- holds
        # the same pair lock for its whole transaction, so once these locks
        # are held, whatever it did is visible. Pairs are locked in id order,
        # before any meeting row, as those writers take them, so none of them
        # can deadlock with this. The locks are held only from here to the
        # commit below.
        if pending_writes:
            for pair_id in sorted({pair.pair_id for _, pair, *_ in pending_writes}):
                await self.mentorship_pairs_repository.get_pair_by_id(
                    session, pair_id, with_lock=True
                )
            guards = await self.mentorship_meeting_repository.get_write_guards(
                session, [meeting.meeting_id for meeting, *_ in pending_writes]
            )
            for meeting, pair, result, start, end in pending_writes:
                guard = guards.get(meeting.meeting_id)
                if (
                    guard is None
                    or guard.start_datetime != start
                    or guard.end_datetime != end
                ):
                    summary["meetings_changed_meanwhile"] += 1
                    self.logger.info(
                        "[MeetAttendanceService] meeting_id=%s was moved or "
                        "deleted while this run was calling Meet; not written",
                        meeting.meeting_id,
                    )
                    continue
                if guard.attendance_set_by_admin_at is not None:
                    summary["meetings_set_by_admin"] += 1
                    continue

                # `late_user_ids` is a plain ARRAY(Integer) column, not a
                # MutableList -- assigning the whole new list here (never
                # `.append`ing to whatever was already there) is what the unit
                # of work actually notices; see the caution on
                # MentorshipMeetingRepository.
                meeting.is_completed = result.is_completed
                meeting.absent_user_id = result.absent_user_id
                meeting.late_user_ids = result.late_user_id
                meeting.has_unknown_absent = result.has_unknown_absent
                meeting.has_unknown_late = result.has_unknown_late
                meeting.has_insufficient_duration = result.has_insufficient_duration
                # The row was loaded before the Meet calls, and an admin may
                # have tagged it since without taking it over. A value equal to
                # the loaded one would be left out of the UPDATE, mixing that
                # tag into this result, so every column is written.
                for column in ATTENDANCE_RESULT_COLUMNS:
                    flag_modified(meeting, column)
                meeting.last_sync_at = now

                summary["meetings_reconciled"] += 1
                if result.is_completed:
                    summary["meetings_completed"] += 1
                if result.absent_user_id or result.has_unknown_absent:
                    summary["meetings_absent"] += 1
                touched_pair_ids.add(pair.pair_id)

        # One recompute pass over the union of every round's touched pairs, and
        # one commit -- not one of each per round.
        if touched_pair_ids:
            for pair_id in touched_pair_ids:
                # Assigned directly rather than left for the ORM to refresh --
                # same rationale as MeetingService.upsert_meetings: the UPDATE
                # issued here sets completed_count from a scalar subquery,
                # which falls back to the "fetch" synchronize strategy and
                # EXPIRES completed_count on the loaded pair instead of
                # repopulating it; a later read would raise MissingGreenlet
                # under async.
                pair_by_id[
                    pair_id
                ].completed_count = await self.mentorship_meeting_repository.recalculate_completed_count(
                    session=session, pair_id=pair_id
                )
            await session.commit()
            summary["pairs_updated"] = len(touched_pair_ids)
            self.logger.debug(
                "[MeetAttendanceService] touched_pair_ids: %s", touched_pair_ids
            )

        self.logger.info("[MeetAttendanceService] Sync complete: %s", summary)
        return summary

    async def _resolve_identities(
        self,
        session: AsyncSession,
        raw_by_conf: dict[str, list[dict]],
        user_entities: list[UsersEntity],
    ) -> dict[str, str | None]:
        """
        Resolves Google user IDs found in participant logs to their contact email addresses.

        Checks the mentor/mentee user objects first (local cache) before falling back
        to bulk Google API lookups for any unresolved UIDs. The local cache is keyed
        by the Google UID, which is the suffix of each user's google-oauth2 identity
        sub fetched from user_identities; users without a Google identity simply do
        not contribute a cache entry.

        Args:
            session: Active database session used to look up Google identities.
            raw_by_conf: Mapping of conference resource names to their participant log lists.
            user_entities: List of mentor and mentee user objects used as a local identity cache.

        Returns:
            A dict mapping Google UID strings to lowercase email addresses. If a UID
            cannot be resolved via the API, its value is None.
        """
        all_uids = {
            p.get("signedin_user_id")
            for parts in raw_by_conf.values()
            for p in parts
            if p.get("signedin_user_id")
            and p.get("signedin_user_id") not in EXCLUDED_GOOGLE_USER_IDS
        }
        self.logger.debug(
            "[MeetAttendanceService] _resolve_identities: %d unique signed-in UIDs found",
            len(all_uids),
        )
        if not all_uids:
            return {}

        identity_map = {}
        uids_to_query = []

        # Build local lookup from known Mentor/Mentee Google identities. The
        # google-oauth2 sub's suffix is the numeric Google UID the logs key on.
        known_users = [u for u in user_entities if u]
        google_subs = await self.user_identities_repository.get_google_subs_by_user_ids(
            session, [u.user_id for u in known_users]
        )
        email_by_user_id = (
            await self.user_emails_repository.get_contact_emails_by_user_ids(
                session, [u.user_id for u in known_users]
            )
        )
        local_uid_map = {
            sub.split("|")[-1]: email_by_user_id[user_id]
            for user_id, subs in google_subs.items()
            if user_id in email_by_user_id
            for sub in subs
        }

        for uid in all_uids:
            if uid in local_uid_map:
                identity_map[uid] = local_uid_map[uid]
            else:
                uids_to_query.append(uid)
        self.logger.debug(
            "[MeetAttendanceService] Identity cache: %d resolved locally, %d to query via API",
            len(identity_map),
            len(uids_to_query),
        )

        # Bulk query Google API for unknown IDs
        if uids_to_query:
            api_results = await asyncio.gather(*[
                asyncio.to_thread(self.google_service.get_email_by_google_user_id, uid)
                for uid in uids_to_query
            ])
            for uid, email in zip(uids_to_query, api_results):
                identity_map[uid] = email.lower() if email else None
                self.logger.debug(
                    "[MeetAttendanceService] UID %s -> email=%s", uid, email
                )

        return identity_map

    def _build_attendee_interval_trees(
        self,
        conf_list: list[dict],
        raw_by_conf: dict[str, list[dict]],
        identity_map: dict[str, str | None],
        mentor: UsersEntity | None,
        mentee: UsersEntity | None,
        emails_by_id: dict[int, list[str]],
    ) -> tuple[dict[str, IntervalTree], dict[str, IntervalTree]]:
        """
        Converts raw participant session records into merged IntervalTrees grouped by role.

        Applies a three-tier identity matching strategy:
            Tier 1 - Email match against known mentor/mentee addresses (strongest signal).
            Tier 2 - Display-name fuzzy match against name fingerprints (fallback for
                     unsigned-in participants).
            Tier 3 - Unresolved participants stored as anonymous entries keyed by display name.

        Sessions shorter than MIN_VALID_SESSION_STRICT are discarded as noise before
        matching. Overlapping intervals for the same participant are merged into
        continuous blocks.

        Args:
            conf_list: List of conference instance dicts for a single Meet space.
            raw_by_conf: Mapping of conference resource names to raw participant log lists.
            identity_map: Dict mapping Google UIDs to resolved lowercase email addresses.
            mentor: Mentor user ORM object, or None if unavailable.
            mentee: Mentee user ORM object, or None if unavailable.

        Returns:
            A tuple (role_trees, anon_trees):
                - role_trees (dict): Keys "mentor" and "mentee", each mapping to a merged
                  IntervalTree of that participant's presence intervals.
                - anon_trees (dict): Keys are lowercase display names, values are merged
                  IntervalTrees for unidentified participants.
        """
        role_trees = {"mentor": IntervalTree(), "mentee": IntervalTree()}
        anon_trees = {}

        mentor_names = self._get_user_name_fingerprints(mentor)
        mentee_names = self._get_user_name_fingerprints(mentee)
        mentor_emails = self._get_user_emails(mentor, emails_by_id)
        mentee_emails = self._get_user_emails(mentee, emails_by_id)

        for conf in conf_list:
            conf_end = isoparse(conf["end_time"])
            for p in raw_by_conf.get(conf["name"], []):
                uid = p.get("signedin_user_id")
                if uid in EXCLUDED_GOOGLE_USER_IDS:
                    continue

                start_str = p.get("start_time")
                if not start_str:
                    continue

                start = isoparse(start_str)
                end = isoparse(p["end_time"]) if p.get("end_time") else conf_end

                duration = (end - start).total_seconds()
                # Filter out transient connections/noise
                if duration < MIN_VALID_SESSION_STRICT:
                    clean_name = (
                        (p.get("display_name") or "unknown guest").strip().lower()
                    )
                    self.logger.debug(
                        "[MeetAttendanceService] Skipping short session for %r: %.0fs < %ds",
                        clean_name,
                        duration,
                        MIN_VALID_SESSION_STRICT,
                    )
                    continue

                email = identity_map.get(uid) if uid else None
                clean_name = (p.get("display_name") or "unknown guest").strip().lower()

                # Tier 1: Strong match via Email or Google UID
                if email and email in mentor_emails:
                    self.logger.debug(
                        "[MeetAttendanceService] Tier1 email match: %r -> mentor", email
                    )
                    role_trees["mentor"].add(Interval(start, end))
                elif email and email in mentee_emails:
                    self.logger.debug(
                        "[MeetAttendanceService] Tier1 email match: %r -> mentee", email
                    )
                    role_trees["mentee"].add(Interval(start, end))

                # Tier 2: Fuzzy match via Display Name (Fallback for non-signed-in users)
                elif clean_name in mentor_names:
                    self.logger.debug(
                        "[MeetAttendanceService] Matched mentor by name fingerprint: %s",
                        clean_name,
                    )
                    self.logger.debug(
                        "[MeetAttendanceService] Tier2 name match: %r -> mentor, interval=%s to %s",
                        clean_name,
                        start,
                        end,
                    )
                    role_trees["mentor"].add(Interval(start, end))
                elif clean_name in mentee_names:
                    self.logger.debug(
                        "[MeetAttendanceService] Matched mentee by name fingerprint: %s",
                        clean_name,
                    )
                    self.logger.debug(
                        "[MeetAttendanceService] Tier2 name match: %r -> mentee, interval=%s to %s",
                        clean_name,
                        start,
                        end,
                    )
                    role_trees["mentee"].add(Interval(start, end))

                # Tier 3: Unidentified participant
                else:
                    self.logger.debug(
                        "[MeetAttendanceService] Tier3 anon: %r, interval=%s to %s",
                        clean_name,
                        start,
                        end,
                    )
                    anon_trees.setdefault(clean_name, IntervalTree()).add(
                        Interval(start, end)
                    )

        # Merge overlapping sessions into continuous blocks for each participant
        for t in role_trees.values():
            t.merge_overlaps()
        for t in anon_trees.values():
            t.merge_overlaps()
        self.logger.debug(
            "[MeetAttendanceService] Interval trees merged: mentor=%d, mentee=%d, anon_count=%d",
            len(role_trees["mentor"]),
            len(role_trees["mentee"]),
            len(anon_trees),
        )
        return role_trees, anon_trees

    def _analyze_attendance(
        self,
        role_trees: dict[str, IntervalTree],
        anon_trees: dict[str, IntervalTree],
        target_secs: float,
        mentor_id: int,
        mentee_id: int,
        meet_details: GoogleMeetingDetailDto,
    ) -> GoogleMeetingDetailDto:
        """
        Analyzes interval trees to determine meeting completion, absence, and lateness.

        Logic:
            1. Interaction - Computes overlap between mentor and mentee trees. If the overlap
               ratio meets MIN_INTERACTION_RATIO, the meeting is marked complete. When direct
               overlap is insufficient, the top anonymous participants are included as
               candidates and the best-overlapping pair is selected.
            2. Absence - If the meeting is incomplete and fewer than 2 distinct participants
               are present, the missing party is identified (or flagged as unknown if identity
               is ambiguous). If 2+ participants are present but overlap is insufficient,
               has_insufficient_duration is set.
            3. Lateness - For any interaction pair (identified or inferred), each participant's
               earliest join time is compared to the legal wait deadline (scheduled start +
               LATE_THRESHOLD). Identified users are attributed by ID; fully anonymous pairs
               are flagged via has_unknown_late.

        Args:
            role_trees: Dict with keys "mentor" and "mentee", each an IntervalTree of
                confirmed presence intervals for that role.
            anon_trees: Dict mapping display names to IntervalTrees for unidentified
                participants.
            target_secs: Minimum required interaction duration in seconds.
            mentor_id: Database ID of the mentor user.
            mentee_id: Database ID of the mentee user.
            meet_details: GoogleMeetingDetailDto instance carrying scheduled start/end
                times. Attendance results are written back onto this object.

        Returns:
            The same GoogleMeetingDetailDto passed in, with the following fields updated:
            is_completed, absent_user_id, late_user_id, has_unknown_absent,
            has_unknown_late, has_insufficient_duration.
        """
        m_tree, s_tree = role_trees["mentor"], role_trees["mentee"]
        legal_wait_end = isoparse(meet_details.start_datetime) + LATE_THRESHOLD
        self.logger.debug(
            "[MeetAttendanceService] _analyze_attendance: target_secs=%.0f, mentor_id=%s, mentee_id=%s, scheduled=%s to %s",
            target_secs,
            mentor_id,
            mentee_id,
            meet_details.start_datetime,
            meet_details.end_datetime,
        )

        # 1. Interaction Analysis
        # Calculate intersection for identified Mentor/Mentee
        real_interaction = self._get_tree_intersection_secs(m_tree, s_tree)
        self.logger.debug(
            "[MeetAttendanceService] Real interaction (mentor∩mentee): %.1fs (threshold=%.1fs)",
            real_interaction,
            target_secs * MIN_INTERACTION_RATIO,
        )

        # Find the best interaction candidate (including anonymous participants)
        if real_interaction >= (target_secs * MIN_INTERACTION_RATIO):
            self.logger.debug(
                "[MeetAttendanceService] Direct match sufficient, is_completed=True"
            )
            is_completed = True
            max_interaction = real_interaction
            best_m_tree, best_s_tree = m_tree, s_tree
            best_m_role, best_s_role = "mentor", "mentee"
        else:
            # Optimization: Only consider the top N anonymous users with longest stay
            sorted_anons = sorted(
                [(f"anon_{i}", tree) for i, (_, tree) in enumerate(anon_trees.items())],
                key=lambda x: sum((iv.end - iv.begin).total_seconds() for iv in x[1]),
                reverse=True,
            )[:TOP_ANONYMOUS_USERS]
            self.logger.debug(
                "[MeetAttendanceService] Direct match insufficient (%.1fs), searching with %d anon candidates",
                real_interaction,
                len(sorted_anons),
            )

            all_candidates = [("mentor", m_tree), ("mentee", s_tree)] + sorted_anons
            best_match = max(
                (
                    (
                        self._get_tree_intersection_secs(a[1], b[1]),
                        a[0],
                        b[0],
                        a[1],
                        b[1],
                    )
                    for a, b in combinations(all_candidates, 2)
                    if not a[1].is_empty() and not b[1].is_empty()
                ),
                key=lambda x: x[0],
                default=(0.0, None, None, None, None),
            )
            max_interaction, best_m_role, best_s_role, best_m_tree, best_s_tree = (
                best_match
            )
            is_completed = max_interaction >= (target_secs * MIN_INTERACTION_RATIO)
            self.logger.debug(
                "[MeetAttendanceService] Best interaction pair: (%s, %s) = %.1fs, is_completed=%s",
                best_m_role,
                best_s_role,
                max_interaction,
                is_completed,
            )

        # Initialize status flags
        absent_user_id = None
        late_user_ids = []
        has_unknown_absent = None
        has_unknown_late = False
        has_insufficient_duration = None

        m_exists = not m_tree.is_empty()
        s_exists = not s_tree.is_empty()
        anon_count = len(anon_trees)
        total_present_count = (
            (1 if m_exists else 0) + (1 if s_exists else 0) + anon_count
        )
        self.logger.debug(
            "[MeetAttendanceService] Presence: m_exists=%s, s_exists=%s, anon_count=%d, total=%d",
            m_exists,
            s_exists,
            anon_count,
            total_present_count,
        )

        # 2. Absence Logic
        if not is_completed:
            # If total headcount < 2, someone is definitely missing
            if total_present_count < 2:
                if m_exists and anon_count == 0:
                    absent_user_id = mentee_id  # Only Mentor present
                    self.logger.debug(
                        "[MeetAttendanceService] Absence: only mentor present -> absent_user_id=%s",
                        mentee_id,
                    )
                elif s_exists and anon_count == 0:
                    absent_user_id = mentor_id  # Only Mentee present
                    self.logger.debug(
                        "[MeetAttendanceService] Absence: only mentee present -> absent_user_id=%s",
                        mentor_id,
                    )
                else:
                    has_unknown_absent = True  # Ambiguous single participant
                    self.logger.debug(
                        "[MeetAttendanceService] Absence: ambiguous single participant -> has_unknown_absent=True"
                    )
            else:
                # 2+ people joined but overlap was too short
                has_insufficient_duration = True
                self.logger.debug(
                    "[MeetAttendanceService] Absence: 2+ joined but overlap too short -> has_insufficient_duration=True"
                )

        # 3. Lateness Logic (Triggered if at least 2 people were present)
        if max_interaction > 0:
            # Case A: Successful interaction found
            both_anon = (
                "mentor" not in (best_m_role or "")
                and "mentee" not in (best_m_role or "")
                and "mentor" not in (best_s_role or "")
                and "mentee" not in (best_s_role or "")
            )
            if both_anon:
                # Can detect late start, but cannot attribute to specific user_id
                if (
                    min(best_m_tree).begin > legal_wait_end
                    or min(best_s_tree).begin > legal_wait_end
                ):
                    has_unknown_late = True
                self.logger.debug(
                    "[MeetAttendanceService] Lateness case A-anon: has_unknown_late=%s",
                    has_unknown_late,
                )
                check_targets = []
            else:
                # "mentor"/"mentee" sort before every anon candidate in
                # all_candidates, so combinations() can only place an anon
                # role into the best_s_role slot, never best_m_role. The
                # attribution loop below matches on "mentor"/"mentee"
                # substrings, so remap an anon label here to the missing
                # counterpart role -- the same anon_mentee/anon_mentor
                # inference the zero-overlap branch below already uses.
                s_role = best_s_role
                if s_role not in ("mentor", "mentee"):
                    s_role = "anon_mentee" if best_m_role == "mentor" else "anon_mentor"
                check_targets = [(best_m_role, best_m_tree), (s_role, best_s_tree)]
                self.logger.debug(
                    "[MeetAttendanceService] Lateness case A: check_targets=%s",
                    [r for r, _ in check_targets],
                )

        elif total_present_count >= 2:
            # Case B: Headcount >= 2 but zero overlap. Inference for 1v1 scenarios
            check_targets = []

            # If Mentor is identified and Mentee is absent but an anonymous guest is present,
            # infer the anonymous guest is the Mentee.
            if m_exists and not s_exists and anon_count > 0:
                top_anon_tree = sorted(
                    anon_trees.values(),
                    key=lambda t: sum((iv.end - iv.begin).total_seconds() for iv in t),
                    reverse=True,
                )[0]
                check_targets = [("mentor", m_tree), ("anon_mentee", top_anon_tree)]

            elif s_exists and not m_exists and anon_count > 0:
                top_anon_tree = sorted(
                    anon_trees.values(),
                    key=lambda t: sum((iv.end - iv.begin).total_seconds() for iv in t),
                    reverse=True,
                )[0]
                check_targets = [("anon_mentor", top_anon_tree), ("mentee", s_tree)]

            elif m_exists and s_exists:
                check_targets = [("mentor", m_tree), ("mentee", s_tree)]

            else:
                has_unknown_late = True
                self.logger.debug(
                    "[MeetAttendanceService] Lateness case B: both anon, has_unknown_late=True"
                )

            if check_targets:
                self.logger.debug(
                    "[MeetAttendanceService] Lateness case B: inferred check_targets=%s",
                    [r for r, _ in check_targets],
                )
        else:
            check_targets = []

        # Final Lateness Verification
        for role, tree in check_targets:
            if not tree or tree.is_empty():
                continue
            earliest_join = min(tree).begin
            is_late = earliest_join > legal_wait_end
            self.logger.debug(
                "[MeetAttendanceService] Lateness check: role=%s, earliest_join=%s, legal_wait_end=%s, late=%s",
                role,
                earliest_join,
                legal_wait_end,
                is_late,
            )
            if is_late:
                if "mentor" in role:
                    late_user_ids.append(mentor_id)
                elif "mentee" in role:
                    late_user_ids.append(mentee_id)

        self.logger.debug(
            "[MeetAttendanceService] Attendance result: is_completed=%s, absent_user_id=%s, late_user_id=%s, has_unknown_absent=%s, has_unknown_late=%s, has_insufficient_duration=%s",
            is_completed,
            absent_user_id,
            late_user_ids,
            has_unknown_absent,
            has_unknown_late,
            has_insufficient_duration,
        )

        meet_details.is_completed = is_completed
        meet_details.absent_user_id = absent_user_id
        meet_details.late_user_id = late_user_ids
        meet_details.has_unknown_absent = has_unknown_absent
        meet_details.has_unknown_late = has_unknown_late
        meet_details.has_insufficient_duration = has_insufficient_duration

        return meet_details

    def _get_tree_intersection_secs(
        self, tree_a: IntervalTree, tree_b: IntervalTree
    ) -> float:
        """
        Calculates the total overlapping duration in seconds between two IntervalTrees.

        Args:
            tree_a: First IntervalTree of datetime intervals.
            tree_b: Second IntervalTree of datetime intervals.

        Returns:
            Total overlapping seconds as a float.
        """
        total = 0.0
        for iv_a in tree_a:
            for iv_b in tree_b.overlap(iv_a.begin, iv_a.end):
                total += (
                    min(iv_a.end, iv_b.end) - max(iv_a.begin, iv_b.begin)
                ).total_seconds()
        return total

    def _get_user_emails(
        self, user: UsersEntity | None, emails_by_id: dict[int, list[str]]
    ) -> set[str]:
        """
        Returns the set of all known email addresses for a user.

        Args:
            user: User ORM object, or None.
            emails_by_id: Map of user_id to all of that user's addresses
                (primary and secondary), from user_emails.

        Returns:
            A set of lowercase email strings, or an empty set if user is None.
        """
        if not user:
            return set()
        return {e.lower() for e in emails_by_id.get(user.user_id, [])}

    def _get_user_name_fingerprints(self, user: UsersEntity | None) -> set[str]:
        """
        Builds a set of normalized name variants for fuzzy display-name matching.

        Includes first name, last name and preferred name, and the last name
        after either the first or the preferred name.

        Args:
            user: User ORM object, or None.

        Returns:
            A set of stripped, lowercased name strings, or an empty set if user is None.
        """
        if not user:
            return set()
        names = {
            user.first_name,
            user.last_name,
            user.preferred_name,
            f"{user.first_name} {user.last_name}",
        }
        if user.preferred_name:
            names.add(f"{user.preferred_name.strip()} {user.last_name}")
        return {n.strip().lower() for n in names if n}
