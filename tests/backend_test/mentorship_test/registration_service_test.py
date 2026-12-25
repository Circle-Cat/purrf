import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from backend.mentorship.registration_service import RegistrationService
from backend.dto.registration_create_dto import (
    RegistrationCreateDto,
    GlobalPreferencesDto,
    RoundPreferencesDto,
    ProfileSurveyCreateDto,
)
from backend.dto.registration_dto import (
    RegistrationDto,
    GlobalPreferencesDto as GlobalPreferencesResponseDto,
    RoundPreferencesDto as RoundPreferencesResponseDto,
)
from backend.dto.user_context_dto import UserContextDto
from backend.dto.preference_dto import (
    SpecificIndustryDto,
    SkillsetsDto,
)
from backend.entity.preference_entity import PreferenceEntity
from backend.entity.mentorship_round_entity import MentorshipRoundEntity
from backend.entity.mentorship_round_participants_entity import (
    MentorshipRoundParticipantsEntity,
)
from backend.common.mentorship_enums import (
    ApprovalStatus,
    ParticipantRole,
    TrainingStatus,
    TrainingCategory,
)
from backend.entity.training_entity import TrainingEntity
from backend.entity.users_entity import UsersEntity
from backend.common.exceptions import ConflictError


class TestRegistrationService(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mock_preference_repo = MagicMock()
        self.mock_preference_repo.get_preferences_by_user_id = AsyncMock()
        self.mock_preference_repo.upsert_preference = AsyncMock()

        self.mock_round_repo = MagicMock()
        self.mock_round_repo.get_by_round_id = AsyncMock()

        self.mock_participants_repo = MagicMock()
        self.mock_participants_repo.get_by_user_id_and_round_id = AsyncMock(
            return_value=None
        )
        self.mock_participants_repo.upsert_participant = AsyncMock()

        self.mock_logger = MagicMock()
        self.mock_session = AsyncMock()

        self.mock_participation_service = MagicMock()
        self.mock_participation_service.get_user_round_preferences = AsyncMock()

        self.mock_mapper = MagicMock()

        self.mock_onboarding_training_service = MagicMock()
        self.mock_onboarding_training_service.ensure_onboarding_training = AsyncMock()

        self.mock_application_repo = MagicMock()
        self.mock_application_repo.get_hired_activity_application = AsyncMock(
            return_value=MagicMock()
        )

        # The profile already holds a link that differs from any submitted
        # below, so a write-back that never happens cannot pass for one.
        self.profile_link = "https://www.linkedin.com/in/profile-link"
        self.user_row = UsersEntity(user_id=123, linkedin_link=self.profile_link)
        self.mock_users_repo = MagicMock()
        self.mock_users_repo.get_user_by_user_id = AsyncMock(return_value=self.user_row)
        self.mock_users_repo.upsert_users = AsyncMock(
            side_effect=lambda session, entity: entity
        )

        self.service = RegistrationService(
            logger=self.mock_logger,
            preferences_repository=self.mock_preference_repo,
            mentorship_round_repository=self.mock_round_repo,
            mentorship_round_participants_repository=self.mock_participants_repo,
            participation_service=self.mock_participation_service,
            mentorship_mapper=self.mock_mapper,
            onboarding_training_service=self.mock_onboarding_training_service,
            application_repository=self.mock_application_repo,
            users_repository=self.mock_users_repo,
        )

        self.sample_dto = RegistrationCreateDto(
            global_preferences=GlobalPreferencesDto(
                specific_industry=SpecificIndustryDto(swe=True, uiux=False),
                skillsets=SkillsetsDto(project_management=True, networking=False),
            ),
            round_preferences=RoundPreferencesDto(
                participant_role="mentee", max_partners=1
            ),
        )
        self.sample_registration_dto = RegistrationDto(
            is_registered=True,
            round_name="test round",
            global_preferences=GlobalPreferencesResponseDto(
                specific_industry=SpecificIndustryDto(swe=True, uiux=False),
                skillsets=SkillsetsDto(project_management=True, networking=False),
            ),
            round_preferences=RoundPreferencesResponseDto(
                participant_role="mentor",
                expected_partner_ids=[123],
                unexpected_partner_ids=[],
                max_partners=1,
                goal="I want to share project management skills",
            ),
        )

        self.user_id = 123
        self.user_context = UserContextDto(
            sub="auth0|123",
            primary_email="user@example.com",
            identity_type="external",
            user_id=self.user_id,
        )
        self.mock_round_id = 1

        self.fixed_now = datetime(2026, 4, 20, 0, 0, 0, tzinfo=timezone.utc)
        self.datetime_patcher = patch(
            "backend.mentorship.registration_service.datetime"
        )
        self.mock_dt = self.datetime_patcher.start()
        self.mock_dt.now.return_value = self.fixed_now

        # Both application deadlines have passed at fixed_now while the
        # onboarding deadline has not, and none is two days off another, so
        # a gate or a training deadline read off the wrong column fails.
        self.mentor_application_deadline = datetime(
            2026, 4, 15, 23, 59, 59, tzinfo=timezone.utc
        )
        self.mentee_application_deadline = datetime(
            2026, 4, 12, 23, 59, 59, tzinfo=timezone.utc
        )
        self.onboarding_deadline = datetime(
            2026, 4, 27, 23, 59, 59, tzinfo=timezone.utc
        )

    async def asyncTearDown(self):
        self.datetime_patcher.stop()

    def _round(self, **overrides) -> MentorshipRoundEntity:
        fields = dict(
            round_id=self.mock_round_id,
            name="test round",
            mentor_application_deadline_at=self.mentor_application_deadline,
            mentee_application_deadline_at=self.mentee_application_deadline,
            onboarding_deadline_at=self.onboarding_deadline,
        )
        fields.update(overrides)
        return MentorshipRoundEntity(**fields)

    async def test_update_preferences_new_user(self):
        """Test: When the user does not have existing preferences, create a new entity."""

        self.mock_preference_repo.get_preferences_by_user_id.return_value = None
        self.mock_preference_repo.upsert_preference.return_value = {"status": "success"}

        await self.service._update_skill_and_industry_preferences(
            session=self.mock_session, user_id=self.user_id, data=self.sample_dto
        )

        self.mock_preference_repo.get_preferences_by_user_id.assert_called_once_with(
            session=self.mock_session, user_id=self.user_id
        )
        _, kwargs = self.mock_preference_repo.upsert_preference.call_args
        upserted_entity = kwargs["entity"]

        self.assertIsInstance(upserted_entity, PreferenceEntity)
        self.assertEqual(upserted_entity.user_id, self.user_id)
        self.assertTrue(upserted_entity.project_management)
        self.assertEqual(
            upserted_entity.specific_industry,
            {"swe": True, "uiux": False, "ds": False, "pm": False},
        )

    async def test_update_preferences_existing_user(self):
        """Test: When the user already has preferences, update the existing entity."""
        existing_entity = PreferenceEntity(
            user_id=self.user_id, project_management=False
        )
        self.mock_preference_repo.get_preferences_by_user_id.return_value = (
            existing_entity
        )

        await self.service._update_skill_and_industry_preferences(
            session=self.mock_session, user_id=self.user_id, data=self.sample_dto
        )

        self.assertTrue(existing_entity.project_management)
        self.mock_preference_repo.upsert_preference.assert_called_once_with(
            session=self.mock_session, entity=existing_entity
        )

    async def test_update_preferences_clears_industry_if_none(self):
        """Test: When specific industry is None, the database field should be cleared."""
        self.sample_dto.global_preferences.specific_industry = None

        existing_entity = PreferenceEntity(
            user_id=self.user_id, specific_industry={"old": "data"}
        )
        self.mock_preference_repo.get_preferences_by_user_id.return_value = (
            existing_entity
        )

        await self.service._update_skill_and_industry_preferences(
            session=self.mock_session, user_id=self.user_id, data=self.sample_dto
        )

        self.assertIsNone(existing_entity.specific_industry)

    async def test_get_registration_info(self):
        """Test: Get registration info, containing global and round preferences,
        for a caller who names a role they were admitted into."""
        mock_entity = MagicMock(spec=PreferenceEntity)
        self.mock_preference_repo.get_preferences_by_user_id.return_value = mock_entity
        self.mock_mapper.map_to_global_preferences_dto.return_value = (
            self.sample_registration_dto.global_preferences
        )
        self.mock_participation_service.get_user_round_preferences.return_value = (
            self.sample_registration_dto.round_preferences,
            True,
        )
        mock_round = MagicMock()
        mock_round.name = "test_round"
        self.mock_round_repo.get_by_round_id.return_value = mock_round

        await self.service.get_registration_info(
            session=self.mock_session,
            user_context=self.user_context,
            round_id=self.mock_round_id,
            role=ParticipantRole.MENTOR,
        )

        # The named role is checked against the HIRED activity application
        # and, once cleared, passed straight through — never inferred.
        self.mock_application_repo.get_hired_activity_application.assert_awaited_once_with(
            session=self.mock_session,
            user_id=self.user_id,
            mentorship_role=ParticipantRole.MENTOR,
        )
        self.mock_participation_service.get_user_round_preferences.assert_awaited_once_with(
            session=self.mock_session,
            user_id=self.user_id,
            round_id=self.mock_round_id,
            participant_role=ParticipantRole.MENTOR,
        )
        self.mock_preference_repo.get_preferences_by_user_id.assert_awaited_once_with(
            session=self.mock_session, user_id=self.user_id
        )
        self.mock_mapper.map_to_global_preferences_dto.assert_called_once_with(
            preference_entity=mock_entity
        )

    async def test_get_registration_info_rejects_a_role_the_user_lacks(self):
        """A role named by the caller is checked, not trusted: no HIRED
        activity application in that role is a 403, mapped from
        PermissionError by the global handler."""
        mock_round = MagicMock()
        mock_round.name = "test_round"
        self.mock_round_repo.get_by_round_id.return_value = mock_round
        self.mock_application_repo.get_hired_activity_application.return_value = None

        with self.assertRaises(PermissionError):
            await self.service.get_registration_info(
                session=self.mock_session,
                user_context=self.user_context,
                round_id=self.mock_round_id,
                role=ParticipantRole.MENTOR,
            )

        self.mock_participation_service.get_user_round_preferences.assert_not_awaited()

    async def test_get_registration_info_without_a_role_skips_the_eligibility_check(
        self,
    ):
        """Omitting the role asks only "am I registered, and as what" — no
        eligibility check runs, and there may be nothing to prefill."""
        mock_round = MagicMock()
        mock_round.name = "test_round"
        self.mock_round_repo.get_by_round_id.return_value = mock_round
        self.mock_application_repo.get_hired_activity_application.return_value = None
        self.mock_preference_repo.get_preferences_by_user_id.return_value = None
        self.mock_participation_service.get_user_round_preferences.return_value = (
            None,
            False,
        )

        result = await self.service.get_registration_info(
            session=self.mock_session,
            user_context=self.user_context,
            round_id=self.mock_round_id,
        )

        self.assertIsNone(result.round_preferences)
        self.assertFalse(result.is_registered)
        self.mock_application_repo.get_hired_activity_application.assert_not_awaited()
        self.mock_participation_service.get_user_round_preferences.assert_awaited_once_with(
            session=self.mock_session,
            user_id=self.user_id,
            round_id=self.mock_round_id,
            participant_role=None,
        )

    async def test_update_user_round_preferences_existing(self):
        """Test: When the user already has participant record, update the existing entity"""
        existing_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id,
            round_id=self.mock_round_id,
            participant_role=ParticipantRole.MENTOR,
            goal="Old goal",
        )
        self.mock_participants_repo.get_by_user_id_and_round_id.return_value = (
            existing_entity
        )

        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR
        self.sample_dto.round_preferences.goal = "New goal"

        await self.service._update_user_round_preferences(
            session=self.mock_session,
            user_id=self.user_id,
            round_id=self.mock_round_id,
            data=self.sample_dto,
        )

        self.assertEqual(existing_entity.participant_role, ParticipantRole.MENTOR)
        self.assertEqual(existing_entity.goal, "New goal")

        self.mock_participants_repo.upsert_participant.assert_called_once_with(
            session=self.mock_session, entity=existing_entity
        )

    async def test_update_user_round_preferences_refuses_a_registration_that_left(
        self,
    ):
        """Someone withdrawn or rejected (blocked) cannot edit their way back in."""
        for status in (ApprovalStatus.WITHDRAWN, ApprovalStatus.REJECTED):
            with self.subTest(status=status):
                self.mock_participants_repo.upsert_participant.reset_mock()
                existing_entity = MentorshipRoundParticipantsEntity(
                    user_id=self.user_id,
                    round_id=self.mock_round_id,
                    participant_role=ParticipantRole.MENTOR,
                    approval_status=status,
                    goal="Old goal",
                )
                self.mock_participants_repo.get_by_user_id_and_round_id.return_value = (
                    existing_entity
                )
                self.sample_dto.round_preferences.participant_role = (
                    ParticipantRole.MENTOR
                )
                self.sample_dto.round_preferences.goal = "New goal"

                with self.assertRaises(ConflictError) as ctx:
                    await self.service._update_user_round_preferences(
                        session=self.mock_session,
                        user_id=self.user_id,
                        round_id=self.mock_round_id,
                        data=self.sample_dto,
                    )

                self.assertIn("left this round", str(ctx.exception))
                self.assertEqual(existing_entity.goal, "Old goal")
                self.mock_participants_repo.upsert_participant.assert_not_called()

    async def test_update_registration_info_success(self):
        """Test: Post registration info, containing updated global and round preferences."""
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR
        self.mock_round_repo.get_by_round_id.return_value = self._round()

        self.mock_mapper.map_to_global_preferences_dto.return_value = (
            self.sample_registration_dto.global_preferences
        )
        self.mock_mapper.map_to_round_preference_dto.return_value = (
            self.sample_registration_dto.round_preferences
        )

        global_entity = PreferenceEntity(user_id=self.user_id)
        participant_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id, round_id=self.mock_round_id
        )
        self.mock_onboarding_training_service.ensure_onboarding_training.return_value = TrainingEntity(
            user_id=self.user_id,
            category=TrainingCategory.MENTORSHIP_MENTOR_ONBOARDING,
            status=TrainingStatus.TO_DO,
            completed_timestamp=None,
            deadline=self.onboarding_deadline,
            link="https://mentor",
        )

        with patch.object(
            self.service,
            "_update_skill_and_industry_preferences",
            new_callable=AsyncMock,
        ) as mock_global_update:
            with patch.object(
                self.service, "_update_user_round_preferences", new_callable=AsyncMock
            ) as mock_round_update:
                mock_global_update.return_value = global_entity
                mock_round_update.return_value = participant_entity

                result = await self.service.update_registration_info(
                    session=self.mock_session,
                    user_context=self.user_context,
                    round_id=self.mock_round_id,
                    preferences_data=self.sample_dto,
                )

                self.assertEqual(
                    self.sample_dto.round_preferences.participant_role,
                    ParticipantRole.MENTOR,
                )

                self.mock_session.commit.assert_awaited_once()

                self.mock_mapper.map_to_global_preferences_dto.assert_called_once_with(
                    global_entity
                )
                self.mock_mapper.map_to_round_preference_dto.assert_called_once_with(
                    participant_entity
                )

                self.assertIsInstance(result, RegistrationDto)
                self.mock_onboarding_training_service.ensure_onboarding_training.assert_awaited_once()
                self.assertFalse(result.is_onboarding_training_completed)

    async def test_update_registration_info_training_already_completed(self):
        """Test: When the user already has a completed training, do not create a new one."""
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR
        self.mock_round_repo.get_by_round_id.return_value = self._round()

        self.mock_mapper.map_to_global_preferences_dto.return_value = (
            self.sample_registration_dto.global_preferences
        )
        self.mock_mapper.map_to_round_preference_dto.return_value = (
            self.sample_registration_dto.round_preferences
        )

        completed_training = TrainingEntity(
            user_id=self.user_id,
            category=TrainingCategory.MENTORSHIP_MENTOR_ONBOARDING,
            status=TrainingStatus.DONE,
        )
        self.mock_onboarding_training_service.ensure_onboarding_training.return_value = completed_training

        global_entity = PreferenceEntity(user_id=self.user_id)
        participant_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id, round_id=self.mock_round_id
        )

        with patch.object(
            self.service,
            "_update_skill_and_industry_preferences",
            new_callable=AsyncMock,
        ) as mock_global_update:
            with patch.object(
                self.service, "_update_user_round_preferences", new_callable=AsyncMock
            ) as mock_round_update:
                mock_global_update.return_value = global_entity
                mock_round_update.return_value = participant_entity

                result = await self.service.update_registration_info(
                    session=self.mock_session,
                    user_context=self.user_context,
                    round_id=self.mock_round_id,
                    preferences_data=self.sample_dto,
                )

                self.assertTrue(result.is_onboarding_training_completed)

    async def test_update_registration_info_round_not_found(self):
        """Test: When the registration round non-existent, stop registration."""
        self.mock_round_repo.get_by_round_id.return_value = None

        with self.assertRaisesRegex(ValueError, "not found"):
            await self.service.update_registration_info(
                self.mock_session, self.user_context, 999, self.sample_dto
            )

    async def test_registration_accepted_past_the_application_deadline(self):
        """Test: Registration stays open after the role's application
        deadline, for both roles, until the onboarding deadline."""
        self.mock_round_repo.get_by_round_id.return_value = self._round()

        for role in (ParticipantRole.MENTOR, ParticipantRole.MENTEE):
            with self.subTest(role=role):
                self.mock_session.commit.reset_mock()
                self.sample_dto.round_preferences.participant_role = role

                result = await self._register()

                self.assertIsInstance(result, RegistrationDto)
                self.mock_session.commit.assert_awaited_once()

    async def test_registration_rejected_past_the_onboarding_deadline(self):
        """Test: Registration is refused once the onboarding deadline has
        passed, for both roles, even while the application deadlines are
        still ahead."""
        self.mock_dt.now.return_value = datetime(
            2026, 4, 28, 0, 0, 0, tzinfo=timezone.utc
        )
        self.mock_round_repo.get_by_round_id.return_value = self._round(
            mentor_application_deadline_at=datetime(2026, 5, 10, tzinfo=timezone.utc),
            mentee_application_deadline_at=datetime(2026, 5, 12, tzinfo=timezone.utc),
        )

        for role in (ParticipantRole.MENTOR, ParticipantRole.MENTEE):
            with self.subTest(role=role):
                self.sample_dto.round_preferences.participant_role = role

                with self.assertRaisesRegex(
                    ValueError, r"April 27, 2026, at 4:59 PM \(America/Los_Angeles\)"
                ):
                    await self.service.update_registration_info(
                        self.mock_session,
                        self.user_context,
                        self.mock_round_id,
                        self.sample_dto,
                    )

        self.mock_session.commit.assert_not_awaited()
        self.mock_onboarding_training_service.ensure_onboarding_training.assert_not_awaited()

    async def test_registration_rejected_at_the_onboarding_deadline_itself(self):
        """Test: The deadline instant is already closed, for both roles."""
        self.mock_dt.now.return_value = self.onboarding_deadline
        self.mock_round_repo.get_by_round_id.return_value = self._round()

        for role in (ParticipantRole.MENTOR, ParticipantRole.MENTEE):
            with self.subTest(role=role):
                self.sample_dto.round_preferences.participant_role = role

                with self.assertRaisesRegex(
                    ValueError, r"April 27, 2026, at 4:59 PM \(America/Los_Angeles\)"
                ):
                    await self._register()

        self.mock_session.commit.assert_not_awaited()
        self.mock_onboarding_training_service.ensure_onboarding_training.assert_not_awaited()

    # Set as 11:59 PM Pacific on April 27; stored as the next UTC day.
    _LATE_DEADLINE = datetime(2026, 4, 28, 6, 59, 59, tzinfo=timezone.utc)

    async def _late_registration_message(self, user_timezone):
        self.user_row.timezone = user_timezone
        self.mock_dt.now.return_value = self._LATE_DEADLINE + timedelta(hours=3)
        self.mock_round_repo.get_by_round_id.return_value = self._round(
            onboarding_deadline_at=self._LATE_DEADLINE
        )
        with self.assertRaises(ValueError) as caught:
            await self._register()
        return str(caught.exception)

    async def test_a_late_registration_names_the_deadline_on_the_users_clock(self):
        """Test: The deadline is stated in the user's own timezone, as the
        dashboard banner and the emails state it."""
        self.assertEqual(
            await self._late_registration_message("Asia/Shanghai"),
            "Registration closed on April 28, 2026, at 2:59 PM (Asia/Shanghai).",
        )

    async def test_a_late_registration_falls_back_to_pacific_without_a_timezone(
        self,
    ):
        """Test: With no usable timezone on file, the deadline is stated in
        Pacific, the day it was set as -- not the next UTC day it is stored on."""
        for user_timezone in (None, "", "Mars/Olympus"):
            with self.subTest(user_timezone=user_timezone):
                self.assertEqual(
                    await self._late_registration_message(user_timezone),
                    "Registration closed on April 27, 2026, at 11:59 PM "
                    "(America/Los_Angeles).",
                )

    async def test_registration_accepted_one_microsecond_before_the_deadline(self):
        """Test: Still open one microsecond before the onboarding deadline."""
        self.mock_dt.now.return_value = self.onboarding_deadline - timedelta(
            microseconds=1
        )
        self.mock_round_repo.get_by_round_id.return_value = self._round()

        for role in (ParticipantRole.MENTOR, ParticipantRole.MENTEE):
            with self.subTest(role=role):
                self.mock_session.commit.reset_mock()
                self.sample_dto.round_preferences.participant_role = role

                result = await self._register()

                self.assertIsInstance(result, RegistrationDto)
                self.mock_session.commit.assert_awaited_once()

    async def test_update_registration_info_never_overwrites_the_submitted_role(self):
        """Test: The role persisted is the one submitted, not any role
        inferred server-side, as long as the user is admitted into it."""
        self.mock_round_repo.get_by_round_id.return_value = self._round()

        self.mock_mapper.map_to_global_preferences_dto.return_value = (
            self.sample_registration_dto.global_preferences
        )
        self.mock_mapper.map_to_round_preference_dto.return_value = (
            self.sample_registration_dto.round_preferences
        )

        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTEE

        global_entity = PreferenceEntity(user_id=self.user_id)
        participant_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id, round_id=self.mock_round_id
        )

        with patch.object(
            self.service,
            "_update_skill_and_industry_preferences",
            new_callable=AsyncMock,
        ) as mock_global_update:
            with patch.object(
                self.service, "_update_user_round_preferences", new_callable=AsyncMock
            ) as mock_round_update:
                mock_global_update.return_value = global_entity
                mock_round_update.return_value = participant_entity

                await self.service.update_registration_info(
                    session=self.mock_session,
                    user_context=self.user_context,
                    round_id=self.mock_round_id,
                    preferences_data=self.sample_dto,
                )

                self.assertEqual(
                    self.sample_dto.round_preferences.participant_role,
                    ParticipantRole.MENTEE,
                )

                called_data = mock_round_update.call_args[1]["data"]
                self.assertEqual(
                    called_data.round_preferences.participant_role,
                    ParticipantRole.MENTEE,
                )

                # The eligibility check has to be asked about the role that
                # was submitted. A hardcoded role here would let a
                # mentee-only user register as a mentor.
                self.mock_application_repo.get_hired_activity_application.assert_awaited_once_with(
                    session=self.mock_session,
                    user_id=self.user_id,
                    mentorship_role=ParticipantRole.MENTEE,
                )

                self.mock_session.commit.assert_awaited_once()

    async def test_update_rejects_a_role_the_user_was_not_admitted_into(self):
        """Test: A role the user holds no HIRED activity application for is
        rejected with PermissionError, and nothing is written."""
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        self.mock_application_repo.get_hired_activity_application.return_value = None
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR

        with self.assertRaises(PermissionError):
            await self.service.update_registration_info(
                session=self.mock_session,
                user_context=self.user_context,
                round_id=self.mock_round_id,
                preferences_data=self.sample_dto,
            )

        self.mock_session.commit.assert_not_awaited()

    async def test_update_rejects_a_role_that_disagrees_with_the_existing_row(self):
        """Test: A submitted role that disagrees with an existing registration
        row for this round is rejected with ConflictError, and the row is
        not overwritten."""
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        existing_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id,
            round_id=self.mock_round_id,
            participant_role=ParticipantRole.MENTEE,
        )
        self.mock_participants_repo.get_by_user_id_and_round_id.return_value = (
            existing_entity
        )
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR

        with self.assertRaises(ConflictError) as ctx:
            await self.service.update_registration_info(
                session=self.mock_session,
                user_context=self.user_context,
                round_id=self.mock_round_id,
                preferences_data=self.sample_dto,
            )

        self.assertIn("mentee", str(ctx.exception))
        self.mock_session.commit.assert_not_awaited()

    async def test_update_preferences_saves_profile_survey(self):
        """When profile_survey is provided, it should be serialized with exclude_none and saved."""
        self.sample_dto.global_preferences.profile_survey = ProfileSurveyCreateDto(
            career_transition="tech",
            region="us_west",
        )
        existing_entity = PreferenceEntity(user_id=self.user_id)
        self.mock_preference_repo.get_preferences_by_user_id.return_value = (
            existing_entity
        )

        await self.service._update_skill_and_industry_preferences(
            session=self.mock_session, user_id=self.user_id, data=self.sample_dto
        )

        self.assertEqual(
            existing_entity.profile_survey,
            {"career_transition": "tech", "region": "us_west"},
        )

    async def test_update_preferences_clears_profile_survey_if_none(self):
        """When profile_survey is None, the entity field should be set to None."""
        self.sample_dto.global_preferences.profile_survey = None
        existing_entity = PreferenceEntity(
            user_id=self.user_id,
            profile_survey={"career_transition": "old_value"},
        )
        self.mock_preference_repo.get_preferences_by_user_id.return_value = (
            existing_entity
        )

        await self.service._update_skill_and_industry_preferences(
            session=self.mock_session, user_id=self.user_id, data=self.sample_dto
        )

        self.assertIsNone(existing_entity.profile_survey)

    async def test_update_user_round_preferences_saves_current_stage_and_time_urgency(
        self,
    ):
        """current_stage and time_urgency from round preferences should be saved to entity."""
        existing_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id,
            round_id=self.mock_round_id,
            participant_role=ParticipantRole.MENTOR,
        )
        self.mock_participants_repo.get_by_user_id_and_round_id.return_value = (
            existing_entity
        )

        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR
        self.sample_dto.round_preferences.current_stage = "exploring"
        self.sample_dto.round_preferences.time_urgency = "high"

        await self.service._update_user_round_preferences(
            session=self.mock_session,
            user_id=self.user_id,
            round_id=self.mock_round_id,
            data=self.sample_dto,
        )

        self.assertEqual(existing_entity.current_stage, "exploring")
        self.assertEqual(existing_entity.time_urgency, "high")

    async def test_update_user_round_preferences_none_current_stage_and_time_urgency(
        self,
    ):
        """When current_stage and time_urgency are None, entity fields should be None."""
        existing_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id,
            round_id=self.mock_round_id,
            participant_role=ParticipantRole.MENTOR,
            current_stage="old_stage",
            time_urgency="old_urgency",
        )
        self.mock_participants_repo.get_by_user_id_and_round_id.return_value = (
            existing_entity
        )

        self.sample_dto.round_preferences.current_stage = None
        self.sample_dto.round_preferences.time_urgency = None

        await self.service._update_user_round_preferences(
            session=self.mock_session,
            user_id=self.user_id,
            round_id=self.mock_round_id,
            data=self.sample_dto,
        )

        self.assertIsNone(existing_entity.current_stage)
        self.assertIsNone(existing_entity.time_urgency)

    async def _register(self):
        """Invoke update_registration_info with the round/preferences mapper
        plumbing stubbed out, returning its RegistrationDto result."""
        global_entity = PreferenceEntity(user_id=self.user_id)
        participant_entity = MentorshipRoundParticipantsEntity(
            user_id=self.user_id, round_id=self.mock_round_id
        )
        self.mock_mapper.map_to_global_preferences_dto.return_value = (
            self.sample_registration_dto.global_preferences
        )
        self.mock_mapper.map_to_round_preference_dto.return_value = (
            self.sample_registration_dto.round_preferences
        )
        with patch.object(
            self.service,
            "_update_skill_and_industry_preferences",
            new_callable=AsyncMock,
        ) as mock_global_update:
            with patch.object(
                self.service, "_update_user_round_preferences", new_callable=AsyncMock
            ) as mock_round_update:
                mock_global_update.return_value = global_entity
                mock_round_update.return_value = participant_entity

                return await self.service.update_registration_info(
                    session=self.mock_session,
                    user_context=self.user_context,
                    round_id=self.mock_round_id,
                    preferences_data=self.sample_dto,
                )

    async def test_registration_stamps_the_onboarding_deadline_on_training(self):
        """Test: The deadline passed to ensure_onboarding_training is the
        round's onboarding deadline itself, for both roles."""
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        cases = (
            (ParticipantRole.MENTOR, TrainingCategory.MENTORSHIP_MENTOR_ONBOARDING),
            (ParticipantRole.MENTEE, TrainingCategory.MENTORSHIP_MENTEE_ONBOARDING),
        )

        for role, category in cases:
            with self.subTest(role=role):
                ensure = (
                    self.mock_onboarding_training_service.ensure_onboarding_training
                )
                ensure.reset_mock()
                ensure.return_value = TrainingEntity(
                    user_id=self.user_id,
                    category=category,
                    status=TrainingStatus.TO_DO,
                    completed_timestamp=None,
                    deadline=self.onboarding_deadline,
                    link="https://onboarding",
                )
                self.sample_dto.round_preferences.participant_role = role

                await self._register()

                ensure.assert_awaited_once_with(
                    session=self.mock_session,
                    user_id=self.user_id,
                    category=category,
                    deadline=self.onboarding_deadline,
                )

    async def test_registration_uses_the_mentee_category_for_a_mentee(self):
        """Test: A mentee's registration passes the mentee onboarding category,
        not the mentor one used elsewhere in this fixture's default role."""
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTEE
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        self.mock_onboarding_training_service.ensure_onboarding_training.return_value = TrainingEntity(
            user_id=self.user_id,
            category=TrainingCategory.MENTORSHIP_MENTEE_ONBOARDING,
            status=TrainingStatus.TO_DO,
            completed_timestamp=None,
            deadline=None,
            link="https://mentee",
        )

        await self._register()

        kwargs = self.mock_onboarding_training_service.ensure_onboarding_training.await_args.kwargs
        self.assertEqual(
            kwargs["category"], TrainingCategory.MENTORSHIP_MENTEE_ONBOARDING
        )

    async def test_registration_reports_completed_training(self):
        """Test: is_onboarding_training_completed reflects a DONE row returned
        by ensure_onboarding_training."""
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        self.mock_onboarding_training_service.ensure_onboarding_training.return_value = TrainingEntity(
            user_id=self.user_id,
            category=TrainingCategory.MENTORSHIP_MENTOR_ONBOARDING,
            status=TrainingStatus.DONE,
            completed_timestamp=datetime(2026, 4, 20, tzinfo=timezone.utc),
            deadline=self.onboarding_deadline,
            link="https://mentor",
        )

        result = await self._register()

        self.assertTrue(result.is_onboarding_training_completed)

    async def test_registration_reports_incomplete_training(self):
        """Test: is_onboarding_training_completed reflects a non-DONE row
        returned by ensure_onboarding_training."""
        self.sample_dto.round_preferences.participant_role = ParticipantRole.MENTOR
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        self.mock_onboarding_training_service.ensure_onboarding_training.return_value = TrainingEntity(
            user_id=self.user_id,
            category=TrainingCategory.MENTORSHIP_MENTOR_ONBOARDING,
            status=TrainingStatus.TO_DO,
            completed_timestamp=None,
            deadline=self.onboarding_deadline,
            link="https://mentor",
        )

        result = await self._register()

        self.assertFalse(result.is_onboarding_training_completed)

    def _linkedin_dto(self, share_linkedin, linkedin_link=None):
        return RegistrationCreateDto(
            global_preferences=GlobalPreferencesDto(skillsets=SkillsetsDto()),
            round_preferences=RoundPreferencesDto(
                participant_role="mentee",
                max_partners=1,
                share_linkedin=share_linkedin,
            ),
            linkedin_link=linkedin_link,
        )

    async def test_round_preferences_store_the_answer(self):
        for answer, link in (
            (True, "https://www.linkedin.com/in/ann"),
            (False, None),
            (None, None),
        ):
            with self.subTest(answer=answer):
                entity = MentorshipRoundParticipantsEntity(
                    user_id=self.user_id,
                    round_id=self.mock_round_id,
                    participant_role=ParticipantRole.MENTEE,
                    share_linkedin=not answer,
                )
                self.mock_participants_repo.get_by_user_id_and_round_id.return_value = (
                    entity
                )

                await self.service._update_user_round_preferences(
                    session=self.mock_session,
                    user_id=self.user_id,
                    round_id=self.mock_round_id,
                    data=self._linkedin_dto(answer, link),
                )

                self.assertIs(entity.share_linkedin, answer)

    async def test_sharing_saves_the_link_to_the_profile_before_commit(self):
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        self.sample_dto = self._linkedin_dto(
            True, "https://www.linkedin.com/in/new-link"
        )
        order = MagicMock()
        order.attach_mock(self.mock_users_repo.upsert_users, "upsert_users")
        order.attach_mock(self.mock_session.commit, "commit")

        result = await self._register()

        self.assertEqual(
            self.user_row.linkedin_link, "https://www.linkedin.com/in/new-link"
        )
        self.assertEqual(self.user_row.updated_timestamp, self.fixed_now)
        self.mock_users_repo.upsert_users.assert_awaited_once_with(
            session=self.mock_session, entity=self.user_row
        )
        self.assertEqual(
            [c[0] for c in order.mock_calls if c[0] in ("upsert_users", "commit")],
            ["upsert_users", "commit"],
        )
        self.assertEqual(result.linkedin_link, "https://www.linkedin.com/in/new-link")

    async def test_not_sharing_leaves_the_profile_alone(self):
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        for answer in (False, None):
            with self.subTest(answer=answer):
                self.mock_users_repo.upsert_users.reset_mock()
                self.sample_dto = self._linkedin_dto(
                    answer, "https://www.linkedin.com/in/not-saved"
                )

                result = await self._register()

                self.mock_users_repo.upsert_users.assert_not_awaited()
                self.assertEqual(self.user_row.linkedin_link, self.profile_link)
                self.assertEqual(result.linkedin_link, self.profile_link)

    async def test_registration_info_carries_the_profile_link(self):
        self.mock_round_repo.get_by_round_id.return_value = self._round()
        self.mock_preference_repo.get_preferences_by_user_id.return_value = None
        self.mock_participation_service.get_user_round_preferences.return_value = (
            None,
            False,
        )

        result = await self.service.get_registration_info(
            session=self.mock_session,
            user_context=self.user_context,
            round_id=self.mock_round_id,
        )

        self.assertEqual(result.linkedin_link, self.profile_link)
        self.mock_users_repo.get_user_by_user_id.assert_awaited_once_with(
            session=self.mock_session, user_id=self.user_id
        )


if __name__ == "__main__":
    unittest.main()
