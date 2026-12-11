from backend.internal_activity_service.activity_query_cache import (
    CALENDAR_EVENTS_QUERY,
)
from backend.common.constants import (
    GOOGLE_CALENDAR_LIST_INDEX_KEY,
    GOOGLE_CALENDAR_USER_EVENTS_KEY,
    GOOGLE_EVENT_ATTENDANCE_KEY,
    GOOGLE_CALENDAR_EVENT_DETAIL_KEY,
)
from backend.internal_activity_service.pipeline_results import (
    checked_pipeline_results,
)
import json
import math
from datetime import datetime, timedelta, timezone

from backend.common.activity_window import (
    day_end,
    day_start,
    split_at_window,
    window_start,
)


def round_to_total(parts: dict[str, float]) -> dict[str, float]:
    """Round each part to 2 places so they add up to their total rounded.

    Each part is cut to whole hundredths, and the hundredths the cuts dropped
    go back to the parts that lost most; every part stays within 0.01 of its
    exact value.
    """
    cents = {key: math.floor(value * 100) for key, value in parts.items()}
    short = round(round(sum(parts.values()), 2) * 100) - sum(cents.values())
    for key in sorted(parts, key=lambda k: cents[k] - parts[k] * 100)[:short]:
        cents[key] += 1
    return {key: cents[key] / 100 for key in parts}


