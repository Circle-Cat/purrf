import unittest
from unittest.mock import AsyncMock, MagicMock
from datetime import date, datetime

from backend.common.constants import ProfileField
from backend.common.mentorship_enums import CommunicationMethod
from backend.dto.profile_dto import ProfileDto
from backend.dto.users_dto import UsersDto
from backend.dto.user_context_dto import UserContextDto
from backend.profile.profile_service import ProfileService
from backend.dto.profile_create_dto import (
    UsersRequestDto,
    WorkHistoryRequestDto,
    EducationRequestDto,
    ProfileCreateDto,
)


class TestProfileService(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.query_service = AsyncMock()
        self.command_service = AsyncMock()
        self.users_repository = AsyncMock()
        self.session = AsyncMock()

        self.service = ProfileService(
            query_service=self.query_service,
            command_service=self.command_service,
            users_repository=self.users_repository,
        )

        self.user_context = UserContextDto(
            sub="user_sub",
            primary_email="user@example.com",
            identity_type="external",
            user_id=1,
        )

        self.user_dto = UsersDto(
            id=1,
            first_name="Alice",
            last_name="Smith",
            preferred_name="Ally",
            timezone="America/Los_Angeles",
            communication_method=CommunicationMethod.EMAIL,
            timezone_updated_at=datetime.now(),
            updated_timestamp=datetime.now(),
            primary_email="alice@example.com",
            linkedin_link=None,
        )

        self.profile_dto = ProfileDto(
            id=1, user=self.user_dto, training=[], work_history=[], education=[]
        )

    async def test_get_profile_no_fields_returns_user_only(self):
        """Omitting fields should include none of the optional sections."""
        self.query_service.get_profile.return_value = self.profile_dto

        profile = await self.service.get_profile(
            session=self.session, user_context=self.user_context
        )

        self.query_service.get_profile.assert_awaited_once_with(
            session=self.session,
            user_context=self.user_context,
            include_training=False,
            include_work_history=False,
            include_education=False,
        )
        self.assertEqual(profile, self.profile_dto)
        self.users_repository.get_user_by_user_id.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_get_profile_with_fields(self):
        """Test requesting an existing profile with only specific fields."""
        self.query_service.get_profile.return_value = self.profile_dto

        profile = await self.service.get_profile(
            session=self.session,
            user_context=self.user_context,
            fields={ProfileField.TRAINING, ProfileField.WORK_HISTORY},
        )

        self.query_service.get_profile.assert_awaited_once_with(
            session=self.session,
            user_context=self.user_context,
            include_training=True,
            include_work_history=True,
            include_education=False,
        )
        self.assertEqual(profile, self.profile_dto)
        self.users_repository.get_user_by_user_id.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_update_profile_all_fields_success(self):
        """Tests a full update where all profile sections are provided and all command methods are called."""
        mock_user_entity = MagicMock()
        mock_user_entity.user_id = 1
        self.users_repository.get_user_by_user_id.return_value = mock_user_entity
        self.query_service.get_profile.return_value = self.profile_dto

        update_dto = ProfileCreateDto(
            user=UsersRequestDto(
                first_name="New",
                last_name="Name",
                timezone="America/Los_Angeles",
                communication_method=CommunicationMethod.EMAIL,
            ),
            education=[
                EducationRequestDto(
                    degree="Bachelor",
                    school="State University",
                    field_of_study="Physics",
                    start_date=date(2016, 9, 1),
                    end_date=date(2020, 6, 1),
                )
            ],
            work_history=[
                WorkHistoryRequestDto(
                    title="Engineer",
                    company_or_organization="Acme",
                    start_date=date(2020, 7, 1),
                    is_current_job=True,
                )
            ],
        )

        result = await self.service.update_profile(
            session=self.session,
            user_context=self.user_context,
            profile=update_dto,
        )

        self.users_repository.get_user_by_user_id.assert_awaited_once_with(
            session=self.session, user_id=self.user_context.user_id
        )

        self.command_service.update_users.assert_awaited_once_with(
            session=self.session,
            latest_profile=update_dto,
            users=mock_user_entity,
        )
        self.command_service.update_education.assert_awaited_once_with(
            session=self.session,
            latest_profile=update_dto,
            user_id=1,
        )
        self.command_service.update_work_history.assert_awaited_once_with(
            session=self.session,
            latest_profile=update_dto,
            user_id=1,
        )

        self.session.commit.assert_awaited_once()
        self.query_service.get_profile.assert_awaited_once_with(
            session=self.session,
            user_context=self.user_context,
            include_training=True,
            include_work_history=True,
            include_education=True,
        )
        self.assertEqual(result, self.profile_dto)

    async def test_update_profile_partial_update_only_user(self):
        """Tests a partial update where only user information is updated."""
        mock_user_entity = MagicMock()
        mock_user_entity.user_id = 1
        self.users_repository.get_user_by_user_id.return_value = mock_user_entity
        self.query_service.get_profile.return_value = self.profile_dto

        update_dto = ProfileCreateDto(
            user=UsersRequestDto(
                first_name="Only",
                last_name="User",
                timezone="America/Los_Angeles",
                communication_method=CommunicationMethod.EMAIL,
            )
        )

        await self.service.update_profile(
            session=self.session,
            user_context=self.user_context,
            profile=update_dto,
        )

        self.users_repository.get_user_by_user_id.assert_awaited_once()
        self.query_service.get_profile.assert_awaited_once_with(
            session=self.session,
            user_context=self.user_context,
            include_training=True,
            include_work_history=True,
            include_education=True,
        )
        self.command_service.update_users.assert_awaited_once()
        self.command_service.update_education.assert_not_awaited()
        self.command_service.update_work_history.assert_not_awaited()
        self.session.commit.assert_awaited_once()

    async def test_update_profile_empty_dto_skips_commands(self):
        """Tests an empty update where no command methods are called but the transaction is committed."""
        mock_user_entity = MagicMock()
        self.users_repository.get_user_by_user_id.return_value = mock_user_entity
        self.query_service.get_profile.return_value = self.profile_dto

        update_dto = ProfileCreateDto()

        result = await self.service.update_profile(
            session=self.session,
            user_context=self.user_context,
            profile=update_dto,
        )

        self.command_service.update_users.assert_not_awaited()
        self.command_service.update_education.assert_not_awaited()
        self.command_service.update_work_history.assert_not_awaited()

        self.session.commit.assert_awaited_once()
        self.users_repository.get_user_by_user_id.assert_awaited_once()
        self.query_service.get_profile.assert_awaited_once_with(
            session=self.session,
            user_context=self.user_context,
            include_training=True,
            include_work_history=True,
            include_education=True,
        )

        self.assertEqual(result, self.profile_dto)

    async def test_update_profile_empty_lists_clear_sections(self):
        """A section present but empty is a deletion, and must reach the command service."""
        mock_user_entity = MagicMock()
        mock_user_entity.user_id = 1
        self.users_repository.get_user_by_user_id.return_value = mock_user_entity
        self.query_service.get_profile.return_value = self.profile_dto

        update_dto = ProfileCreateDto(education=[], work_history=[])

        await self.service.update_profile(
            session=self.session,
            user_context=self.user_context,
            profile=update_dto,
        )

        self.command_service.update_education.assert_awaited_once_with(
            session=self.session,
            latest_profile=update_dto,
            user_id=1,
        )
        self.command_service.update_work_history.assert_awaited_once_with(
            session=self.session,
            latest_profile=update_dto,
            user_id=1,
        )
        self.command_service.update_users.assert_not_awaited()
        self.session.commit.assert_awaited_once()


class TestProfileServiceGitHub(unittest.IsolatedAsyncioTestCase):
    """The GitHub profile URL: stored as the numeric id, shown as a URL."""

    async def asyncSetUp(self):
        self.query_service = AsyncMock()
        self.command_service = AsyncMock()
        self.users_repository = AsyncMock()
        self.users_repository.get_user_by_github_user_id.return_value = None
        self.github = AsyncMock()
        self.github.resolve_profile_url.return_value = 4242
        self.github.profile_url.return_value = "https://github.com/octo-alice"
        self.session = AsyncMock()
        self.service = ProfileService(
            query_service=self.query_service,
            command_service=self.command_service,
            users_repository=self.users_repository,
            github_identity_service=self.github,
        )
        self.user_context = UserContextDto(
            sub="s", primary_email="a@b.org", identity_type="external", user_id=1
        )
        self.entity = MagicMock(user_id=1, github_user_id=None)
        self.users_repository.get_user_by_user_id.return_value = self.entity
        self.query_service.get_profile.return_value = ProfileDto(
            id=1,
            user=UsersDto(
                id=1,
                first_name="Alice",
                last_name="Li",
                timezone="UTC",
                communication_method=CommunicationMethod.EMAIL,
                timezone_updated_at=datetime.now(),
                updated_timestamp=datetime.now(),
                primary_email="alice@circlecat.org",
                github_user_id=4242,
            ),
        )

    def _update(self, **user_fields):
        return ProfileCreateDto(
            user=UsersRequestDto(
                first_name="Alice",
                last_name="Li",
                timezone="UTC",
                communication_method=CommunicationMethod.EMAIL,
                **user_fields,
            )
        )

    async def test_get_profile_fills_in_the_url_from_the_id(self):
        profile = await self.service.get_profile(self.session, self.user_context)

        self.assertEqual(profile.user.github_url, "https://github.com/octo-alice")
        self.github.profile_url.assert_awaited_once_with(4242)

    async def test_update_stores_the_id_behind_the_url(self):
        profile = await self.service.update_profile(
            self.session,
            self.user_context,
            self._update(github_url="github.com/octo-alice"),
        )

        self.github.resolve_profile_url.assert_awaited_once_with(
            "github.com/octo-alice"
        )
        self.assertEqual(self.entity.github_user_id, 4242)
        self.session.commit.assert_awaited_once()
        self.assertEqual(profile.user.github_url, "https://github.com/octo-alice")

    async def test_update_without_the_field_leaves_the_account_alone(self):
        self.entity.github_user_id = 42

        await self.service.update_profile(
            self.session, self.user_context, self._update()
        )

        self.github.resolve_profile_url.assert_not_awaited()
        self.assertEqual(self.entity.github_user_id, 42)

    async def test_update_with_an_empty_url_releases_the_account(self):
        self.entity.github_user_id = 42

        await self.service.update_profile(
            self.session, self.user_context, self._update(github_url="")
        )

        self.assertIsNone(self.entity.github_user_id)
        self.github.resolve_profile_url.assert_not_awaited()

    async def test_update_refuses_an_account_someone_else_holds(self):
        self.users_repository.get_user_by_github_user_id.return_value = MagicMock(
            user_id=2
        )

        with self.assertRaisesRegex(ValueError, "already linked"):
            await self.service.update_profile(
                self.session, self.user_context, self._update(github_url="github.com/x")
            )

        self.assertIsNone(self.entity.github_user_id)
        self.session.commit.assert_not_awaited()

    async def test_update_keeps_an_account_the_user_already_holds(self):
        self.users_repository.get_user_by_github_user_id.return_value = self.entity

        await self.service.update_profile(
            self.session,
            self.user_context,
            self._update(github_url="github.com/octo-alice"),
        )

        self.assertEqual(self.entity.github_user_id, 4242)

    async def test_update_passes_on_a_bad_url(self):
        self.github.resolve_profile_url.side_effect = ValueError("Enter your GitHub")

        with self.assertRaises(ValueError):
            await self.service.update_profile(
                self.session, self.user_context, self._update(github_url="gitlab.com/x")
            )

        self.session.commit.assert_not_awaited()


class TestProfileServiceIntern(unittest.IsolatedAsyncioTestCase):
    """isIntern: read off the profile's primary address, only on request."""

    async def asyncSetUp(self):
        self.query_service = AsyncMock()
        self.session = AsyncMock()
        self.interns = MagicMock()
        self.interns.is_intern_address.return_value = True
        self.service = ProfileService(
            query_service=self.query_service,
            command_service=AsyncMock(),
            users_repository=AsyncMock(),
            internal_onboarding_training_service=self.interns,
        )
        # The session's address differs from the profile's primary, so a
        # lookup on the wrong one shows up in the assertion.
        self.user_context = UserContextDto(
            sub="s",
            primary_email="session.addr@example.com",
            identity_type="internal",
            user_id=7,
        )
        self.query_service.get_profile.return_value = ProfileDto(
            id=7,
            user=UsersDto(
                id=7,
                first_name="Kit",
                last_name="Example",
                timezone="UTC",
                communication_method=CommunicationMethod.EMAIL,
                timezone_updated_at=datetime.now(),
                updated_timestamp=datetime.now(),
                primary_email="kit.example@u.circlecat.org",
            ),
        )

    async def test_requested_reads_the_primary_address(self):
        profile = await self.service.get_profile(
            self.session, self.user_context, fields={ProfileField.IS_INTERN}
        )

        self.assertTrue(profile.is_intern)
        self.interns.is_intern_address.assert_called_once_with(
            "kit.example@u.circlecat.org"
        )

    async def test_not_an_intern_reads_false(self):
        self.interns.is_intern_address.return_value = False

        profile = await self.service.get_profile(
            self.session, self.user_context, fields={ProfileField.IS_INTERN}
        )

        self.assertIs(profile.is_intern, False)

    async def test_not_requested_is_left_out(self):
        profile = await self.service.get_profile(
            self.session, self.user_context, fields={ProfileField.TRAINING}
        )

        self.assertIsNone(profile.is_intern)
        self.interns.is_intern_address.assert_not_called()


if __name__ == "__main__":
    unittest.main()
