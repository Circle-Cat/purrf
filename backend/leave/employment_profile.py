"""Derives leave-relevant employment facts from a Graph user payload.

The three ways a payload can be imperfect behave differently on purpose:

* A non-SWE job title yields 0h and raises nothing -- expected, not a gap.
* A field the engine needs is missing or malformed: reported for an admin to
  chase. Silently skipping accrual surfaces months later, once the ledger is
  frozen and unrebuildable.
* A missing manager is reported and additionally blocks every request type,
  sick leave included.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from zoneinfo import ZoneInfo

from backend.common.leave_enums import LeavePlan, LeaveRegion

FULL_TIME_EMPLOYEE_TYPE = "Full-time Employee"

BUSINESS_TIMEZONE = ZoneInfo("Asia/Shanghai")
US_TIMEZONE = ZoneInfo("America/Los_Angeles")

# "US" on its own rather than inside another word, as in "US-CA-SFO".
_US_OFFICE_PATTERN = re.compile(r"(?<![A-Za-z])USA?(?![A-Za-z])", re.I)

_SWE_JOB_TITLE_PATTERN = re.compile(r"^software\s+engineer\s*\(\s*(l[1-4])\s*\)$")
_LEVEL_SHAPED_JOB_TITLE_PATTERN = re.compile(r"^software\s+engineer\s*\(", re.I)

ANNUAL_HOURS_BY_LEVEL = {
    "L1": 0,
    "L2": 80,
    "L3": 80,
    "L4": 80,
}


REGION_BY_PLAN = {
    LeavePlan.CN_FULL_TIME: LeaveRegion.CN,
    LeavePlan.US: LeaveRegion.US,
}


def plan_of(cached_profile: dict) -> LeavePlan:
    """The rules a cached employment profile puts somebody under.

    A profile cached without a plan belongs to a China full-timer.
    """
    return LeavePlan(cached_profile.get("plan") or LeavePlan.CN_FULL_TIME)


class ProfileProblem(str, Enum):
    """A data gap an admin has to resolve. Never raised for expected cases."""

    MISSING_HIRE_DATE = "missing_hire_date"
    MISSING_MANAGER = "missing_manager"
    UNPARSEABLE_JOB_TITLE = "unparseable_job_title"


@dataclass(frozen=True)
class EmploymentProfile:
    """Leave-relevant facts about one person, derived and never stored."""

    ldap: str
    level: str | None
    annual_hours: int
    hire_date: str | None
    leave_date: str | None
    manager_ldap: str | None
    # The accrual engine's fallback for "has left". A leaver is supposed to
    # carry a leave date and one of the five China full-timers is disabled
    # without one, so on the leave date alone that person would accrue for
    # good. A payload missing the field counts as enabled: stopping accrual by
    # accident is invisible in a balance, and over-paying is not.
    account_enabled: bool = True
    plan: LeavePlan = LeavePlan.CN_FULL_TIME
    problems: tuple[ProfileProblem, ...] = field(default=())


def ldap_of(raw: dict) -> str:
    """The lowercased ldap in a Graph payload's ``mail``, or an empty string."""
    mail = raw.get("mail") or ""
    return (mail.split("@")[0] if "@" in mail else mail).lower()


def leave_plan(raw: dict) -> LeavePlan | None:
    """The leave rules one person falls under, on their Azure record alone.

    Their office decides the region: one in the United States is the United
    States whatever the employment type, and any other is China, which covers
    full-time employees only.

    Args:
        raw: A flattened Graph user payload.

    Returns:
        The plan, or None when leave does not cover them. A blank office is
        None: nothing says whose weekend and holidays would apply.
    """
    office_location = (raw.get("officeLocation") or "").strip()
    if not office_location:
        return None
    if _US_OFFICE_PATTERN.search(office_location):
        return LeavePlan.US
    if raw.get("employeeType") == FULL_TIME_EMPLOYEE_TYPE:
        return LeavePlan.CN_FULL_TIME
    return None


def is_in_leave_scope(raw: dict, employee_ldaps: frozenset[str]) -> bool:
    """Whether the leave system covers this person.

    ``users.is_internal`` is a further condition and belongs to the purrf row,
    so the caller checks it; this function never sees it.

    Args:
        raw: A flattened Graph user payload.
        employee_ldaps: Lowercased members of the ``Employees`` group.

    Returns:
        True when they are in the group and a plan applies to them.
    """
    return ldap_of(raw) in employee_ldaps and leave_plan(raw) is not None


def parse_level(job_title: str | None) -> tuple[str | None, bool]:
    """Extracts the engineering level out of an Azure ``jobTitle``.

    Args:
        job_title: The raw ``jobTitle`` value, which may be absent.

    Returns:
        A ``(level, malformed)`` pair. ``malformed`` is True only when the title
        looks like it was meant to carry a level but does not parse -- a typo
        worth reporting, unlike a plainly non-engineering title.
    """
    if not job_title:
        return None, False

    normalized = job_title.strip()
    match = _SWE_JOB_TITLE_PATTERN.match(normalized.lower())
    if match:
        return match.group(1).upper(), False

    return None, bool(_LEVEL_SHAPED_JOB_TITLE_PATTERN.match(normalized))


def build_employment_profile(raw: dict) -> EmploymentProfile:
    """Derives one person's leave-relevant employment facts.

    Args:
        raw: A flattened Graph user payload carrying ``mail``, ``jobTitle``,
            ``employeeHireDate``, ``employeeLeaveDateTime`` and ``managerLdap``.

    Returns:
        The derived profile. Problems are reported on it rather than raised, so
        one bad row never aborts a whole sync.
    """
    plan = leave_plan(raw) or LeavePlan.CN_FULL_TIME
    is_us = plan is LeavePlan.US
    timezone = US_TIMEZONE if is_us else BUSINESS_TIMEZONE

    # Nothing in the United States accrues, so neither the title nor the hire
    # date is needed there and a gap in them is not a problem.
    level, malformed_job_title = (
        (None, False) if is_us else parse_level(raw.get("jobTitle"))
    )
    hire_date = _as_date(raw.get("employeeHireDate"), timezone)
    leave_date = _as_date(raw.get("employeeLeaveDateTime"), timezone)
    manager_ldap = raw.get("managerLdap")

    problems = []
    if malformed_job_title:
        problems.append(ProfileProblem.UNPARSEABLE_JOB_TITLE)
    if not hire_date and not is_us:
        problems.append(ProfileProblem.MISSING_HIRE_DATE)
    if not manager_ldap:
        problems.append(ProfileProblem.MISSING_MANAGER)

    return EmploymentProfile(
        ldap=ldap_of(raw),
        level=level,
        annual_hours=ANNUAL_HOURS_BY_LEVEL.get(level, 0),
        hire_date=hire_date,
        leave_date=leave_date,
        manager_ldap=manager_ldap,
        account_enabled=raw.get("accountEnabled") is not False,
        plan=plan,
        problems=tuple(problems),
    )


def _as_date(raw_value: str | None, timezone: ZoneInfo) -> str | None:
    """Reduces a Graph timestamp to its calendar date in ``timezone``.

    Azure stores these as instants, and a Beijing midnight arrives as 16:00 the
    previous day in UTC. Truncating the string would put every such hire date a
    day early -- and the hire date is where accrual starts counting.

    A value carrying no timezone is taken as already being the local date.
    """
    if not raw_value:
        return None

    try:
        moment = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    except ValueError:
        return raw_value.split("T")[0]

    if moment.tzinfo is None:
        return moment.date().isoformat()

    return moment.astimezone(timezone).date().isoformat()
