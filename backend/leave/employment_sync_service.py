"""Caches leave-relevant employment facts from Azure into Redis.

Runs inside the existing daily `update-ldap` cronjob. Azure stays the only
source; the Redis copy is a cache the accrual engine reads so it never calls
Graph.

This is also where a change of annual entitlement is noticed. Azure keeps only
the current job title, so the engine would otherwise have no way to tell a
promotion from a run that never happened, and would pay an L1 promoted in July
for the six months they spent on no entitlement. Comparing tonight's profile
against last night's is the cheapest place to see it.

Profiles live under their own key. The `ldap:{status}:{group}` hashes map ldap to
display name and are read in several places, so widening their values would
break every reader.
"""

import json
from dataclasses import dataclass
from decimal import Decimal

from backend.common.constants import (
    LDAP_KEY_TEMPLATE,
    MicrosoftAccountStatus,
    MicrosoftGroups,
)
from backend.common.leave_enums import LeaveEntryType, LeavePlan, LeaveRegion
from backend.common.permissions import AZURE_MANAGER_GRANT_SOURCE, Permission
from backend.entity.leave_ledger_entity import LeaveLedgerEntity
from backend.leave.coverage_report import CoverageReport, build_coverage_report
from backend.leave.leave_clock import business_today
from backend.leave.employment_profile import (
    REGION_BY_PLAN,
    build_employment_profile,
    is_in_leave_scope,
    plan_of,
)

LEAVE_EMPLOYMENT_KEY = "leave:employment"

# Written by MicrosoftMemberSyncService earlier in the same cron run, so reading
# them costs no Graph request.
EMPLOYEES_GROUP_KEY = LDAP_KEY_TEMPLATE.format(
    account_status=MicrosoftAccountStatus.ACTIVE.value,
    group=MicrosoftGroups.EMPLOYEES.value,
)
DISABLED_EMPLOYEES_KEY = LDAP_KEY_TEMPLATE.format(
    account_status=MicrosoftAccountStatus.TERMINATED.value,
    group=MicrosoftGroups.EMPLOYEES.value,
)


@dataclass(frozen=True)
class _EntitlementChange:
    """Somebody whose annual entitlement moved between two nights.

    The level fields hold the region instead when that is what changed.
    """

    ldap: str
    old_level: str
    new_level: str
    old_annual_hours: int
    new_annual_hours: int
    region: LeaveRegion = LeaveRegion.CN


PLAN_LABELS = {
    LeavePlan.CN_FULL_TIME: "China",
    LeavePlan.US: "United States",
}


