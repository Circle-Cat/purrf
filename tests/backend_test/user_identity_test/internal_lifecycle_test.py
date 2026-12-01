import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from backend.common.permissions import INTERNAL_EMPLOYEE_PERMISSIONS
from backend.user_identity.internal_lifecycle import absorb_internal_identity

_USER_ID = 7
_EMAIL = "ada@circlecat.org"


class TestAbsorbInternalIdentity(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.session = AsyncMock()
        self.permissions_repo = AsyncMock()
        self.permissions_repo.get_active_permission_names.return_value = [
            str(p) for p in INTERNAL_EMPLOYEE_PERMISSIONS
        ]
        self.emails_repo = AsyncMock()
        self.emails_repo.get_by_user_and_email.return_value = None
        self.users_repo = AsyncMock()
        self.onboarding = AsyncMock()
        self.logger = MagicMock()

    async def _absorb(self):
        await absorb_internal_identity(
            self.session,
            _USER_ID,
            _EMAIL,
            user_permissions_repository=self.permissions_repo,
            user_emails_repository=self.emails_repo,
            users_repository=self.users_repo,
            internal_onboarding_training_service=self.onboarding,
            logger=self.logger,
        )

    async def test_becoming_internal_assigns_the_employment_onboarding_training(self):
        """The third thing this moment means, alongside the flag and the
        permission bundle."""
        await self._absorb()

        self.onboarding.ensure_for_internal.assert_awaited_once_with(
            session=self.session, user_id=_USER_ID, email=_EMAIL
        )

    async def test_still_flags_the_user_internal(self):
        await self._absorb()

        self.users_repo.set_internal.assert_awaited_once_with(self.session, _USER_ID)

    async def test_does_not_commit(self):
        await self._absorb()

        self.session.commit.assert_not_awaited()

    def _confirmed_row(self):
        row = SimpleNamespace(
            email_id=42, email=_EMAIL, otp_confirmed=True, is_primary=False
        )
        self.emails_repo.get_by_user_and_email.return_value = row
        return row

    async def test_promotes_over_a_personal_primary(self):
        self._confirmed_row()
        self.emails_repo.get_primary.return_value = SimpleNamespace(
            email="ada@gmail.com"
        )

        await self._absorb()

        self.emails_repo.set_primary.assert_awaited_once_with(
            self.session, _USER_ID, 42
        )

    async def test_promotes_when_there_is_no_primary(self):
        self._confirmed_row()
        self.emails_repo.get_primary.return_value = None

        await self._absorb()

        self.emails_repo.set_primary.assert_awaited_once_with(
            self.session, _USER_ID, 42
        )

    async def test_a_second_company_address_does_not_take_over_the_primary(self):
        """The primary names the person's ldap; a Workspace admin address
        confirmed later must not replace their own."""
        self._confirmed_row()
        self.emails_repo.get_primary.return_value = SimpleNamespace(
            email="ada.lovelace@circlecat.org"
        )

        await self._absorb()

        self.emails_repo.set_primary.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