class GoogleCalendarAnalyticsService:
    def __init__(
        self,
        logger,
        redis_client,
        retry_utils,
        ldap_service,
        activity_query_cache,
        meeting_weekly_stats_repository,
        today=lambda: datetime.now(timezone.utc).date(),
    ):
        """
        Initialize the GoogleCalendarAnalyticsService with necessary clients and logger.

        Args:
            logger: The logger instance for logging messages.
            redis_client: The Redis client instance.
            retry_utils: A RetryUtils for handling retries on transient errors.
            ldap_service: The LDAP service instance for retrieving LDAP data.
              Missing LDAP data will be backfilled.
            activity_query_cache: ActivityQueryCache shared by the activity read paths.
            meeting_weekly_stats_repository: MeetingWeeklyStatsRepository, for
                meeting time before the activity window.
            today: Today's UTC date; replaceable in tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.retry_utils = retry_utils
        self.ldap_service = ldap_service
        self.activity_query_cache = activity_query_cache
        self.meeting_weekly_stats_repository = meeting_weekly_stats_repository
        self.today = today

        if not logger:
            raise ValueError("Logger not provided.")
        if not self.redis_client:
            raise ValueError("Redis client not created.")
        if not self.retry_utils:
            raise ValueError("Retry utils not provided.")

    def _get_calendar_name(self, calendar_id: str) -> str:
        """
        Retrieve the calendar's display name from the Redis hash that stores all calendars.

        Args:
            calendar_id (str): Google Calendar ID.

        Returns:
            str: Calendar name.
        """
        name = self.retry_utils.get_retry_on_transient(
            self.redis_client.hget,
            GOOGLE_CALENDAR_LIST_INDEX_KEY,
            calendar_id,
        )
        return name

    def get_all_calendars(self) -> list[dict[str, str]]:
        """
        Retrieve the calendar list from Redis.

        Returns:
            list[dict[str, str]]: A list of dictionaries with 'id' and 'name' keys.

        Raises:
            ValueError: If Redis client is not created or LDAP is missing.
        """
        calendar_data = self.retry_utils.get_retry_on_transient(
            self.redis_client.hgetall, GOOGLE_CALENDAR_LIST_INDEX_KEY
        )
        calendars = [{"id": key, "name": value} for key, value in calendar_data.items()]
        return calendars

    def get_all_events(
        self,
        calendar_id: str,
        ldaps: list[str] | None,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, list[dict[str, any]]]:
        """
        Fetch all events with attendance info for given calendar, ldaps, and date range using Redis pipeline.

        Args:
            calendar_id (str): The calendar ID.
            ldaps (list[str] | None): List of LDAP usernames. If None, LDAPs will be backfilled with all active interns and employees.
            start_date (datetime): Start date in ISO format (inclusive).
            end_date (datetime): End date in ISO format (inclusive).

        Returns:
            dict[str, list[dict]]: Each LDAP maps to a list of event dicts with id, date, join/leave times.
        """

        if not ldaps:
            ldaps = self.ldap_service.get_all_active_interns_and_employees_ldaps()

        result: dict[str, list[dict[str, any]]] = {}

        start_ts = int(start_date.timestamp())
        end_ts = int(end_date.timestamp())

        pipeline = self.redis_client.pipeline()
        events_key_by_ldap = {
            ldap: GOOGLE_CALENDAR_USER_EVENTS_KEY.format(
                calendar_id=calendar_id, ldap=ldap
            )
            for ldap in ldaps
        }

        for events_key in events_key_by_ldap.values():
            pipeline.zrange(events_key, start_ts, end_ts, byscore=True)

        ldap_event_id_lists = checked_pipeline_results(
            self.retry_utils.execute_pipeline(pipeline),
            len(events_key_by_ldap),
        )
        # Keyed by the deduplicated ldaps the commands were queued for.
        ldap_event_ids_map = dict(zip(events_key_by_ldap, ldap_event_id_lists))

        attendance_keys = []
        attendance_key_to_ldap_event = {}
        all_base_event_ids = set()

        for ldap, event_ids in ldap_event_ids_map.items():
            for event_id in event_ids:
                key = GOOGLE_EVENT_ATTENDANCE_KEY.format(event_id=event_id, ldap=ldap)
                attendance_keys.append(key)
                attendance_key_to_ldap_event[key] = (ldap, event_id)
                base_event_id = event_id.split("_")[0]
                all_base_event_ids.add(base_event_id)

        pipeline = self.redis_client.pipeline()
        for key in attendance_keys:
            pipeline.smembers(key)

        attendance_results = checked_pipeline_results(
            self.retry_utils.execute_pipeline(pipeline),
            len(attendance_keys),
        )
        attendance_data_map = {}  # (ldap, event_id) -> attendance_record

        for key, raw_members in zip(attendance_keys, attendance_results):
            ldap, event_id = attendance_key_to_ldap_event[key]
            if raw_members:
                records: list[dict[str, any]] = []
                for member in raw_members:
                    try:
                        records.append(json.loads(member))
                    except json.JSONDecodeError:
                        self.logger.warning(
                            f"Failed to decode attendance data for {key}"
                        )
                        continue
                if records:
                    attendance_data_map[(ldap, event_id)] = records

        event_detail_keys = [
            GOOGLE_CALENDAR_EVENT_DETAIL_KEY.format(event_id=base_id)
            for base_id in all_base_event_ids
        ]

        pipeline = self.redis_client.pipeline()
        for key in event_detail_keys:
            pipeline.get(key)

        event_detail_results = checked_pipeline_results(
            self.retry_utils.execute_pipeline(pipeline),
            len(event_detail_keys),
        )
        base_event_detail_map = {}

        for base_id, raw_data in zip(all_base_event_ids, event_detail_results):
            if raw_data:
                try:
                    base_event_detail_map[base_id] = json.loads(raw_data)
                except json.JSONDecodeError:
                    self.logger.warning(f"Failed to decode event detail for {base_id}")
                    continue

        calendar_name = self._get_calendar_name(calendar_id)

        for ldap in ldaps:
            user_events = []
            for event_id in ldap_event_ids_map.get(ldap, []):
                attendance = attendance_data_map.get((ldap, event_id))
                if not attendance:
                    continue

                base_event_id = event_id.split("_")[0]
                event_detail = base_event_detail_map.get(base_event_id)
                if not event_detail:
                    continue

                user_events.append({
                    "event_id": event_id,
                    "summary": event_detail.get("summary", ""),
                    "calendar_name": calendar_name,
                    "is_recurring": event_detail.get("is_recurring", False),
                    "attendance": attendance,
                })

            result[ldap] = user_events

        return result

    def get_all_events_from_calendars(
        self,
        calendar_ids: list[str],
        ldaps: list[str] | None,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, list[dict[str, any]]]:
        """
        Fetch all events (with attendance info) for multiple calendars.

        Args:
            calendar_id (list[str]): List of calendar ID.
            ldaps (list[str] | None): List of LDAP usernames.
            start_date (datetime): Start date in ISO format (inclusive).
            end_date (datetime): End date in ISO format (inclusive).

        Returns:
            Dict[str, list[Dict]]: Each LDAP maps to a list of event dicts.
        """
        cache = self.activity_query_cache
        return cache.get_or_compute(
            CALENDAR_EVENTS_QUERY,
            (
                # Events are listed calendar by calendar, so order shows.
                cache.ordered(calendar_ids),
                cache.unordered(ldaps),
                start_date.isoformat(),
                end_date.isoformat(),
            ),
            end_date,
            lambda: self._get_all_events_from_calendars(
                calendar_ids, ldaps, start_date, end_date
            ),
        )

    def list_window_events(
        self,
        calendar_ids: list[str],
        ldaps: list[str] | None,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, list[dict[str, any]]]:
        """The events to list for a range: those inside the activity window.

        Events before the window (see ``backend.common.activity_window``) are
        kept only as weekly totals once the weekly recount trims them, so a
        range starting earlier is listed from the window's first day, the
        same whether or not the trim has run yet. A range wholly before the
        window lists none.

        Args:
            calendar_ids (list[str]): Calendars to list, in order.
            ldaps (list[str] | None): Whose events; None or empty for every
                active intern and employee.
            start_date (datetime): Start of the range asked for, UTC.
            end_date (datetime): End of the range asked for, UTC.

        Returns:
            dict[str, list[dict]]: As get_all_events_from_calendars.
        """
        start_date = max(start_date, day_start(window_start(self.today())))
        return self.get_all_events_from_calendars(
            calendar_ids, ldaps, start_date, end_date
        )

    def _get_all_events_from_calendars(
        self,
        calendar_ids: list[str],
        ldaps: list[str] | None,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, list[dict[str, any]]]:
        """Uncached body of get_all_events_from_calendars."""
        if not ldaps:
            ldaps = self.ldap_service.get_all_active_interns_and_employees_ldaps()
        combined_result: dict[str, list[dict[str, any]]] = {ldap: [] for ldap in ldaps}

        for cal_id in calendar_ids:
            single_result = self.get_all_events(
                cal_id,
                ldaps,
                start_date,
                end_date,
            )
            for ldap, events in single_result.items():
                combined_result[ldap].extend(events)

        return combined_result

    async def meeting_hours_by_ldap(
        self,
        session,
        ldaps: list[str],
        start_dt: datetime,
        end_dt: datetime,
        calendar_ids: list[str] | None = None,
    ) -> dict[str, float]:
        """Meeting hours per ldap over the given calendars.

        Weeks before the activity window (see
        ``backend.common.activity_window``) are read whole from the weekly
        totals; the window's days are counted to the day from the attendance
        Redis keeps; a range across the window start adds the two. Until the
        totals have been written once, the weeks before the window are counted
        from Redis instead, which holds them until their first trim.

        Args:
            session: AsyncSession, for the weekly totals.
            ldaps: Whose meeting hours to add up.
            start_dt: Start of the range, UTC.
            end_dt: End of the range, UTC.
            calendar_ids: Calendars to add up, with ``personal`` for members'
                own; None for every calendar in the calendar index.

        Returns:
            dict[str, float]: Hours per ldap, rounded to 2 places; 0.0 for
            those with no meetings.
        """
        hours = await self._hours_by_ldap(
            session, ldaps, start_dt, end_dt, calendar_ids
        )
        return {ldap: round(value, 2) for ldap, value in hours.items()}

    async def _hours_by_ldap(
        self,
        session,
        ldaps: list[str],
        start_dt: datetime,
        end_dt: datetime,
        calendar_ids: list[str] | None,
    ) -> dict[str, float]:
        """meeting_hours_by_ldap's hours, unrounded, so parts added later are
        rounded once."""
        if not ldaps:
            return {}
        if calendar_ids is None:
            calendar_ids = [c["id"] for c in self.get_all_calendars()]
        split = split_at_window(start_dt.date(), end_dt.date(), self.today())
        if split.weeks is None:
            return self._attended_hours(
                calendar_ids=calendar_ids,
                ldap_list=ldaps,
                start_date=start_dt,
                end_date=end_dt,
            )
        hours = {ldap: 0.0 for ldap in ldaps}
        first_week, last_week = split.weeks
        counted = await self.meeting_weekly_stats_repository.has_rows(session)
        if counted:
            totals = await self.meeting_weekly_stats_repository.totals_by_ldap(
                session, ldaps, first_week, last_week, calendar_ids
            )
            for ldap in ldaps:
                if ldap in totals:
                    hours[ldap] += totals[ldap].seconds / 3600.0
        else:
            older = self._attended_hours(
                calendar_ids=calendar_ids,
                ldap_list=ldaps,
                start_date=day_start(first_week),
                end_date=day_end(last_week + timedelta(days=6)),
            )
            for ldap in ldaps:
                hours[ldap] += older.get(ldap, 0.0)
        if split.recent is not None:
            recent = self._attended_hours(
                calendar_ids=calendar_ids,
                ldap_list=ldaps,
                start_date=split.recent.start,
                end_date=split.recent.end,
            )
            for ldap in ldaps:
                hours[ldap] += recent.get(ldap, 0.0)
        return hours

    async def meeting_hours_by_calendar(
        self,
        session,
        calendar_ids: list[str],
        ldaps: list[str] | None,
        start_dt: datetime,
        end_dt: datetime,
    ) -> dict[str, any]:
        """Meeting hours per ldap and calendar, and the days they cover.

        Each calendar is counted as meeting_hours_by_ldap counts it, so the
        weeks before the activity window are whole weeks and the days covered
        then start on a Monday. A person's calendars are rounded so they add up
        to their hours over all of them rounded, as the dashboard shows them.

        Args:
            session: AsyncSession, for the weekly totals.
            calendar_ids: Calendars to count, with ``personal`` for members'
                own.
            ldaps: Whose meetings; None or empty for every active intern and
                employee.
            start_dt: Start of the range, UTC.
            end_dt: End of the range, UTC.

        Returns:
            dict[str, any]: ``start_date`` and ``end_date``, ISO, the days
            counted; ``result``, ldap to calendar ID to hours, to 2 places,
            0.0 for none.
        """
        ldaps = list(dict.fromkeys(ldaps or [])) or (
            self.ldap_service.get_all_active_interns_and_employees_ldaps()
        )
        split = split_at_window(start_dt.date(), end_dt.date(), self.today())
        if split.weeks is None:
            covered_start, covered_end = start_dt, end_dt
        else:
            covered_start, covered_end = split.covered.start, split.covered.end
        exact = {ldap: {} for ldap in ldaps}
        for calendar_id in dict.fromkeys(calendar_ids):
            hours = await self._hours_by_ldap(
                session, ldaps, start_dt, end_dt, [calendar_id]
            )
            for ldap in ldaps:
                exact[ldap][calendar_id] = hours.get(ldap, 0.0)
        result = {ldap: round_to_total(parts) for ldap, parts in exact.items()}
        return {
            "start_date": covered_start.isoformat(),
            "end_date": covered_end.isoformat(),
            "result": result,
        }

    def get_meeting_hours_for_user(
        self,
        calendar_ids: list[str],
        ldap_list: list[str],
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, float]:
        """
        Compute total meeting hours for each LDAP user across multiple calendars.

        Args:
            calendar_ids (List[str]): List of calendar IDs to include.
            ldap_list (List[str]): List of LDAP usernames.
            start_date (datetime): Start datetime (inclusive).
            end_date (datetime): End datetime (inclusive).

        Returns:
            Dict[str, float]: Mapping of LDAP -> total meeting hours.
        """
        return {
            ldap: round(value, 2)
            for ldap, value in self._attended_hours(
                calendar_ids, ldap_list, start_date, end_date
            ).items()
        }

    def _attended_hours(
        self,
        calendar_ids: list[str],
        ldap_list: list[str],
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, float]:
        """get_meeting_hours_for_user's hours, unrounded."""
        meeting_hours_by_user = {ldap: 0.0 for ldap in ldap_list}

        all_events = self.get_all_events_from_calendars(
            calendar_ids=calendar_ids,
            ldaps=ldap_list,
            start_date=start_date,
            end_date=end_date,
        )

        for ldap in ldap_list:
            events = all_events.get(ldap, [])
            total_hours = 0.0

            for event in events:
                attendance = event.get("attendance", [])
                for rec in attendance:
                    if "join_time" in rec and "leave_time" in rec:
                        join = datetime.fromisoformat(rec["join_time"])
                        leave = datetime.fromisoformat(rec["leave_time"])
                        total_hours += (leave - join).total_seconds() / 3600.0

            meeting_hours_by_user[ldap] = total_hours

        return meeting_hours_by_user
