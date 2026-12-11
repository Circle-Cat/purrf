from datetime import datetime, timezone, timedelta, date
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo
from backend.common.constants import (
    DATE_FORMAT_YMD,
    DATETIME_ISO8601_FORMAT,
    DATE_FORMAT_YMD_NOSEP,
    DATETIME_FORMAT_YMD_HMS,
    GERRIT_DATE_BUCKET_TEMPLATE,
)


def to_rfc3339_utc(moment: datetime) -> str:
    """A UTC datetime as an RFC3339 string ending in Z, as the Google APIs
    take it, e.g. "2026-12-11T00:00:00Z"."""
    return moment.isoformat().replace("+00:00", "Z")


class DateTimeUtil:
    def __init__(self, logger):
        self.logger = logger

    def parse_timestamp_without_microseconds(self, timestamp_str: str) -> datetime:
        """
        Parses a timestamp string into a datetime object, ignoring any microseconds part.

        Args:
            timestamp_str (str): The timestamp string to parse.
                Example: "2025-10-22 14:33:45.123456" → microseconds will be ignored.

        Returns:
            datetime: A datetime object parsed from the given string without microseconds.

        Raises:
            ValueError: If the input string is None or empty.
        """
        if not timestamp_str:
            raise ValueError("timestamp_str can not be None.")
        dt_str_clean = timestamp_str.split(".")[0]
        return datetime.strptime(dt_str_clean, DATETIME_FORMAT_YMD_HMS)

    def compute_buckets_weekly(self, timestamp: str | datetime | int) -> str:
        """
        Compute weekly bucket key from timestamp (Monday-Sunday).
        Returns a string "YYYY-MM-DD_YYYY-MM-DD" representing the start and end of the week.

        Args:
            timestamp: Input timestamp to map to a weekly bucket. Supports three types:
                - str: date-time with nanoseconds string (e.g., "2025-10-22 05:44:27.000000000")
                - datetime: Python datetime object (timezone-aware recommended)
                - int: Unix timestamp in seconds (automatically treated as UTC)

        Returns:
            str: Weekly bucket key in "YYYY-MM-DD_YYYY-MM-DD" format (e.g., "2024-10-21_2024-10-27")

        Raises:
            TypeError: If the input timestamp is of an unsupported type.
            ValueError: If parsing a string timestamp fails (delegated to parse_timestamp_without_microseconds).
        """
        if isinstance(timestamp, str):
            dt = self.parse_timestamp_without_microseconds(timestamp)
        elif isinstance(timestamp, datetime):
            dt = timestamp
        elif isinstance(timestamp, int):
            dt = datetime.fromtimestamp(timestamp, tz=timezone.utc)
        else:
            raise TypeError(f"Unsupported type for timestamp: {type(timestamp)}")

        days_to_monday = dt.weekday()
        start = dt.date() - timedelta(days=days_to_monday)
        end = start + timedelta(days=6)
        return GERRIT_DATE_BUCKET_TEMPLATE.format(start=start, end=end)

    def get_week_buckets(self, start: date, end: date) -> list[str]:
        """Returns a list of weekly bucket strings like 'YYYY-MM-DD_YYYY-MM-DD' (Monday-Sunday)."""
        if start > end:
            raise ValueError(f"start_date ({start}) must be <= end_date ({end})")
        buckets = []

        start_monday = start - timedelta(days=start.weekday())

        current = start_monday
        while current <= end:
            week_start = current
            week_end = current + timedelta(days=6)
            bucket = GERRIT_DATE_BUCKET_TEMPLATE.format(
                start=week_start.isoformat(),
                end=week_end.isoformat(),
            )
            buckets.append(bucket)
            current += timedelta(days=7)

        return buckets

    def format_datetime_to_int(self, dt: datetime) -> int:
        """
        Convert a datetime objectinto an integer in YYYYMMDD format.

        Args:
            dt: A datetime object.

        Returns:
            An integer representation of the date in YYYYMMDD format.
        """
        return int(dt.strftime(DATE_FORMAT_YMD_NOSEP))

    def format_datetime_str_to_int(self, date_str: str) -> int:
        """
        Convert a datetime string (e.g. '2023-07-12T14:35:22.123+0000')
        into an integer in YYYYMMDD format.

        Args:
            date_str: A datetime string in the format "YYYY-MM-DDTHH:MM:SS.mmm±HHMM".

        Returns:
            An integer representation of the date in YYYYMMDD format.
        """
        dt = datetime.strptime(date_str, DATETIME_ISO8601_FORMAT)
        return int(dt.strftime(DATE_FORMAT_YMD_NOSEP))

    def format_datetime_to_iso_utc_z(self, dt_object: datetime) -> str:
        """
        Formats a datetime object into an ISO 8601 string with microseconds
        and 'Z' for UTC timezone.

        Args:
            dt_object (datetime): The datetime object to format.

        Returns:
            str: The formatted ISO 8601 datetime string (e.g., "2023-10-27T10:30:45.123456Z").

        Raises:
            ValueError: If the dt_object is not a valid datetime or if formatting fails.
        """
        if not isinstance(dt_object, datetime):
            raise ValueError("Input must be a datetime object.")
        try:
            return dt_object.isoformat(timespec="microseconds").replace("+00:00", "Z")
        except Exception as e:
            self.logger.error(f"Failed to format datetime object: {e}", exc_info=True)
            raise ValueError(f"Failed to format datetime object: {dt_object}.") from e

    def format_iso_utc_to_pt(self, iso_str: str, fmt: str = "%Y-%m-%d %H:%M") -> str:
        """
        Convert a UTC ISO 8601 datetime string into a Pacific Time formatted string.

        Args:
            iso_str (str): ISO 8601 datetime string in UTC, either with a "Z"
                suffix (e.g. "2024-07-15T22:30:00Z") or a "+00:00" offset.
            fmt (str): strftime pattern for the output. Defaults to
                "%Y-%m-%d %H:%M" (e.g. "2024-07-15 15:30"). Include "%Z"
                if timezone abbreviation (PDT/PST) is needed.

        Returns:
            str: The datetime formatted in America/Los_Angeles time.

        Raises:
            ValueError: If iso_str cannot be parsed as a datetime.
        """
        normalized = iso_str.replace("Z", "+00:00")
        try:
            dt_utc = datetime.fromisoformat(normalized)
        except ValueError as e:
            raise ValueError(f"Invalid ISO datetime string: {iso_str}") from e
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        return dt_utc.astimezone(ZoneInfo("America/Los_Angeles")).strftime(fmt)

    def _start_of_day(self, dt: datetime) -> datetime:
        """Return the UTC datetime at the start of the given day (00:00:00)."""
        return dt.replace(
            tzinfo=timezone.utc, hour=0, minute=0, second=0, microsecond=0
        )

    def _end_of_day(self, dt: datetime) -> datetime:
        """Return the UTC datetime at the end of the given day (23:59:59.999999)."""
        return dt.replace(
            tzinfo=timezone.utc, hour=23, minute=59, second=59, microsecond=999999
        )

    def _cap_to_today(self, dt: datetime, today: datetime) -> datetime:
        """Return the earlier of the given datetime and today's datetime."""
        return min(dt, today)

    def parse_date_to_utc_datetime(
        self, date_str: str, start_of_day: bool = True
    ) -> datetime | None:
        """
        Parses a date string in "YYYY-MM-DD" format into a UTC datetime object.
        Args:
            date_str: Date string in "YYYY-MM-DD" format.
            start_of_day: If True, sets time to 00:00:00.000000;
                            if False, sets time to 23:59:59.999999.
        Return:
            Parsed UTC datetime object or None if date_str is empty.
        Raises ValueError:
            If the date string format is invalid.
        """
        if not date_str:
            return None
        try:
            dt = datetime.strptime(date_str, DATE_FORMAT_YMD)
        except ValueError:
            raise ValueError(f"Invalid date format: {date_str}. Expected YYYY-MM-DD.")

        if start_of_day:
            return self._start_of_day(dt)
        else:
            return self._end_of_day(dt)

    def get_start_end_timestamps(
        self, start_date_str: str | None, end_date_str: str | None
    ) -> tuple[datetime, datetime]:
        """
        Calculate UTC start and end datetime objects based on input date strings.

        - Both dates given: parse with day boundaries; cap end date to today if in future; error if end < start.
        - Only start date: end = start + 1 month (capped to today); error if start in future.
        - Only end date: start = end - 1 month; cap end to today if in future.
        - Neither given: last month until today.

        Args:
            start_date_str: Start date string in "YYYY-MM-DD" format or None.
            end_date_str: End date string in "YYYY-MM-DD" format or None.

        Returns:
            Tuple of (start_datetime_utc, end_datetime_utc).

        Raises:
            ValueError: If end date is earlier than start date.
        """
        today_utc = datetime.now(timezone.utc)
        max_end_dt_utc = self._end_of_day(today_utc)

        if start_date_str:
            start_dt_utc = self.parse_date_to_utc_datetime(
                start_date_str, start_of_day=True
            )
            if start_dt_utc > max_end_dt_utc:
                raise ValueError(
                    f"Start date {start_date_str} cannot be later than today."
                )
        if end_date_str:
            end_dt_utc = self.parse_date_to_utc_datetime(
                end_date_str, start_of_day=False
            )
            end_dt_utc = self._cap_to_today(end_dt_utc, max_end_dt_utc)

        if start_date_str and end_date_str:
            if end_dt_utc < start_dt_utc:
                raise ValueError(
                    f"End date {end_date_str} cannot be earlier than start date {start_date_str}."
                )
        elif start_date_str:
            end_dt_utc = self._end_of_day(start_dt_utc + relativedelta(months=1))
            end_dt_utc = self._cap_to_today(end_dt_utc, max_end_dt_utc)
        elif end_date_str:
            start_dt_utc = self._start_of_day(end_dt_utc + relativedelta(months=-1))
        else:
            end_dt_utc = max_end_dt_utc
            start_dt_utc = self._start_of_day(today_utc + relativedelta(months=-1))

        return start_dt_utc, end_dt_utc

    def resolve_start_end_timestamps(self, start_date_str=None, end_date_str=None):
        """
        Resolve a start and end time range in UTC (ISO 8601 format).

        - If both dates are None, defaults to the range covering the previous full day:
        [yesterday 00:00 UTC, today 00:00 UTC).
        - If one or both dates are provided (YYYY-MM-DD strings), they are converted
        to UTC datetimes using get_start_end_timestamps.

        Returns:
            tuple(str, str): (time_min, time_max) in ISO 8601 format with 'Z' suffix.
        """
        if not start_date_str and not end_date_str:
            end_dt_utc = datetime.now(timezone.utc).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            start_dt_utc = end_dt_utc - timedelta(days=1)
        else:
            start_dt_utc, end_dt_utc = self.get_start_end_timestamps(
                start_date_str, end_date_str
            )

        return to_rfc3339_utc(start_dt_utc), to_rfc3339_utc(end_dt_utc)
