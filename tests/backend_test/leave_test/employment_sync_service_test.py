import json
from decimal import Decimal
from unittest import main, IsolatedAsyncioTestCase
from unittest.mock import MagicMock, AsyncMock

from backend.common.leave_enums import LeaveEntryType, LeaveRegion
from backend.common.permissions import AZURE_MANAGER_GRANT_SOURCE, Permission
from backend.leave.leave_participants import ResolvedParticipants

from backend.leave.employment_sync_service import (
    EmploymentSyncService,
    DISABLED_EMPLOYEES_KEY,
    EMPLOYEES_GROUP_KEY,
    LEAVE_EMPLOYMENT_KEY,
)


def make_graph_user(
    user_id,
    mail,
    employee_type="Full-time Employee",
    office_location="CN-CAN-ZQ",
    job_title="Software Engineer (L3)",
    hire_date="2024-03-01T00:00:00Z",
    leave_date=None,
    manager_mail="bob@circlecat.org",
    account_enabled=True,
):
    user = MagicMock()
    user.id = user_id
    user.mail = mail
    user.employee_type = employee_type
    user.office_location = office_location
    user.job_title = job_title
    user.employee_hire_date = hire_date
    user.employee_leave_date_time = leave_date
    user.account_enabled = account_enabled
    if manager_mail is None:
        user.manager = None
    else:
        manager = MagicMock()
        manager.mail = manager_mail
        user.manager = manager
    return user


class EmploymentSyncServiceTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.logger = MagicMock()
        self.redis_client = MagicMock()
        self.microsoft_service = MagicMock()
        self.retry_utils = MagicMock()
        self.retry_utils.get_retry_on_transient = lambda fn, *a, **kw: fn(*a, **kw)
        self.retry_utils.execute_pipeline = lambda pipeline: pipeline.execute()
        self.session = MagicMock()
        self.session.commit = AsyncMock()
        self.database = MagicMock()
        self.database.session.return_value.__aenter__.return_value = self.session
        self.database.session.return_value.__aexit__.return_value = None
        self.ledger_repository = MagicMock()
        self.ledger_repository.add_entries = AsyncMock()
        self.resolver = MagicMock()
        self.resolver.resolve = AsyncMock(
            return_value=ResolvedParticipants(
                by_ldap={"alice": 10}, unresolved=(), not_internal=()
            )
        )
        self.permissions_repository = MagicMock()
        self.permissions_repository.get_active_sources_by_user = AsyncMock(
            return_value={}
        )
        self.permissions_repository.grant = AsyncMock()
        self.permissions_repository.revoke_from_source = AsyncMock()
        self.annual_grants = MagicMock()
        self.annual_grants.settle = AsyncMock()
        self.requests_repository = MagicMock()
        self.requests_repository.approvers_with_pending = AsyncMock(return_value=set())
        self.service = EmploymentSyncService(
            self.logger,
            self.redis_client,
            self.microsoft_service,
            self.retry_utils,
            self.database,
            self.ledger_repository,
            self.resolver,
            self.permissions_repository,
            self.requests_repository,
            self.annual_grants,
        )

    def _cached(self, level="L3", annual_hours=80):
        return json.dumps(
            {
                "level": level,
                "annual_hours": annual_hours,
                "hire_date": "2024-03-01",
                "leave_date": None,
                "manager_ldap": "bob",
                "account_enabled": True,
                "problems": [],
            },
            sort_keys=True,
        )

    def _level_changes(self):
        return [
            entry
            for call in self.ledger_repository.add_entries.await_args_list
            for entry in call.args[1]
        ]

    def _stub_redis(self, employee_ldaps, cached_profiles, disabled_ldaps=()):
        """Routes hgetall by key -- group membership and profiles are separate hashes."""
        by_key = {
            EMPLOYEES_GROUP_KEY: {ldap: "Display Name" for ldap in employee_ldaps},
            DISABLED_EMPLOYEES_KEY: {ldap: "Display Name" for ldap in disabled_ldaps},
            LEAVE_EMPLOYMENT_KEY: cached_profiles,
        }
        self.redis_client.hgetall.side_effect = lambda key: by_key.get(key, {})

    async def test_takes_the_manager_from_the_expanded_payload(self):
        """One expanded query carries every manager; no per-user lookup."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(employee_ldaps=["alice", "carl", "dana"], cached_profiles={})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        written = json.loads(pipe.hset.call_args.kwargs["mapping"]["alice"])
        self.assertEqual(written["manager_ldap"], "bob")

    async def test_stores_the_ldaps_lowercased(self):
        """Azure keeps addresses as typed; the directory copy is lowercased."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user(
                    "id-alice", "Alice@circlecat.org", manager_mail="Bob@circlecat.org"
                )
            ]
        )
        self._stub_redis(employee_ldaps=["alice", "carl", "dana"], cached_profiles={})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        written = json.loads(pipe.hset.call_args.kwargs["mapping"]["alice"])
        self.assertEqual(written["manager_ldap"], "bob")

    async def test_writes_one_profile_per_in_scope_person(self):
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(employee_ldaps=["alice", "carl", "dana"], cached_profiles={})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        written = pipe.hset.call_args.kwargs["mapping"]
        self.assertEqual(list(written.keys()), ["alice"])
        self.assertEqual(
            json.loads(written["alice"]),
            {
                "plan": "cn_full_time",
                "level": "L3",
                "annual_hours": 80,
                "hire_date": "2024-03-01",
                "leave_date": None,
                "manager_ldap": "bob",
                "account_enabled": True,
                "problems": [],
            },
        )

    async def test_a_disabled_account_reaches_the_profile_as_disabled(self):
        """The accrual engine's only fallback for "has left" when Azure carries
        no leave date -- which is the state one of the five China full-timers is
        actually in. It has to survive the whole path into Redis."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user(
                    "id-alice", "alice@circlecat.org", account_enabled=False
                )
            ]
        )
        self._stub_redis(employee_ldaps=["alice"], cached_profiles={})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        written = json.loads(pipe.hset.call_args.kwargs["mapping"]["alice"])
        self.assertFalse(written["account_enabled"])

    async def test_an_entitlement_change_is_recorded_on_the_ledger(self):
        """The accrual engine needs the date its rate changed and the rate on
        either side; Azure keeps only the current value. Zero hours, because
        the row is a marker and not a grant."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached(level="L1", annual_hours=0)},
        )

        await self.service.sync_employment_profiles_to_redis()

        entry = self._level_changes()[0]
        self.assertEqual(entry.entry_type, LeaveEntryType.LEVEL_CHANGE)
        self.assertEqual(entry.user_id, 10)
        self.assertEqual(entry.hours, Decimal("0.00"))
        self.assertEqual(entry.note, "L1 -> L3")
        self.assertEqual(entry.annual_hours_before, 0)
        self.assertEqual(entry.annual_hours_after, 80)

    async def test_the_ledger_row_lands_before_redis_is_overwritten(self):
        """Detection compares against last night's cached profile. Writing
        Redis first and then failing on the database would erase the evidence
        and the change would never be noticed again."""
        order = []
        self.ledger_repository.add_entries = AsyncMock(
            side_effect=lambda *a, **k: order.append("ledger")
        )
        pipe = self.redis_client.pipeline.return_value
        pipe.execute.side_effect = lambda *a, **k: order.append("redis")
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached(level="L1", annual_hours=0)},
        )

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(order, ["ledger", "redis"])

    async def test_a_promotion_that_does_not_change_the_entitlement_writes_nothing(
        self,
    ):
        """L2, L3 and L4 all sit at 80h, so a move between them changes no
        number. A row would only reset the proportion for nothing."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached(level="L2", annual_hours=80)},
        )

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._level_changes(), [])

    async def test_a_first_sighting_writes_nothing(self):
        """Nothing to compare against. Treating an arrival as a change would
        start their accrual today and lose the year to date."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(employee_ldaps=["alice"], cached_profiles={})

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._level_changes(), [])

    async def test_a_title_that_stops_parsing_writes_nothing(self):
        """An unparseable title yields 0h, which looks like a demotion. Acting
        on it would freeze that person's accrual until somebody noticed."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user(
                    "id-alice", "alice@circlecat.org", job_title="Software Engineer"
                )
            ]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached()},
        )

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._level_changes(), [])

    async def test_a_title_that_starts_parsing_writes_nothing_either(self):
        """The mirror image: a typo being fixed. Recording it would restart the
        proportion today and drop the hours they should already have had."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached(level=None, annual_hours=0)},
        )

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._level_changes(), [])

    async def test_someone_with_no_purrf_account_is_reported_not_written(self):
        self.resolver.resolve.return_value = ResolvedParticipants(
            by_ldap={}, unresolved=("alice",), not_internal=()
        )
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached(level="L1", annual_hours=0)},
        )

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._level_changes(), [])
        self.logger.warning.assert_called()

    async def test_moving_to_the_united_states_is_recorded_whatever_the_level(self):
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user(
                    "id-alice", "alice@circlecat.org", office_location="US-CA-SFO"
                )
            ]
        )
        self.resolver.resolve.return_value = ResolvedParticipants(
            by_ldap={"alice": 10}, unresolved=(), not_internal=()
        )
        self._stub_redis(
            employee_ldaps=["alice"], cached_profiles={"alice": self._cached()}
        )

        await self.service.sync_employment_profiles_to_redis()

        (change,) = self._level_changes()
        self.assertEqual(change.note, "China -> United States")
        self.assertEqual(change.annual_hours_before, 80)
        self.assertEqual(change.annual_hours_after, 0)
        self.assertIs(change.region, LeaveRegion.US)

    async def test_disabled_members_alone_are_a_failed_read(self):
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-off", "off@circlecat.org", account_enabled=False)
            ]
        )
        self._stub_redis(
            employee_ldaps=[],
            cached_profiles={"alice": self._cached()},
            disabled_ldaps=["off"],
        )

        with self.assertRaisesRegex(RuntimeError, "kept them all"):
            await self.service.sync_employment_profiles_to_redis()

    async def test_yearly_leave_is_settled_for_the_united_states_only(self):
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-alice", "alice@circlecat.org"),
                make_graph_user(
                    "id-uma", "Uma@circlecat.org", office_location="US-CA-SFO"
                ),
                make_graph_user(
                    "id-gone",
                    "gone@circlecat.org",
                    office_location="US-CA-SFO",
                    leave_date="2020-01-01T00:00:00Z",
                ),
                make_graph_user(
                    "id-off",
                    "off@circlecat.org",
                    office_location="US-CA-SFO",
                    account_enabled=False,
                ),
                make_graph_user(
                    "id-vol", "vol@circlecat.org", office_location="US-CA-SFO"
                ),
            ]
        )
        self._stub_redis(
            employee_ldaps=["alice", "uma", "gone"],
            cached_profiles={},
            disabled_ldaps=["off"],
        )
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        self.annual_grants.settle.assert_awaited_once_with(["uma"])
        written = pipe.hset.call_args.kwargs["mapping"]
        self.assertEqual(json.loads(written["uma"])["plan"], "us")
        self.assertEqual(json.loads(written["alice"])["plan"], "cn_full_time")
        self.assertIs(json.loads(written["off"])["account_enabled"], False)
        self.assertNotIn("vol", written)

    async def test_nobody_changing_level_writes_no_ledger_row(self):
        """The ordinary night: the only resolve is the managers' one."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"], cached_profiles={"alice": self._cached()}
        )

        await self.service.sync_employment_profiles_to_redis()

        self.ledger_repository.add_entries.assert_not_awaited()
        self.assertEqual(
            [call.args[1] for call in self.resolver.resolve.await_args_list], [["bob"]]
        )

    async def test_removes_people_who_left_the_scope(self):
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": "{}", "gone": "{}"},
        )
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        pipe.hdel.assert_called_once()
        self.assertEqual(pipe.hdel.call_args.args[1:], ("gone",))

    async def test_an_empty_read_keeps_every_cached_profile(self):
        """An empty directory read is a failed read, not everybody leaving.
        Dropping the cache would leave nobody covered until the next run, and
        that run would see everyone as a first sighting and record no level
        change made in between."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(return_value=[])
        self._stub_redis(
            employee_ldaps=["alice"],
            cached_profiles={"alice": self._cached(), "carol": self._cached()},
        )
        pipe = self.redis_client.pipeline.return_value

        with self.assertRaises(RuntimeError):
            await self.service.sync_employment_profiles_to_redis()

        pipe.hdel.assert_not_called()
        pipe.hset.assert_not_called()
        pipe.execute.assert_not_called()
        self.ledger_repository.add_entries.assert_not_awaited()

    async def test_a_read_with_nobody_in_scope_keeps_every_cached_profile(self):
        """Users came back, but none in leave scope: the same failure, from a
        filter or a field that stopped arriving."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-alice", "alice@circlecat.org", employee_type=None)
            ]
        )
        self._stub_redis(
            employee_ldaps=["alice"], cached_profiles={"alice": self._cached()}
        )
        pipe = self.redis_client.pipeline.return_value

        with self.assertRaises(RuntimeError):
            await self.service.sync_employment_profiles_to_redis()

        pipe.hdel.assert_not_called()
        pipe.execute.assert_not_called()

    async def test_an_empty_read_with_nothing_cached_is_not_an_error(self):
        """A fresh environment has nothing to protect."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(return_value=[])
        self._stub_redis(employee_ldaps=[], cached_profiles={})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        pipe.execute.assert_not_called()

    async def test_writes_nothing_when_no_profile_changed(self):
        unchanged = json.dumps(
            {
                "plan": "cn_full_time",
                "level": "L3",
                "annual_hours": 80,
                "hire_date": "2024-03-01",
                "leave_date": None,
                "manager_ldap": "bob",
                "account_enabled": True,
                "problems": [],
            },
            sort_keys=True,
        )
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(employee_ldaps=["alice"], cached_profiles={"alice": unchanged})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        pipe.hset.assert_not_called()
        pipe.execute.assert_not_called()

    async def test_a_missing_manager_still_produces_a_profile(self):
        """One unconfigured person must not abort the sync -- it is recorded as a problem."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-alice", "alice@circlecat.org", manager_mail=None)
            ]
        )
        self._stub_redis(employee_ldaps=["alice", "carl", "dana"], cached_profiles={})
        pipe = self.redis_client.pipeline.return_value

        await self.service.sync_employment_profiles_to_redis()

        written = json.loads(pipe.hset.call_args.kwargs["mapping"]["alice"])
        self.assertEqual(written["problems"], ["missing_manager"])

    async def test_returns_the_coverage_report(self):
        """The report is the deliverable of this slice, so the caller gets it back."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-alice", "alice@circlecat.org"),
                make_graph_user(
                    "id-carl", "carl@circlecat.org", employee_type="Intern"
                ),
            ]
        )
        self._stub_redis(employee_ldaps=["alice", "carl", "dana"], cached_profiles={})

        report = await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(report.fetched_count, 2)
        self.assertEqual(report.in_scope_count, 1)
        self.assertEqual(report.level_distribution, {"L3": 1})

    async def test_employee_group_membership_comes_from_redis_not_graph(self):
        """The member sync wrote that hash earlier in the same run."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[make_graph_user("id-alice", "alice@circlecat.org")]
        )
        self._stub_redis(employee_ldaps=["alice"], cached_profiles={})

        await self.service.sync_employment_profiles_to_redis()

        self.redis_client.hgetall.assert_any_call(EMPLOYEES_GROUP_KEY)
        self.microsoft_service.list_all_groups.assert_not_called()
        self.microsoft_service.get_group_members.assert_not_called()

    async def test_an_employee_with_a_blank_admission_field_is_reported(self):
        """Otherwise a China full-timer with a blank employeeType accrues nothing, silently."""
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-erin", "erin@circlecat.org", employee_type=None)
            ]
        )
        self._stub_redis(employee_ldaps=["erin"], cached_profiles={})

        report = await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(report.in_scope_count, 0)
        self.assertEqual(report.unknown_eligibility, {"erin": ["employeeType"]})

    async def test_a_volunteer_with_the_same_blank_field_is_not_reported(self):
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user("id-vera", "vera@circlecat.org", employee_type=None)
            ]
        )
        self._stub_redis(employee_ldaps=[], cached_profiles={})

        report = await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(report.unknown_eligibility, {})


class ApproverGrantSyncTest(IsolatedAsyncioTestCase):
    """The LEAVE_APPROVE rows the nightly sync keeps on the Azure managers."""

    def setUp(self):
        self.logger = MagicMock()
        self.redis_client = MagicMock()
        self.redis_client.hgetall.return_value = {}
        self.microsoft_service = MagicMock()
        self.retry_utils = MagicMock()
        self.retry_utils.get_retry_on_transient = lambda fn, *a, **kw: fn(*a, **kw)
        self.retry_utils.execute_pipeline = lambda pipeline: pipeline.execute()
        self.events = []
        self.session = MagicMock()
        self.session.commit = AsyncMock(
            side_effect=lambda: self.events.append("commit")
        )
        self.database = MagicMock()
        self.database.session.return_value.__aenter__.return_value = self.session
        self.database.session.return_value.__aexit__.return_value = None
        self.resolver = MagicMock()
        self.accounts = {"mona": 31, "nils": 47, "omar": 58}
        self.resolver.resolve = AsyncMock(side_effect=self._resolve)
        self.permissions_repository = MagicMock()
        self.permissions_repository.get_active_sources_by_user = AsyncMock(
            return_value={}
        )
        self.permissions_repository.grant = AsyncMock(
            side_effect=lambda *a, **kw: self.events.append("grant")
        )
        self.permissions_repository.revoke_from_source = AsyncMock(
            side_effect=lambda *a, **kw: self.events.append("revoke")
        )
        self.annual_grants = MagicMock()
        self.annual_grants.settle = AsyncMock()
        self.requests_repository = MagicMock()
        self.requests_repository.approvers_with_pending = AsyncMock(return_value=set())
        self.service = EmploymentSyncService(
            self.logger,
            self.redis_client,
            self.microsoft_service,
            self.retry_utils,
            self.database,
            MagicMock(),
            self.resolver,
            self.permissions_repository,
            self.requests_repository,
            self.annual_grants,
        )

    async def _resolve(self, session, ldaps):
        by_ldap = {ldap: self.accounts[ldap] for ldap in ldaps if ldap in self.accounts}
        unresolved = tuple(ldap for ldap in ldaps if ldap not in self.accounts)
        return ResolvedParticipants(
            by_ldap=by_ldap, unresolved=unresolved, not_internal=()
        )

    def _directory(self, *pairs):
        """One in-scope employee per (employee, manager) pair."""
        group = {employee: "Display Name" for employee, _ in pairs}
        self.redis_client.hgetall.side_effect = lambda key: (
            group if key == EMPLOYEES_GROUP_KEY else {}
        )
        self.microsoft_service.get_all_microsoft_members = AsyncMock(
            return_value=[
                make_graph_user(
                    f"id-{employee}",
                    f"{employee}@circlecat.org",
                    manager_mail=f"{manager}@circlecat.org" if manager else None,
                )
                for employee, manager in pairs
            ]
        )

    def _granted(self):
        return [
            (call.args[1], call.args[2], call.args[3])
            for call in self.permissions_repository.grant.await_args_list
        ]

    def _revoked(self):
        calls = self.permissions_repository.revoke_from_source.await_args_list
        self.assertEqual(len(calls), 1)
        _, user_ids, permission, source = calls[0].args
        self.assertEqual(permission, Permission.LEAVE_APPROVE)
        self.assertEqual(source, AZURE_MANAGER_GRANT_SOURCE)
        return user_ids

    async def test_grants_each_manager_once_from_the_sync_source(self):
        self._directory(("ivy", "mona"), ("jude", "mona"), ("kent", "nils"))

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(
            self.resolver.resolve.await_args_list[-1].args[1], ["mona", "nils"]
        )
        self.assertEqual(
            self._granted(),
            [
                (31, [Permission.LEAVE_APPROVE], AZURE_MANAGER_GRANT_SOURCE),
                (47, [Permission.LEAVE_APPROVE], AZURE_MANAGER_GRANT_SOURCE),
            ],
        )
        self.assertEqual(self.events, ["grant", "grant", "revoke", "commit"])

    async def test_a_manager_holding_it_from_an_admin_gets_no_second_row(self):
        self._directory(("ivy", "mona"))
        self.permissions_repository.get_active_sources_by_user.return_value = {
            31: {"admin"}
        }

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._granted(), [])
        self.assertEqual(self._revoked(), [])
        self.session.commit.assert_not_awaited()

    async def test_revokes_the_sync_row_of_somebody_no_longer_a_manager(self):
        self._directory(("ivy", "mona"))
        self.permissions_repository.get_active_sources_by_user.return_value = {
            31: {AZURE_MANAGER_GRANT_SOURCE},
            58: {AZURE_MANAGER_GRANT_SOURCE},
        }

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._revoked(), [58])
        self.assertEqual(self.events, ["revoke", "commit"])

    async def test_keeps_it_while_a_request_still_waits_on_a_former_manager(self):
        self._directory(("ivy", "mona"))
        self.permissions_repository.get_active_sources_by_user.return_value = {
            47: {AZURE_MANAGER_GRANT_SOURCE},
            58: {AZURE_MANAGER_GRANT_SOURCE},
        }
        self.requests_repository.approvers_with_pending.return_value = {47}

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(
            self.requests_repository.approvers_with_pending.await_args.args[1], [47, 58]
        )
        self.assertEqual(self._revoked(), [58])

    async def test_never_revokes_a_grant_an_admin_made(self):
        self._directory(("ivy", "mona"))
        self.permissions_repository.get_active_sources_by_user.return_value = {
            31: {AZURE_MANAGER_GRANT_SOURCE},
            47: {"admin"},
        }

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self._revoked(), [])
        self.requests_repository.approvers_with_pending.assert_awaited_once()
        self.assertEqual(
            self.requests_repository.approvers_with_pending.await_args.args[1], []
        )

    async def test_nobody_in_scope_changes_no_grant(self):
        """An empty directory read must not take every manager's permission."""
        self._directory()
        self.permissions_repository.get_active_sources_by_user.return_value = {
            31: {AZURE_MANAGER_GRANT_SOURCE}
        }

        await self.service.sync_employment_profiles_to_redis()

        self.permissions_repository.get_active_sources_by_user.assert_not_awaited()
        self.permissions_repository.grant.assert_not_awaited()
        self.permissions_repository.revoke_from_source.assert_not_awaited()

    async def test_a_manager_without_an_account_is_named_and_skipped(self):
        self._directory(("ivy", "mona"), ("kent", "pia"))

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(
            self._granted(),
            [(31, [Permission.LEAVE_APPROVE], AZURE_MANAGER_GRANT_SOURCE)],
        )
        warning = self.logger.warning.call_args.args
        self.assertIn("pia", warning[1])

    async def test_somebody_with_no_manager_adds_nobody(self):
        self._directory(("ivy", None))

        await self.service.sync_employment_profiles_to_redis()

        self.assertEqual(self.resolver.resolve.await_args_list[-1].args[1], [])
        self.assertEqual(self._granted(), [])


if __name__ == "__main__":
    main()
