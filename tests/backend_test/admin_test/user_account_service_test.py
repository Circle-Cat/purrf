import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from backend.admin.user_account_service import UserAccountService
from backend.admin.block_service import BLOCK_USER
from backend.common.approval_enums import ApprovalRequestStatus
from backend.common.exceptions import ConflictError
from backend.common.recruiting_enums import ApplicationStage
from backend.dto.block_dto import OpenMentorshipRoundDto
from backend.entity.approval_request_entity import ApprovalRequestEntity
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.user_identities_entity import UserIdentitiesEntity
from backend.entity.users_entity import UsersEntity

ME = 1
BLOCKED = 2
REVIEWER = 3
OTHER_ADMIN = 4
TARGET = 5


def _user(user_id, *, first="Yanpei", last="Wang", preferred=None, **flags):
    """A real entity, never a bare MagicMock: every attribute of a MagicMock is
    truthy, which silently turns is_active/is_blocked checks into whatever the
    caller hoped for."""
    row = UsersEntity(
        first_name=first,
        last_name=last,
        preferred_name=preferred,
        timezone="UTC",
        is_active=flags.get("is_active", True),
        updated_timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    row.user_id = user_id
    row.is_super_admin = flags.get("is_super_admin", False)
    row.is_blocked = flags.get("is_blocked", False)
    row.blocked_by = flags.get("blocked_by")
    row.blocked_at = flags.get("blocked_at")
    row.blocked_reason = flags.get("blocked_reason")
    row.deactivated_by = flags.get("deactivated_by")
    row.deactivated_at = flags.get("deactivated_at")
    row.deactivated_reason = flags.get("deactivated_reason")
    return row


def _application(application_id, stage):
    return SimpleNamespace(application_id=application_id, stage=stage)


def _interview(start_at):
    return SimpleNamespace(start_at=start_at)


SPRING_ENDS = datetime(2026, 12, 15, 23, 59, tzinfo=timezone.utc)


def _open_round(
    name="Spring 2026", role="mentor", pairs=2, pending=False, ends=SPRING_ENDS
):
    return OpenMentorshipRoundDto(
        round_id=7,
        round_name=name,
        role=role,
        pair_count=pairs,
        withdraw_pending=pending,
        ends_at=ends,
    )


def _pending(request_id, target_user_id, reviewer_id):
    row = ApprovalRequestEntity(
        action=BLOCK_USER,
        target_type="user",
        target_id=str(target_user_id),
        payload={"raised_from": "recruiting_board"},
        raised_by=OTHER_ADMIN,
        reason="second no-show",
        reviewer_id=reviewer_id,
        status=ApprovalRequestStatus.PENDING,
    )
    row.request_id = request_id
    return row


class TestUserAccountService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.users = AsyncMock()
        self.user_emails = AsyncMock()
        self.user_identities = AsyncMock()
        self.approvals = AsyncMock()
        self.applications = AsyncMock()
        self.interviews = AsyncMock()
        self.mentorship = AsyncMock()
        self.mentorship.list_open.return_value = []
        self.user_permissions = AsyncMock()
        self.grants: dict[int, set[str]] = {}
        self.user_permissions.get_active_permission_names.side_effect = (
            lambda _session, user_id: self.grants.get(user_id, set())
        )
        self.logger = Mock()

        self.user_emails.get_contact_emails_by_user_ids.return_value = {}
        self.users.get_all_by_ids.return_value = []
        self.approvals.list_pending_for_reviewer.return_value = []

        self.service = UserAccountService(
            users_repository=self.users,
            user_emails_repository=self.user_emails,
            user_identities_repository=self.user_identities,
            user_permissions_repository=self.user_permissions,
            approval_service=self.approvals,
            application_repository=self.applications,
            application_interview_repository=self.interviews,
            open_participation_service=self.mentorship,
            logger=self.logger,
        )
        self.session = AsyncMock()

    # ---- writes -----------------------------------------------------------

    async def test_deactivate_self_is_rejected(self):
        """Deactivating yourself locks the only door back in."""
        self.users.get_user_by_user_id.return_value = _user(ME)

        with self.assertRaises(PermissionError):
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=ME, note=None
            )

        self.users.deactivate.assert_not_awaited()
        self.mentorship.list_open.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_deactivate_unknown_user_raises(self):
        self.users.get_user_by_user_id.return_value = None

        with self.assertRaises(ValueError):
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=999999, note=None
            )

        self.users.deactivate.assert_not_awaited()

    async def test_deactivate_writes_and_commits(self):
        self.users.get_user_by_user_id.return_value = _user(TARGET)

        await self.service.deactivate(
            self.session, actor_id=ME, user_id=TARGET, note="requested by email"
        )

        self.users.deactivate.assert_awaited_once_with(
            self.session, TARGET, ME, "requested by email"
        )
        self.session.commit.assert_awaited_once()

    async def test_deactivating_an_already_deactivated_account_is_refused(self):
        """A second deactivation would overwrite who did the first, and when."""
        self.users.get_user_by_user_id.return_value = _user(TARGET, is_active=False)

        with self.assertRaises(ConflictError) as caught:
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=TARGET, note="again"
            )

        self.assertEqual(caught.exception.code, "already_deactivated")
        self.assertEqual(str(caught.exception), "This account is already deactivated.")
        self.users.deactivate.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_deactivation_is_refused_while_a_mentorship_round_holds_them(self):
        self.users.get_user_by_user_id.return_value = _user(TARGET)
        self.mentorship.list_open.return_value = [
            _open_round(),
            _open_round(
                "Summer 2026",
                "mentee",
                pairs=0,
                pending=True,
                ends=datetime(2027, 3, 1, tzinfo=timezone.utc),
            ),
        ]

        with self.assertRaises(ConflictError) as caught:
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=TARGET, note=None
            )

        self.assertEqual(caught.exception.code, "mentorship_open")
        self.assertEqual(
            str(caught.exception),
            "Still in mentorship: Spring 2026 (mentor, 2 pairs) until "
            "2026-12-15 UTC; Summer 2026 (mentee, withdrawal awaiting approval) "
            "until 2027-03-01 UTC. Ask the mentorship admins to withdraw them, "
            "or deactivate once those dates have passed.",
        )
        self.mentorship.list_open.assert_awaited_once_with(self.session, TARGET)
        self.users.deactivate.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_one_pair_is_singular_and_a_missing_role_is_left_out(self):
        self.users.get_user_by_user_id.return_value = _user(TARGET)
        self.mentorship.list_open.return_value = [_open_round(role=None, pairs=1)]

        with self.assertRaises(ConflictError) as caught:
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=TARGET, note=None
            )

        self.assertIn(
            "Spring 2026 (1 pair) until 2026-12-15 UTC.", str(caught.exception)
        )

    async def test_with_every_withdrawal_pending_it_says_to_wait_for_the_decision(
        self,
    ):
        self.users.get_user_by_user_id.return_value = _user(TARGET)
        self.mentorship.list_open.return_value = [_open_round(pending=True)]

        with self.assertRaises(ConflictError) as caught:
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=TARGET, note=None
            )

        self.assertTrue(
            str(caught.exception).endswith(
                "Wait for the withdrawal to be decided, "
                "or deactivate once those dates have passed."
            )
        )

    async def test_preflight_names_the_rounds_and_reports_recruiting(self):
        self.users.get_user_by_user_id.return_value = _user(TARGET)
        self.mentorship.list_open.return_value = [_open_round()]
        self.applications.list_by_user.return_value = [
            (_application(1, ApplicationStage.HIRED), None),
            (_application(2, ApplicationStage.REJECTED), None),
            (_application(5, ApplicationStage.BLACKLISTED), None),
            (_application(3, ApplicationStage.TECH), None),
            (_application(4, ApplicationStage.APPLIED), None),
        ]
        now = datetime.now(timezone.utc)
        soon, later = now + timedelta(days=1), now + timedelta(days=3)
        self.interviews.list_by_application_ids.return_value = [
            _interview(later),
            _interview(now - timedelta(days=1)),
            _interview(soon),
        ]

        view = await self.service.deactivate_preflight(self.session, TARGET)

        self.assertEqual(view.mentorship_rounds, [_open_round()])
        self.interviews.list_by_application_ids.assert_awaited_once_with(
            self.session, [3, 4]
        )
        self.assertEqual(view.open_application_count, 2)
        self.assertEqual(view.interview_times, [soon, later])

    async def test_preflight_unknown_user_raises(self):
        self.users.get_user_by_user_id.return_value = None

        with self.assertRaises(ValueError):
            await self.service.deactivate_preflight(self.session, 999999)

        self.applications.list_by_user.assert_not_awaited()
        self.mentorship.list_open.assert_not_awaited()

    def _seed_people(self, *people):
        by_id = {row.user_id: row for row in people}
        self.users.get_user_by_user_id.side_effect = (
            lambda _session, user_id: by_id.get(user_id)
        )

    async def test_user_admin_cannot_deactivate_a_super_admin(self):
        self._seed_people(_user(ME), _user(TARGET, is_super_admin=True))
        self.grants[ME] = {"user.admin"}

        with self.assertRaisesRegex(
            PermissionError,
            "Only a permission admin can deactivate a permission admin.",
        ):
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=TARGET, note=None
            )

        self.users.deactivate.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_user_admin_cannot_deactivate_a_permission_manage_holder(self):
        self._seed_people(_user(ME), _user(TARGET))
        self.grants[ME] = {"user.admin"}
        self.grants[TARGET] = {"permission.manage"}

        with self.assertRaisesRegex(
            PermissionError,
            "Only a permission admin can deactivate a permission admin.",
        ):
            await self.service.deactivate(
                self.session, actor_id=ME, user_id=TARGET, note=None
            )

        self.users.deactivate.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_permission_manage_holder_can_deactivate_a_permission_admin(self):
        self._seed_people(_user(ME), _user(TARGET, is_super_admin=True))
        self.grants[ME] = {"user.admin", "permission.manage"}

        await self.service.deactivate(
            self.session, actor_id=ME, user_id=TARGET, note=None
        )

        self.users.deactivate.assert_awaited_once_with(self.session, TARGET, ME, None)
        self.session.commit.assert_awaited_once()

    async def test_super_admin_can_deactivate_a_permission_manage_holder(self):
        self._seed_people(_user(ME, is_super_admin=True), _user(TARGET))
        self.grants[TARGET] = {"permission.manage"}

        await self.service.deactivate(
            self.session, actor_id=ME, user_id=TARGET, note=None
        )

        self.users.deactivate.assert_awaited_once_with(self.session, TARGET, ME, None)

    async def test_user_admin_can_deactivate_another_user_admin(self):
        self._seed_people(_user(ME), _user(TARGET))
        self.grants[ME] = {"user.admin"}
        self.grants[TARGET] = {"user.admin", "mentorship.admin.write"}

        await self.service.deactivate(
            self.session, actor_id=ME, user_id=TARGET, note=None
        )

        self.users.deactivate.assert_awaited_once_with(self.session, TARGET, ME, None)
        self.session.commit.assert_awaited_once()

    async def test_reactivate_self_is_allowed(self):
        """Only deactivation is guarded: turning your own account back on
        cannot lock anyone out."""
        self.users.get_user_by_user_id.return_value = _user(ME, is_active=False)

        await self.service.reactivate(self.session, actor_id=ME, user_id=ME)

        self.users.reactivate.assert_awaited_once_with(self.session, ME)
        self.session.commit.assert_awaited_once()

    async def test_reactivate_unknown_user_raises(self):
        self.users.get_user_by_user_id.return_value = None

        with self.assertRaises(ValueError):
            await self.service.reactivate(self.session, actor_id=ME, user_id=999999)

    async def test_unblock_twice_neither_raises_nor_short_circuits(self):
        """The service does not guard against unblocking someone who is not
        blocked -- it always writes and always commits. Idempotency itself is a
        property of the repository's UPDATE, and is tested there, not here."""
        self.users.get_user_by_user_id.return_value = _user(TARGET)

        await self.service.unblock(self.session, actor_id=ME, user_id=TARGET)
        await self.service.unblock(self.session, actor_id=ME, user_id=TARGET)

        self.assertEqual(self.users.clear_block.await_count, 2)
        self.assertEqual(self.session.commit.await_count, 2)

    async def test_unblock_unknown_user_raises(self):
        self.users.get_user_by_user_id.return_value = None

        with self.assertRaises(ValueError):
            await self.service.unblock(self.session, actor_id=ME, user_id=999999)

    # ---- list -------------------------------------------------------------

    async def test_by_name_fields_are_resolved(self):
        """Permission holders/Audit showing bare user_id is one of the defects
        this project exists to fix -- new code must never reproduce it."""
        blocked = _user(
            BLOCKED,
            first="Sam",
            last="Stone",
            is_blocked=True,
            blocked_by=ME,
            blocked_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
            blocked_reason="cheated",
        )
        self.users.list_users.return_value = ([(blocked, True)], 1)
        self.users.get_all_by_ids.return_value = [_user(ME)]

        rows, total = await self.service.list_accounts(
            self.session, caller_id=ME, status="blocked", limit=50, offset=0
        )

        self.assertEqual(total, 1)
        self.assertEqual(rows[0].blocked_by, ME)
        self.assertEqual(rows[0].blocked_by_name, "Yanpei Wang")
        # One batched lookup for the whole page, never one query per row.
        self.users.get_all_by_ids.assert_awaited_once()

    async def test_by_name_uses_preferred_name(self):
        """blocked_by/deactivated_by name a colleague acting, and PUR-609 puts
        colleagues on preferred_name."""
        row = _user(BLOCKED, is_blocked=True, blocked_by=ME, blocked_reason="cheated")
        self.users.list_users.return_value = ([(row, True)], 1)
        self.users.get_all_by_ids.return_value = [_user(ME, preferred="Pei")]

        rows, _ = await self.service.list_accounts(
            self.session, caller_id=ME, limit=50, offset=0
        )

        self.assertEqual(rows[0].blocked_by_name, "Pei")

    async def test_nameless_actor_is_named_by_user_id(self):
        """An email-code account has no name; "Blocked by" must not be blank."""
        row = _user(BLOCKED, is_blocked=True, blocked_by=ME, blocked_reason="cheated")
        self.users.list_users.return_value = ([(row, True)], 1)
        self.users.get_all_by_ids.return_value = [_user(ME, first="", last="")]

        rows, _ = await self.service.list_accounts(
            self.session, caller_id=ME, limit=50, offset=0
        )

        self.assertEqual(rows[0].blocked_by_name, f"User {ME}")

    async def test_unresolvable_actor_leaves_the_name_none(self):
        """An audit trail can outlive the account it names."""
        row = _user(BLOCKED, is_blocked=True, blocked_by=404)
        self.users.list_users.return_value = ([(row, True)], 1)
        self.users.get_all_by_ids.return_value = []

        rows, _ = await self.service.list_accounts(
            self.session, caller_id=ME, limit=50, offset=0
        )

        self.assertEqual(rows[0].blocked_by, 404)
        self.assertIsNone(rows[0].blocked_by_name)

    async def test_page_with_no_actors_skips_the_lookup(self):
        self.users.list_users.return_value = ([(_user(TARGET), False)], 1)

        await self.service.list_accounts(self.session, caller_id=ME, limit=50, offset=0)

        self.users.get_all_by_ids.assert_not_awaited()

    async def test_pending_flag_is_scoped_to_caller(self):
        """A request names one reviewer; nobody else may even see it exists."""
        self.users.list_users.return_value = ([(_user(TARGET), False)], 1)
        self.approvals.list_pending_for_reviewer.return_value = [
            _pending(1, TARGET, REVIEWER)
        ]

        rows, _ = await self.service.list_accounts(
            self.session, caller_id=REVIEWER, limit=50, offset=0
        )
        self.assertTrue(rows[0].has_pending_block_request)

        self.approvals.list_pending_for_reviewer.return_value = []
        rows, _ = await self.service.list_accounts(
            self.session, caller_id=OTHER_ADMIN, limit=50, offset=0
        )
        self.assertFalse(rows[0].has_pending_block_request)

        self.approvals.list_pending_for_reviewer.assert_awaited_with(
            self.session, OTHER_ADMIN, [BLOCK_USER]
        )

    async def test_pending_flag_is_one_query_for_the_page(self):
        self.users.list_users.return_value = (
            [(_user(TARGET), False), (_user(BLOCKED), False)],
            2,
        )

        await self.service.list_accounts(
            self.session, caller_id=REVIEWER, limit=50, offset=0
        )

        self.assertEqual(self.approvals.list_pending_for_reviewer.await_count, 1)

    async def test_status_active_means_neither_deactivated_nor_blocked(self):
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session, caller_id=ME, status="active", limit=50, offset=0
        )

        kwargs = self.users.list_users.await_args.kwargs
        self.assertIs(kwargs["is_active"], True)
        self.assertIs(kwargs["is_blocked"], False)

    async def test_status_deactivated_reads_the_active_flag_only(self):
        """Blocked users are not hidden from the deactivated view by accident:
        the two states are independent."""
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session, caller_id=ME, status="deactivated", limit=50, offset=0
        )

        kwargs = self.users.list_users.await_args.kwargs
        self.assertIs(kwargs["is_active"], False)
        self.assertIsNone(kwargs["is_blocked"])

    async def test_status_blocked_reads_the_block_flag_only(self):
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session, caller_id=ME, status="blocked", limit=50, offset=0
        )

        kwargs = self.users.list_users.await_args.kwargs
        self.assertIs(kwargs["is_blocked"], True)
        self.assertIsNone(kwargs["is_active"])

    async def test_blocked_view_is_ordered_by_when_they_were_blocked(self):
        """Filtering to blocked accounts asks "who did we block, and when" --
        the job the retired blacklist page did, ordered the same way. Ordering
        that page by user_id buries the most recent block on an arbitrary
        page."""
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session, caller_id=ME, status="blocked", limit=50, offset=0
        )

        kwargs = self.users.list_users.await_args.kwargs
        self.assertEqual(kwargs["sort_by"], "blocked_at")
        self.assertEqual(kwargs["order"], "desc")

    async def test_other_views_keep_the_default_order(self):
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session, caller_id=ME, status="active", limit=50, offset=0
        )

        kwargs = self.users.list_users.await_args.kwargs
        self.assertIsNone(kwargs["sort_by"])
        self.assertEqual(kwargs["order"], "asc")

    async def test_sorts_by_user_id_in_either_direction(self):
        """Newest accounts first is the common question; it overrides the
        blocked view's default too."""
        self.users.list_users.return_value = ([], 0)

        for status in (None, "blocked"):
            for order in ("asc", "desc"):
                await self.service.list_accounts(
                    self.session,
                    caller_id=ME,
                    status=status,
                    sort_by="user_id",
                    order=order,
                    limit=50,
                    offset=0,
                )
                kwargs = self.users.list_users.await_args.kwargs
                self.assertEqual(
                    (kwargs["sort_by"], kwargs["order"]), ("user_id", order)
                )

    async def test_other_sort_columns_keep_the_default_order(self):
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session,
            caller_id=ME,
            status="blocked",
            sort_by="last_name",
            order="asc",
            limit=50,
            offset=0,
        )
        kwargs = self.users.list_users.await_args.kwargs
        self.assertEqual((kwargs["sort_by"], kwargs["order"]), ("blocked_at", "desc"))

        await self.service.list_accounts(
            self.session,
            caller_id=ME,
            sort_by="last_name",
            order="desc",
            limit=50,
            offset=0,
        )
        kwargs = self.users.list_users.await_args.kwargs
        self.assertEqual((kwargs["sort_by"], kwargs["order"]), (None, "asc"))

    async def test_no_status_filters_nothing(self):
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(self.session, caller_id=ME, limit=50, offset=0)

        kwargs = self.users.list_users.await_args.kwargs
        self.assertIsNone(kwargs["is_active"])
        self.assertIsNone(kwargs["is_blocked"])

    async def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            await self.service.list_accounts(
                self.session, caller_id=ME, status="banned", limit=50, offset=0
            )

    async def test_blocked_reason_search_is_passed_through(self):
        self.users.list_users.return_value = ([], 0)

        await self.service.list_accounts(
            self.session,
            caller_id=ME,
            search="noshow",
            search_blocked_reason=True,
            limit=50,
            offset=0,
        )

        self.assertIs(
            self.users.list_users.await_args.kwargs["search_blocked_reason"], True
        )

    # ---- sign-in methods --------------------------------------------------

    async def test_sign_in_methods_for_passwordless_only_user(self):
        """A user who has only ever used email codes has no user_identities
        row. The page must say so explicitly rather than render a blank block."""
        self.users.get_user_by_user_id.return_value = _user(TARGET)
        email = UserEmailsEntity(
            user_id=TARGET,
            email="a@example.com",
            otp_confirmed=True,
            is_primary=True,
        )
        email.last_login_at = None
        self.user_emails.list_by_user_id.return_value = [email]
        self.user_identities.list_by_user_id.return_value = []

        view = await self.service.get_sign_in_methods(self.session, TARGET)

        self.assertEqual(view.identities, [])
        self.assertEqual(len(view.emails), 1)
        self.assertEqual(view.emails[0].email, "a@example.com")

    async def test_sign_in_methods_carries_identities(self):
        self.users.get_user_by_user_id.return_value = _user(TARGET)
        self.user_emails.list_by_user_id.return_value = []
        identity = UserIdentitiesEntity(
            user_id=TARGET,
            subject_identifier="google-oauth2|1",
            email_claim="a@example.com",
        )
        identity.linked_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        identity.last_login_at = None
        self.user_identities.list_by_user_id.return_value = [identity]

        view = await self.service.get_sign_in_methods(self.session, TARGET)

        self.assertEqual(view.identities[0].subject_identifier, "google-oauth2|1")
        self.assertEqual(view.identities[0].email_claim, "a@example.com")

    async def test_sign_in_methods_unknown_user_raises(self):
        self.users.get_user_by_user_id.return_value = None

        with self.assertRaises(ValueError):
            await self.service.get_sign_in_methods(self.session, 999999)


if __name__ == "__main__":
    unittest.main()
