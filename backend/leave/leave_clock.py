"""The single source of "today" for the leave system.

Business dates -- a leave date, a holiday date, the day a ledger entry counts
for -- are civil days in the region they belong to: Beijing days in China,
Pacific days in the United States. The pods run on UTC and every cron schedule
in helm is written in UTC, so for part of each day they disagree with either,
and each way of getting it wrong fails silently: a past-date check lets one
extra day through, a 1 January job stamps 30 December.
"""

from datetime import date, datetime

from backend.common.leave_enums import LeaveRegion
from backend.leave.leave_policy import REGION_RULES


def business_today(region: LeaveRegion = LeaveRegion.CN) -> date:
    """Today, as a calendar day in ``region``.

    Args:
        region: Whose day it is.

    Returns:
        The current date there.
    """
    return datetime.now(REGION_RULES[region].timezone).date()
