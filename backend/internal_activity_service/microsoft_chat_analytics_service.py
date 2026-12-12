from collections.abc import Callable
from datetime import date, datetime, timezone

from backend.common.activity_window import ActivityRange, split_moments
from backend.internal_activity_service.activity_query_cache import (
    MICROSOFT_CHAT_COUNT_QUERY,
)
from backend.repository.chat_weekly_stats_repository import MICROSOFT_CHAT_SOURCE
from backend.common.constants import (
    MICROSOFT_CHAT_MESSAGES_INDEX_KEY,
    MicrosoftChatMessagesChangeType,
)
from backend.internal_activity_service.pipeline_results import (
    checked_pipeline_results,
)


class MicrosoftChatAnalyticsService:
    def __init__(
        self,
        logger,
        redis_client,
        date_time_util,
        ldap_service,
        retry_utils,
        activity_query_cache,
        chat_weekly_stats_repository,
        today: Callable[[], date] | None = None,
    ):
        """
        Initializes the MicrosoftChatAnalyticsService.

        Args:
            logger: The logger instance for logging messages.
            redis_client: The Redis client instance.
            date_time_util: A DateTimeUtil instance for handling date and time operations.
            ldap_service: A LdapService instance for performing LDAP lookups.
            retry_utils: A RetryUtils for handling retries on transient errors.
            activity_query_cache: ActivityQueryCache shared by the activity read paths.
            chat_weekly_stats_repository: ChatWeeklyStatsRepository, for the
                weeks before the activity window.
            today: Returns today's UTC date; for tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.date_time_util = date_time_util
        self.ldap_service = ldap_service
        self.retry_utils = retry_utils
        self.activity_query_cache = activity_query_cache
        self.chat_weekly_stats_repository = chat_weekly_stats_repository
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    async def count_microsoft_chat_messages_in_date_range(
        self,
        session,
        ldap_list: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        zone: str | None = None,
    ) -> dict[str, str | dict[str, int]]:
        """
        Count Microsoft chat messages per LDAP user within a specified date range.

        If no `ldap_list` is provided, all active interns' and employees' LDAPs will be retrieved
        automatically from LdapService (`get_all_active_interns_and_employees_ldaps`)

        If `start_date` or `end_date` is not provided, they will be determined using
        `date_time_util.get_start_end_timestamps`, which falls back to the default
        time range configured in the utility.

        A range that starts inside the activity window (see
        ``backend.common.activity_window``) is counted to the day by querying
        Redis sorted sets (ZCOUNT) for each LDAP. For a range that starts
        before it, the weeks before the window are read whole from the weekly
        totals and the window's days, if the range reaches them, from Redis.
        The Redis keys are formatted using

        `MICROSOFT_CHAT_MESSAGES_INDEX_KEY` with:
            - message_status = MicrosoftChatMessagesChangeType.CREATED
            - sender_ldap = LDAP user

        Args:
            session: AsyncSession, for the weekly totals.
            ldap_list (list[str] | None):
                List of LDAP usernames to count messages for.
                - If None or empty, defaults to all active interns.

            start_date (str | None):
                Start date in ISO 8601 format. Defaults to the utility's start date.

            end_date (str | None):
                End date in ISO 8601 format. Defaults to the utility's end date.

            zone (str | None):
                Time zone the days are taken in, such as "Asia/Shanghai";
                None for UTC.

        Returns:
            dict: A dictionary containing the actual date range used and message counts:
                {
                    "start_date": "<ISO 8601 UTC start datetime; a Monday when weeks before the window were read>",
                    "end_date": "<ISO 8601 UTC end datetime>",
                    "result": {
                        "<ldap1>": <count>,
                        "<ldap2>": <count>,
                        ...
                    }
                }

        Example:
            >>> await count_microsoft_chat_messages_in_date_range(
            ...     session,
            ...     ldap_list=["alice", "bob"],
            ...     start_date="2024-06-01",
            ...     end_date="2024-06-28T"
            ... )
            {
                "start_date": "2024-06-01T00:00:00+00:00",
                "end_date": "2024-06-28T23:59:59.999999+00:00",
                "result": {
                    "alice": 25,
                    "bob": 11
                }
            }
        """
        start_dt, end_dt = self.date_time_util.get_start_end_timestamps(
            start_date, end_date, zone
        )
        split = split_moments(start_dt, end_dt, self.today())
        start_dt_utc, end_dt_utc = split.covered.start, split.covered.end
        older = None
        if split.weeks is not None:
            if not ldap_list:
                ldap_list = self._default_ldaps()
            by_space = await self.chat_weekly_stats_repository.counts_by_ldap(
                session, MICROSOFT_CHAT_SOURCE, ldap_list, *split.weeks
            )
            older = {ldap: sum(spaces.values()) for ldap, spaces in by_space.items()}
        cache = self.activity_query_cache
        return cache.get_or_compute(
            MICROSOFT_CHAT_COUNT_QUERY,
            (
                cache.unordered(ldap_list),
                start_dt_utc.isoformat(),
                end_dt_utc.isoformat(),
            ),
            end_dt_utc,
            lambda: self._count_messages(
                ldap_list, start_dt_utc, end_dt_utc, split.recent, older
            ),
        )

    def _default_ldaps(self) -> list[str]:
        """Every active intern and employee, the senders counted by default."""
        ldap_list = self.ldap_service.get_all_active_interns_and_employees_ldaps()
        self.logger.info(
            f"Fetched all active interns and employees LDAP, count = {len(ldap_list)}."
        )
        return ldap_list

    def _count_messages(
        self,
        ldap_list: list[str] | None,
        start_dt_utc: datetime,
        end_dt_utc: datetime,
        recent: ActivityRange | None = None,
        older: dict[str, int] | None = None,
    ) -> dict:
        """Uncached body of count_microsoft_chat_messages_in_date_range.

        With ``older`` (weekly totals per ldap) the count is those totals
        plus, when ``recent`` is set, its days from Redis; without it, the
        days from ``start_dt_utc`` to ``end_dt_utc`` from Redis.
        """
        if not ldap_list:
            ldap_list = self._default_ldaps()
        if older is None:
            redis_range = (start_dt_utc, end_dt_utc)
        else:
            redis_range = (recent.start, recent.end) if recent else None

        counts = [0] * len(ldap_list)
        if redis_range is not None:
            start_timestamp = redis_range[0].timestamp()
            end_timestamp = redis_range[1].timestamp()
            self.logger.info(f"Date range from {redis_range[0]} to {redis_range[1]}")
            pipeline = self.redis_client.pipeline()
            for ldap in ldap_list:
                redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                    message_status=MicrosoftChatMessagesChangeType.CREATED.value,
                    sender_ldap=ldap,
                )
                pipeline.zcount(redis_key, start_timestamp, end_timestamp)
                self.logger.debug(
                    f"ZCOUNT key: {redis_key} for timestamp range: {start_timestamp} - {end_timestamp}"
                )

            counts = checked_pipeline_results(
                self.retry_utils.execute_pipeline(pipeline),
                len(ldap_list),
            )
            self.logger.debug(f"Redis pipeline zcount results: {counts}")

        result_by_ldap = {
            ldap: count + (older or {}).get(ldap, 0)
            for ldap, count in zip(ldap_list, counts)
        }
        self.logger.debug(f"Final count result: {result_by_ldap}")

        return {
            "start_date": start_dt_utc.isoformat(),
            "end_date": end_dt_utc.isoformat(),
            "result": result_by_ldap,
        }