class EmploymentSyncService:
    """Refreshes the cached employment profiles used by the leave engine."""

    def __init__(
        self,
        logger,
        redis_client,
        microsoft_service,
        retry_utils,
        database,
        leave_ledger_repository,
        participant_resolver,
        user_permissions_repository,
        leave_request_repository,
        annual_grant_service,
    ):
        """Initializes the service.

        Args:
            logger: Logger instance.
            redis_client: Redis client instance.
            microsoft_service: MicrosoftService instance for Graph access.
            retry_utils: RetryUtils for transient Redis failures.
            database: Async session provider, for recording level changes.
            leave_ledger_repository (LeaveLedgerRepository): Ledger writes.
            participant_resolver (LeaveParticipantResolver): ldap to account.
            user_permissions_repository (UserPermissionsRepository): The
                managers' LEAVE_APPROVE grants.
            leave_request_repository (LeaveRequestRepository): Whether a
                former manager still has a request waiting on them.
            annual_grant_service (AnnualGrantService): Yearly leave in the
                United States.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.microsoft_service = microsoft_service
        self.retry_utils = retry_utils
        self.database = database
        self.leave_ledger_repository = leave_ledger_repository
        self.participant_resolver = participant_resolver
        self.user_permissions_repository = user_permissions_repository
        self.leave_request_repository = leave_request_repository
        self.annual_grant_service = annual_grant_service

    async def sync_employment_profiles_to_redis(self) -> CoverageReport:
        """Refreshes cached employment profiles and reports field completeness.

        Employee-group membership is read from the Redis hash
        MicrosoftMemberSyncService writes, so that sync has to run first in the
        same request. **Do not reorder or parallelise those two calls.**

        Returns:
            CoverageReport: field coverage plus the people whose records need
                fixing.
        """
        graph_users = await self.microsoft_service.get_all_microsoft_members()
        raw_users = [_flatten(user) for user in graph_users]

        employee_ldaps = self._read_employee_ldaps()
        in_scope = [raw for raw in raw_users if is_in_leave_scope(raw, employee_ldaps)]
        self.logger.info(
            f"Fetched {len(raw_users)} directory users, {len(in_scope)} in leave scope."
        )

        report = build_coverage_report(employee_ldaps, raw_users)
        self._log_report(report)

        await self._write_profiles(in_scope)
        await self._sync_approver_grants(in_scope)
        await self.annual_grant_service.settle(_current_us_ldaps(in_scope))
        return report

    def _read_employee_ldaps(self) -> frozenset[str]:
        """Reads `employees` group membership out of Redis.

        Disabled accounts count while they are still in the group: a leaver's
        last days are paid by the run after their account is closed, which
        needs their profile. No active member at all is a failed read, and
        comes back empty so that nothing is written on it.
        """
        active, disabled = (
            self.retry_utils.get_retry_on_transient(self.redis_client.hgetall, key)
            for key in (EMPLOYEES_GROUP_KEY, DISABLED_EMPLOYEES_KEY)
        )
        if not active:
            return frozenset()
        return frozenset(ldap.lower() for ldap in {**active, **(disabled or {})})

    async def _write_profiles(self, in_scope: list[dict]) -> None:
        """Writes changed profiles and drops anyone no longer in scope.

        Refuses to write anything when nobody is in scope but profiles are
        cached; see the check below.

        A change of entitlement is recorded on the ledger first, before Redis is
        overwritten. Detection compares tonight's profile against last night's,
        so overwriting first and then failing on the database would erase the
        evidence and the change would never be noticed again. The other way
        round the worst case is a second row on the same day, which the engine
        reads through a maximum and so cannot double-count.
        """
        cached = self.retry_utils.get_retry_on_transient(
            self.redis_client.hgetall, LEAVE_EMPLOYMENT_KEY
        )

        # Nobody in scope while the cache holds people is a failed read, not
        # everybody leaving at once. Dropping the cache would leave nobody
        # covered until the next run, and that run would take everyone for a
        # first sighting and record no level change made in between.
        if not in_scope and cached:
            raise RuntimeError(
                "The directory read found nobody in leave scope while "
                f"{len(cached)} employment profiles are cached; kept them all."
            )

        latest = {}
        for raw in in_scope:
            profile = build_employment_profile(raw)
            latest[profile.ldap] = json.dumps(
                {
                    "plan": profile.plan.value,
                    "level": profile.level,
                    "annual_hours": profile.annual_hours,
                    "hire_date": profile.hire_date,
                    "leave_date": profile.leave_date,
                    "manager_ldap": profile.manager_ldap,
                    "account_enabled": profile.account_enabled,
                    "problems": [problem.value for problem in profile.problems],
                },
                sort_keys=True,
            )

        await self._record_entitlement_changes(_entitlement_changes(cached, latest))

        self._warn_of_late_arrivals(cached, latest)

        pipe = self.redis_client.pipeline()
        changes_made = False

        stale = set(cached) - set(latest)
        if stale:
            pipe.hdel(LEAVE_EMPLOYMENT_KEY, *sorted(stale))
            changes_made = True
            self.logger.info(f"Dropped {len(stale)} profiles no longer in leave scope.")

        changed = {
            ldap: payload
            for ldap, payload in latest.items()
            if cached.get(ldap) != payload
        }
        if changed:
            pipe.hset(LEAVE_EMPLOYMENT_KEY, mapping=changed)
            changes_made = True
            self.logger.info(f"Wrote {len(changed)} employment profiles.")

        if changes_made:
            self.retry_utils.execute_pipeline(pipe)
        else:
            self.logger.info("Employment profiles unchanged, skipping write.")

    def _warn_of_late_arrivals(self, cached: dict, latest: dict) -> None:
        """Names people new to China leave who were hired before this year.

        The weekly run pays them from 1 January, which is right for somebody it
        had been missing and wrong for somebody whose leave was already settled
        elsewhere; only an administrator can tell.
        """
        year_start = business_today().replace(month=1, day=1).isoformat()
        late = []
        for ldap in sorted(set(latest) - set(cached)):
            profile = json.loads(latest[ldap])
            if (
                cached
                and plan_of(profile) is LeavePlan.CN_FULL_TIME
                and (profile["hire_date"] or year_start) < year_start
            ):
                late.append(ldap)
        if late:
            self.logger.warning(
                "New to leave though hired before this year, so accrual pays them "
                "from 1 January: %s. Check their balance.",
                ", ".join(late),
            )

    async def _sync_approver_grants(self, in_scope: list[dict]) -> None:
        """Keeps LEAVE_APPROVE on the Azure managers of the people leave covers.

        Only rows carrying AZURE_MANAGER_GRANT_SOURCE are granted or revoked,
        and somebody already holding the permission from any source gets no
        second row. A former manager keeps theirs while a request still waits
        on them: requests point at the manager of the day they were filed.

        Nobody in scope is read as a failed directory read, as in
        _write_profiles, and changes nothing.

        Args:
            in_scope: Tonight's flattened directory records for the people
                leave covers.
        """
        if not in_scope:
            return

        manager_ldaps = sorted({
            profile.manager_ldap
            for profile in (build_employment_profile(raw) for raw in in_scope)
            if profile.manager_ldap
        })

        async with self.database.session() as session:
            resolved = await self.participant_resolver.resolve(session, manager_ldaps)
            managers = set(resolved.by_ldap.values())
            sources = await self.user_permissions_repository.get_active_sources_by_user(
                session, Permission.LEAVE_APPROVE
            )

            to_grant = sorted(managers - set(sources))
            synced = {
                user_id
                for user_id, granted_by in sources.items()
                if AZURE_MANAGER_GRANT_SOURCE in granted_by
            }
            former = synced - managers
            still_waited_on = (
                await self.leave_request_repository.approvers_with_pending(
                    session, sorted(former)
                )
            )
            to_revoke = sorted(former - still_waited_on)

            for user_id in to_grant:
                await self.user_permissions_repository.grant(
                    session,
                    user_id,
                    [Permission.LEAVE_APPROVE],
                    AZURE_MANAGER_GRANT_SOURCE,
                )
            await self.user_permissions_repository.revoke_from_source(
                session, to_revoke, Permission.LEAVE_APPROVE, AZURE_MANAGER_GRANT_SOURCE
            )
            if to_grant or to_revoke:
                await session.commit()

        if to_grant or to_revoke:
            self.logger.info(
                "Leave approve permission: granted to user_ids %s, revoked from %s.",
                to_grant,
                to_revoke,
            )
        if still_waited_on:
            self.logger.info(
                "Leave approve permission kept for former managers %s until "
                "their pending requests are decided.",
                sorted(still_waited_on),
            )
        unmatched = sorted(resolved.unresolved + resolved.not_internal)
        if unmatched:
            self.logger.warning(
                "Leave managers without an internal purrf account, who cannot "
                "approve and whose reports cannot file: %s",
                ", ".join(unmatched),
            )

    async def _record_entitlement_changes(
        self, changes: list[_EntitlementChange]
    ) -> None:
        """Appends a zero-hour ledger row per entitlement change.

        The row is read for its date and the entitlement on either side, not
        its amount: carrying no hours is what lets a balance stay the plain sum
        of every row, with no type filter for a reader to forget. Anyone without a purrf account cannot have a row
        pointing at them, so they are named in a warning instead.

        Args:
            changes: Detected changes, in ldap order.
        """
        if not changes:
            return

        async with self.database.session() as session:
            resolved = await self.participant_resolver.resolve(
                session, [change.ldap for change in changes]
            )
            entries = [
                LeaveLedgerEntity(
                    user_id=resolved.by_ldap[change.ldap],
                    entry_type=LeaveEntryType.LEVEL_CHANGE,
                    hours=Decimal("0.00"),
                    effective_date=business_today(),
                    note=f"{change.old_level} -> {change.new_level}",
                    annual_hours_before=change.old_annual_hours,
                    annual_hours_after=change.new_annual_hours,
                    region=change.region,
                )
                for change in changes
                if change.ldap in resolved.by_ldap
            ]
            if entries:
                await self.leave_ledger_repository.add_entries(session, entries)
                await session.commit()
                self.logger.info(
                    "Recorded %s leave entitlement change(s): %s",
                    len(entries),
                    ", ".join(
                        f"{change.ldap} {change.old_level}->{change.new_level}"
                        for change in changes
                        if change.ldap in resolved.by_ldap
                    ),
                )

        unwritable = [
            change.ldap for change in changes if change.ldap not in resolved.by_ldap
        ]
        if unwritable:
            self.logger.warning(
                "Leave entitlement changed for %s, who have no purrf account to "
                "record it against. Their accrual will be computed as if the "
                "level had always been the new one.",
                ", ".join(unwritable),
            )

    def _log_report(self, report: CoverageReport) -> None:
        """Prints the coverage report."""
        self.logger.info(
            f"Leave scope: {report.in_scope_count} of {report.fetched_count} "
            f"directory users. Levels: {report.level_distribution}"
        )

        for field, (present, total) in sorted(report.field_coverage.items()):
            log = self.logger.warning if present < total else self.logger.info
            log(f"Field '{field}' coverage: {present}/{total}")

        if report.blocked_no_manager:
            self.logger.error(
                f"{len(report.blocked_no_manager)} in-scope people have no manager in "
                f"Azure and cannot submit any leave request, including sick leave: "
                f"{', '.join(report.blocked_no_manager)}"
            )

        if report.needs_attention:
            self.logger.error(
                f"{len(report.needs_attention)} in-scope people have unusable "
                f"employment data: {report.needs_attention}"
            )

        if report.unknown_eligibility:
            self.logger.error(
                f"{len(report.unknown_eligibility)} employees have blank admission "
                f"fields, so the leave system is leaving them out: "
                f"{report.unknown_eligibility}"
            )

        if report.not_in_employees_group:
            self.logger.warning(
                "China full-timers outside the Employees group, whom leave does "
                "not cover: %s",
                ", ".join(report.not_in_employees_group),
            )


def _flatten(graph_user) -> dict:
    """Reduces a Graph SDK user object to the plain payload the parsers expect.

    The SDK is snake_case while the rest of this package speaks Graph field
    names, so the translation happens once, here.
    """
    return {
        "id": graph_user.id,
        "mail": graph_user.mail,
        "jobTitle": graph_user.job_title,
        "officeLocation": graph_user.office_location,
        "employeeType": graph_user.employee_type,
        "accountEnabled": graph_user.account_enabled,
        "employeeHireDate": _as_text(graph_user.employee_hire_date),
        "employeeLeaveDateTime": _as_text(graph_user.employee_leave_date_time),
        "managerLdap": _manager_ldap(graph_user),
    }


def _manager_ldap(graph_user) -> str | None:
    """Derives the approver's ldap from the manager expanded onto the user.

    Absent when nobody is assigned, which is expected data -- recorded as a
    problem on the profile, never raised.
    """
    manager = getattr(graph_user, "manager", None)
    mail = getattr(manager, "mail", None) if manager is not None else None
    if not mail or "@" not in mail:
        return None
    return mail.split("@")[0].lower()


def _as_text(value) -> str | None:
    """Renders a Graph date field as text, whether the SDK typed it or not."""
    if value is None:
        return None
    return value if isinstance(value, str) else value.isoformat()


def _current_us_ldaps(in_scope: list[dict]) -> list[str]:
    """Who is under the United States rules and has not left."""
    today = business_today(LeaveRegion.US).isoformat()
    return [
        profile.ldap
        for profile in (build_employment_profile(raw) for raw in in_scope)
        if profile.plan is LeavePlan.US
        and profile.account_enabled
        and not (profile.leave_date and profile.leave_date <= today)
    ]


def _entitlement_changes(cached: dict, latest: dict) -> list[_EntitlementChange]:
    """Finds whose annual entitlement moved between the two nights.

    Three cases deliberately produce nothing, all of them erring towards
    over-paying, which is visible in a balance, rather than under-paying, which
    is not:

    * **A first sighting.** Nothing to compare against, and treating an arrival
      as a change would start their accrual today and lose the year to date.
    * **A title that stopped parsing.** It yields 0h, which looks exactly like a
      demotion; acting on it would freeze that person's accrual until somebody
      noticed.
    * **A title that started parsing.** The mirror image -- a typo being fixed.
      Recording it would restart the proportion today and drop the hours they
      should already have had.

    A move between L2, L3 and L4 also produces nothing: they share an
    entitlement, so there is no proportion to split.

    A move between China and the United States is always recorded, whatever the
    levels: accrual stops or starts that day, and the row marks where the one
    balance ends and the other begins.

    Args:
        cached: Last night's profiles, ldap to JSON text.
        latest: Tonight's, in the same shape.

    Returns:
        The changes, in ldap order.
    """
    changes = []
    for ldap in sorted(latest):
        if ldap not in cached:
            continue
        try:
            before = json.loads(cached[ldap])
            after = json.loads(latest[ldap])
        except (TypeError, ValueError):
            continue

        old_plan, new_plan = plan_of(before), plan_of(after)
        if old_plan is not new_plan:
            changes.append(
                _EntitlementChange(
                    ldap=ldap,
                    old_level=PLAN_LABELS[old_plan],
                    new_level=PLAN_LABELS[new_plan],
                    old_annual_hours=int(before.get("annual_hours") or 0),
                    new_annual_hours=int(after.get("annual_hours") or 0),
                    region=REGION_BY_PLAN[new_plan],
                )
            )
            continue

        if before.get("level") is None or after.get("level") is None:
            continue
        if before.get("annual_hours") == after.get("annual_hours"):
            continue

        changes.append(
            _EntitlementChange(
                ldap=ldap,
                old_level=before["level"],
                new_level=after["level"],
                old_annual_hours=int(before.get("annual_hours") or 0),
                new_annual_hours=int(after.get("annual_hours") or 0),
            )
        )
    return changes
