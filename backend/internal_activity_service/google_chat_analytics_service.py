from collections.abc import Callable
from datetime import date, datetime, timezone

from backend.common.activity_window import ActivityRange, split_moments
from backend.internal_activity_service.activity_query_cache import (
    GOOGLE_CHAT_COUNT_QUERY,
)
from backend.common.constants import CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY
from backend.repository.chat_weekly_stats_repository import GOOGLE_CHAT_SOURCE
from backend.internal_activity_service.pipeline_results import (
    checked_pipeline_results,
)


class GoogleChatAnalyticsService:
    def __init__(
        self,
        logger,
        redis_client,
        retry_utils,
        date_time_util,
        google_service,
        ldap_service,
        activity_query_cache,
        chat_weekly_stats_repository,
        today: Callable[[], date] | None = None,
    ):
        """
        Initialize the GoogleChatAnalyticsService with necessary clients and logger.

        Args:
            logger: The logger instance for logging messages.
            redis_client: The Redis client instance.
            retry_utils: A RetryUtils for handling retries on transient errors.
            date_time_util: A DateTimeUtil instance for date and time manipulations.
            google_service: A GoogleService instance for interacting with Google APIs (e.g., Google Chat).
            ldap_service: An LdapService instance for interacting with LDAP (e.g., retrieving user information).
            activity_query_cache: ActivityQueryCache shared by the activity read paths.
            chat_weekly_stats_repository: ChatWeeklyStatsRepository, for the
                weeks before the activity window.
            today: Returns today's UTC date; for tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.retry_utils = retry_utils
        self.date_time_util = date_time_util
        self.google_service = google_service
        self.ldap_service = ldap_service
        self.activity_query_cache = activity_query_cache
        self.chat_weekly_stats_repository = chat_weekly_stats_repository
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    def get_chat_spaces_by_type(self, space_type):
        """
        Retrieve Google Chat spaces filtered by type.

        Args:
            space_type (str): The type of chat spaces to retrieve, e.g., ' SPACE'.

        Raises:
            ValueError: If `space_type` is None or an empty string.

        Returns:
            dict: A dictionary containing chat space information keyed by space ID or name.
        """
        if not space_type:
            raise ValueError("space_type must be provided and cannot be empty.")
        space_dict = self.google_service.get_chat_spaces(space_type=space_type)
        return space_dict

    async def count_messages(
        self,
        session,
        space_ids: list[str] | None = None,
        sender_ldaps: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        zone: str | None = None,
    ) -> dict[str, dict[str, int]]:
        """
        Count each sender's messages in each space over a date range.

        A range that starts inside the activity window (see
        ``backend.common.activity_window``) is counted to the day from the
        sorted sets in Redis (CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY, one
        message per member, scored by its UNIX send time). For a range that
        starts before it, the weeks before the window are read whole from the
        weekly totals and the window's days, if the range reaches them, from
        Redis.

        Args:
            session: AsyncSession, for the weekly totals.
            space_ids (list[str] | None): List of space IDs whose messages
                should be counted. If None, all available space IDs will be
                retrieved using `google_service.get_chat_spaces()`. Entries with only whitespace
                will be ignored.
            sender_ldaps (list[str] | None): List of sender LDAPs to include
                in the count. If None, all active interns and employees LDAPs will be retrieved
                as the default. Entries with only whitespace will be ignored.
            start_date (str | None): Start date of the range, in "YYYY-MM-DD"
                format.
            end_date (str | None): End date of the range, in "YYYY-MM-DD"
                format.
            zone (str | None): Time zone the days are taken in, such as
                "Asia/Shanghai"; None for UTC.

        Returns:
            dict[str, Any]: Dictionary containing:
                - "start_date" (str): ISO-formatted start of the days counted;
                a Monday when weeks before the window were read.
                - "end_date" (str): ISO-formatted end of the days counted.
                - "result" (dict[str, dict[str, int]]): Nested dictionary mapping
                each sender LDAP to a dictionary that maps each space ID
                to the number of messages sent within the specified date range.
                All sender/space combinations are included, even if the count is zero.

        Example:
            {
                "start_date": "2025-08-01T00:00:00",
                "end_date": "2025-08-31T23:59:59",
                "result": {
                    "alice": {
                        "space1": 25,
                        "space2": 5
                    },
                    "bob": {
                        "space1": 11,
                        "space2": 0
                    }
                }
            }
        """

        # Each once: the Redis counts are added to the result.
        space_ids = list(dict.fromkeys(s.strip() for s in space_ids or [] if s.strip()))
        sender_ldaps = list(
            dict.fromkeys(s.strip() for s in sender_ldaps or [] if s.strip())
        )
        start_dt, end_dt = self.date_time_util.get_start_end_timestamps(
            start_date, end_date, zone
        )
        split = split_moments(start_dt, end_dt, self.today())
        covered_start, covered_end = split.covered.start, split.covered.end
        older = None
        if split.weeks is not None:
            if not sender_ldaps:
                sender_ldaps = self._default_senders()
            # Every stored space; the spaces asked for are picked out once
            # they are known.
            older = await self.chat_weekly_stats_repository.counts_by_ldap(
                session, GOOGLE_CHAT_SOURCE, sender_ldaps, *split.weeks
            )
        cache = self.activity_query_cache
        return cache.get_or_compute(
            GOOGLE_CHAT_COUNT_QUERY,
            (
                cache.unordered(space_ids),
                cache.unordered(sender_ldaps),
                covered_start.isoformat(),
                covered_end.isoformat(),
            ),
            covered_end,
            lambda: self._count_messages(
                space_ids,
                sender_ldaps,
                covered_start,
                covered_end,
                split.recent,
                older,
            ),
        )

    def _default_senders(self) -> list[str]:
        """Every active intern and employee, the senders counted by default."""
        self.logger.info("[API] Fetching active interns LDAP as default sender list...")
        return self.ldap_service.get_all_active_interns_and_employees_ldaps()

    def _count_messages(
        self,
        space_ids: list[str],
        sender_ldaps: list[str],
        start_dt: datetime,
        end_dt: datetime,
        recent: ActivityRange | None = None,
        older: dict[str, dict[str, int]] | None = None,
    ) -> dict:
        """Uncached body of count_messages.

        With ``older`` (weekly totals per sender and space) the count is those
        totals plus, when ``recent`` is set, its days from Redis; without it,
        the days from ``start_dt`` to ``end_dt`` from Redis.
        """
        if not space_ids:
            self.logger.info("[API] Fetching all space IDs via get_chat_spaces()...")
            space_dict = self.google_service.get_chat_spaces(space_type="SPACE")
            space_ids = list(space_dict.keys())

        if not sender_ldaps:
            sender_ldaps = self._default_senders()

        if older is None:
            redis_range = (start_dt, end_dt)
        else:
            redis_range = (recent.start, recent.end) if recent else None

        result: dict[str, dict[str, int]] = {
            sender_ldap: {
                space_id: (older or {}).get(sender_ldap, {}).get(space_id, 0)
                for space_id in space_ids
            }
            for sender_ldap in sender_ldaps
        }
        if redis_range is not None:
            low, high = redis_range
            pipeline = self.redis_client.pipeline()
            query_keys: list[tuple[str, str]] = []

            for space_id in space_ids:
                for sender_ldap in sender_ldaps:
                    redis_key = CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY.format(
                        space_id=space_id, sender_ldap=sender_ldap
                    )
                    pipeline.zcount(redis_key, low.timestamp(), high.timestamp())
                    query_keys.append((space_id, sender_ldap))

            pipeline_results = checked_pipeline_results(
                self.retry_utils.execute_pipeline(pipeline),
                len(query_keys),
            )
            self.logger.debug(
                f"[API] Redis pipeline executed, received {len(pipeline_results)} results."
            )
            for (space_id, sender_ldap), count in zip(query_keys, pipeline_results):
                result[sender_ldap][space_id] += count
        self.logger.info(
            f"[API] Finished processing chat message counts. Returning result with {len(result)} sender entries."
        )

        return {
            "start_date": start_dt.isoformat(),
            "end_date": end_dt.isoformat(),
            "result": result,
        }
