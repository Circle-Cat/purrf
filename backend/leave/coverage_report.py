"""Reports what Azure actually holds for the people the leave system covers.

Coverage is measured over in-scope people only. An intern with no hire date is
not a gap -- counting them would hide the real ones.
"""

from dataclasses import dataclass

from backend.common.leave_enums import LeavePlan
from backend.leave.employment_profile import (
    FULL_TIME_EMPLOYEE_TYPE,
    ProfileProblem,
    build_employment_profile,
    is_in_leave_scope,
    ldap_of,
    leave_plan,
)

TRACKED_FIELDS = (
    "jobTitle",
    "officeLocation",
    "employeeType",
    "employeeHireDate",
    "managerLdap",
)

# Only accrual reads these, and nothing accrues in the United States.
ACCRUAL_FIELDS = frozenset({"jobTitle", "employeeHireDate"})

ADMISSION_FIELDS = ("employeeType", "officeLocation")

NO_LEVEL_KEY = "none"


@dataclass(frozen=True)
class CoverageReport:
    """What Graph returned, and who needs their record fixed.

    Attributes:
        fetched_count: Every user Graph returned, in scope or not.
        in_scope_count: Those the leave system covers.
        field_coverage: Field name to ``(present, total)``, over the in-scope
            people the field matters for.
        level_distribution: Level to headcount, ``"none"`` for titles carrying no
            level.
        blocked_no_manager: Ldaps with no manager in Azure. They cannot submit
            any request at all, so they are listed separately and fixed first.
        needs_attention: Ldap to problems worth chasing, excluding the
            missing-manager case above.
        unknown_eligibility: Ldap to the blank admission fields that stop
            eligibility being decided. These people are excluded from the leave
            system and this is the only place that says so.
        not_in_employees_group: Ldaps of China full-timers outside the
            ``Employees`` group, who are left out for that reason alone.
            Disabled accounts are not listed.
    """

    fetched_count: int
    in_scope_count: int
    field_coverage: dict[str, tuple[int, int]]
    level_distribution: dict[str, int]
    blocked_no_manager: list[str]
    needs_attention: dict[str, list[str]]
    unknown_eligibility: dict[str, list[str]]
    not_in_employees_group: list[str]


def build_coverage_report(
    employee_ldaps: frozenset[str], raw_users: list[dict]
) -> CoverageReport:
    """Summarises employment-field completeness across a fetched roster.

    Args:
        employee_ldaps: Lowercased ldaps in the Microsoft 365 ``Employees``
            group, outside which leave covers nobody.
        raw_users: Flattened Graph user payloads for the whole directory.
            Out-of-scope users count toward ``fetched_count`` only.

    Returns:
        The assembled report.
    """
    in_scope = [raw for raw in raw_users if is_in_leave_scope(raw, employee_ldaps)]
    accruing = [raw for raw in in_scope if leave_plan(raw) is LeavePlan.CN_FULL_TIME]

    field_coverage = {}
    for field in TRACKED_FIELDS:
        people = accruing if field in ACCRUAL_FIELDS else in_scope
        field_coverage[field] = (
            sum(1 for raw in people if raw.get(field)),
            len(people),
        )

    level_distribution: dict[str, int] = {}
    blocked_no_manager = []
    needs_attention: dict[str, list[str]] = {}

    for raw in in_scope:
        profile = build_employment_profile(raw)

        if profile.plan is LeavePlan.CN_FULL_TIME:
            level_key = profile.level or NO_LEVEL_KEY
            level_distribution[level_key] = level_distribution.get(level_key, 0) + 1

        if ProfileProblem.MISSING_MANAGER in profile.problems:
            blocked_no_manager.append(profile.ldap)

        other_problems = [
            problem.value
            for problem in profile.problems
            if problem is not ProfileProblem.MISSING_MANAGER
        ]
        if other_problems:
            needs_attention[profile.ldap] = other_problems

    return CoverageReport(
        fetched_count=len(raw_users),
        in_scope_count=len(in_scope),
        field_coverage=field_coverage,
        level_distribution=level_distribution,
        blocked_no_manager=sorted(blocked_no_manager),
        needs_attention=needs_attention,
        unknown_eligibility=_find_unknown_eligibility(employee_ldaps, raw_users),
        not_in_employees_group=sorted(
            ldap_of(raw)
            for raw in raw_users
            if leave_plan(raw) is LeavePlan.CN_FULL_TIME
            and ldap_of(raw) not in employee_ldaps
            and raw.get("accountEnabled") is not False
        ),
    )


def _find_unknown_eligibility(
    employee_ldaps: frozenset[str], raw_users: list[dict]
) -> dict[str, list[str]]:
    """Finds employees whose eligibility cannot be decided from blank fields.

    A blank is only reported when filling it in could change the outcome, so the
    list stays actionable.
    """
    unknown = {}

    for raw in raw_users:
        ldap = ldap_of(raw)
        if ldap not in employee_ldaps or leave_plan(raw) is not None:
            continue
        if raw.get("accountEnabled") is False:
            continue

        blanks = [
            field for field in ADMISSION_FIELDS if not (raw.get(field) or "").strip()
        ]
        if blanks and not _ruled_out_by_a_known_field(raw):
            unknown[ldap] = blanks

    return unknown


def _ruled_out_by_a_known_field(raw: dict) -> bool:
    """Whether a field that IS filled in already makes this person ineligible.

    Only an office outside the United States with a part-time type does. A
    blank office could still turn out to be in the United States, where the
    type does not matter.
    """
    employee_type = raw.get("employeeType")
    return bool(
        (raw.get("officeLocation") or "").strip()
        and employee_type
        and employee_type != FULL_TIME_EMPLOYEE_TYPE
    )
