from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from backend.dto.user_context_dto import UserContextDto
from backend.dto.registration_create_dto import RegistrationCreateDto
from backend.dto.preference_dto import SpecificIndustryDto, SkillsetsDto
from backend.dto.registration_dto import GlobalPreferencesDto, RegistrationDto
from backend.entity.preference_entity import PreferenceEntity
from backend.entity.users_entity import UsersEntity
from backend.entity.mentorship_round_participants_entity import (
    MentorshipRoundParticipantsEntity,
)
from backend.common.mentorship_enums import (
    ApprovalStatus,
    ParticipantRole,
    TrainingCategory,
    TrainingStatus,
)
from backend.common.exceptions import ConflictError
from backend.mentorship.deadline_text import format_deadline, reader_zone


class RegistrationService:
    """
    Service to handle user preferences related to skills and industry.

    This service is responsible for fetching, updating, and creating user preferences
    for skills, specific industries, and related information. It also stamps the
    onboarding training deadline on first round registration; the training record
    itself is normally already assigned at admission, and this service only
    creates one as a legacy fallback for users admitted before that assignment
    existed.
    """

    def __init__(
        self,
        logger,
        preferences_repository,
        mentorship_round_repository,
        mentorship_round_participants_repository,
        participation_service,
        mentorship_mapper,
        onboarding_training_service,
        application_repository,
        users_repository,
    ):
        """
        Initialize the RegistrationService with its dependencies.

        Args:
            logger: The logger for logging events during the process.
            preferences_repository: The repository responsible for handling preference data.
            mentorship_round_repository: The repository responsible for handling mentorship round data.
            mentorship_round_participants_repository: The repository responsible for handling mentorship
                                                    round participants data.
            participation_service: Service responsible for retrieving participation data.
            mentorship_mapper (MentorshipMapper):
                The mapper for converting mentorship rounds and entities to DTOs.
            onboarding_training_service (OnboardingTrainingService): Owns the
                create-or-stamp rule for onboarding training. Registration is
                the moment a deadline first becomes known, so it passes one;
                admission passes none.
            application_repository: The repository responsible for looking up recruiting
                                    activity applications. Round registration validates
                                    the submitted participant role against the user's
                                    approved (HIRED) activity application in that role,
                                    which gates registration.
            users_repository (UsersRepository): Reads the user's profile
                LinkedIn link to prefill the form, and saves the link shared
                at registration back to it.
        """
        self.logger = logger
        self.preferences_repo = preferences_repository
        self.mentorship_round_repo = mentorship_round_repository
        self.participants_repo = mentorship_round_participants_repository
        self.participation_service = participation_service
        self.mentorship_mapper = mentorship_mapper
        self.onboarding_training_service = onboarding_training_service
        self.application_repo = application_repository
        self.users_repo = users_repository

    async def update_registration_info(
        self,
        session: AsyncSession,
        user_context: UserContextDto,
        round_id: int,
        preferences_data: RegistrationCreateDto,
    ) -> RegistrationDto:
        """
        Updates or create a new registration information for current user.

        This method:
        1. Validates the existence of the mentorship round.
        2. Validates the submitted participant role: rejects one the user was
            never admitted into, and one that disagrees with an existing
            registration row for this round.
        3. Checks if the round's onboarding deadline has passed. If the round is still open, updates both
            global and round-specific preferences for user.
        4. Stamps the onboarding training deadline on first registration, via
            `OnboardingTrainingService.ensure_onboarding_training`.
        5. Commits the changes to the database.

        Args:
            session (AsyncSession): Active SQLAlchemy async session.
            user_context (UserContextDto): Authenticated user context.
            round_id (int): The ID of the mentorship round.
            preferences_data (RegistrationCreateDto): The DTO containing the user's new preferences data.

        Returns:
            RegistrationDto: The DTO containing updated registration information.
        """
        round_entity = await self.mentorship_round_repo.get_by_round_id(
            session=session, round_id=round_id
        )
        if not round_entity:
            self.logger.error(
                "[RegistrationService] user tried to register a non-existent mentorship round %s.",
                round_id,
            )
            raise ValueError(f"Mentorship round {round_id} not found.")

        # The role comes from the entry point the user opened. Validate it;
        # never substitute one. Which role a round is registered under is
        # the user's choice, and once a registration exists that choice is
        # settled for the round.
        participant_role = preferences_data.round_preferences.participant_role
        await self._assert_admitted_as(
            session=session, user_id=user_context.user_id, role=participant_role
        )
        existing = await self.participants_repo.get_by_user_id_and_round_id(
            session=session, user_id=user_context.user_id, round_id=round_id
        )
        if (
            existing
            and existing.participant_role
            and existing.participant_role != participant_role
        ):
            self.logger.warning(
                "[RegistrationService] user %s submitted role %s for round %s, "
                "already registered as %s.",
                user_context.user_id,
                participant_role,
                round_id,
                existing.participant_role,
            )
            raise ConflictError(
                "You are already registered for this round as a "
                f"{existing.participant_role.value}."
            )

        # Registration closes with onboarding, for both roles. The
        # application deadlines belong to recruiting and do not gate it.
        # Closed from the deadline itself on, as in
        # get_open_registration_round.
        registration_deadline = round_entity.onboarding_deadline_at
        register_time = datetime.now(timezone.utc)

        if register_time >= registration_deadline:
            self.logger.error(
                "[RegistrationService] registration failed for round %s. Current time %s is past deadline %s.",
                round_id,
                register_time,
                registration_deadline,
            )
            # On the reader's clock, as the banner and the emails state it.
            user = await self.users_repo.get_user_by_user_id(
                session=session, user_id=user_context.user_id
            )
            zone = reader_zone(user.timezone if user else None)
            raise ValueError(
                "Registration closed on "
                f"{format_deadline(registration_deadline, zone)}."
            )

        global_pref = await self._update_skill_and_industry_preferences(
            session=session, user_id=user_context.user_id, data=preferences_data
        )
        round_pref = await self._update_user_round_preferences(
            session=session,
            user_id=user_context.user_id,
            round_id=round_id,
            data=preferences_data,
        )
        user = await self._save_shared_linkedin_link(
            session=session, user_id=user_context.user_id, data=preferences_data
        )

        category = (
            TrainingCategory.MENTORSHIP_MENTOR_ONBOARDING
            if participant_role == ParticipantRole.MENTOR
            else TrainingCategory.MENTORSHIP_MENTEE_ONBOARDING
        )
        # The row normally already exists, assigned when the user was admitted
        # to their mentor/mentee posting, and carries no deadline until now.
        # Passing one here stamps it on first registration; a row that already
        # has a deadline keeps it, so later rounds never recompute it. Users
        # admitted before training was assigned at admission have no row at
        # all and get one created here, deadline included.
        onboarding_training = (
            await self.onboarding_training_service.ensure_onboarding_training(
                session=session,
                user_id=user_context.user_id,
                category=category,
                deadline=registration_deadline,
            )
        )

        await session.commit()

        return RegistrationDto(
            global_preferences=self.mentorship_mapper.map_to_global_preferences_dto(
                global_pref
            ),
            round_preferences=self.mentorship_mapper.map_to_round_preference_dto(
                round_pref
            ),
            round_name=round_entity.name,
            is_registered=True,
            is_onboarding_training_completed=onboarding_training.status
            == TrainingStatus.DONE,
            linkedin_link=user.linkedin_link if user else None,
        )

    async def _update_skill_and_industry_preferences(
        self, session: AsyncSession, user_id: int, data: RegistrationCreateDto
    ) -> PreferenceEntity:
        """
        Updates or creates a new user preference record based on the provided data.

        This method will either update the existing user preference record or create a new one
        if none is found. It will map the skillset and industry preferences from the provided
        data, and upsert them into the preferences repository.

        Args:
            session (AsyncSession): The SQLAlchemy session for handling database operations.
            user_id (int): The ID of the user whose preferences are being updated.
            data (RegistrationCreateDto): The DTO containing the user's new preferences data.

        Returns:
            PreferenceEntity: The result of the upsert operation.
        """

        preferences_entity = await self.preferences_repo.get_preferences_by_user_id(
            session=session, user_id=user_id
        )

        if not preferences_entity:
            self.logger.info(
                "[RegistrationService] no existing preferences found for user_id: %s. Initializing new record.",
                user_id,
            )
            preferences_entity = PreferenceEntity(user_id=user_id)
        else:
            self.logger.debug(
                "[RegistrationService] existing preferences found for user_id: %s. Updating existing record.",
                user_id,
            )

        global_pref = data.global_preferences

        self.logger.debug(
            "[RegistrationService] mapping skillsets for user_id: %s", user_id
        )
        skill_data = global_pref.skillsets.model_dump()
        for field_name, value in skill_data.items():
            if hasattr(preferences_entity, field_name):
                setattr(preferences_entity, field_name, value)

        if global_pref.specific_industry:
            self.logger.debug(
                "[RegistrationService] updating specific industry JSONB for user_id: %s",
                user_id,
            )
            preferences_entity.specific_industry = (
                global_pref.specific_industry.model_dump()
            )
        else:
            self.logger.debug(
                "[RegistrationService] no specific industry provided; clearing field for user_id: %s",
                user_id,
            )
            preferences_entity.specific_industry = None

        preferences_entity.profile_survey = (
            global_pref.profile_survey.model_dump(exclude_none=True)
            if global_pref.profile_survey
            else None
        )

        result = await self.preferences_repo.upsert_preference(
            session=session, entity=preferences_entity
        )

        self.logger.info(
            "[RegistrationService] successfully upserted preferences for user_id: %s",
            user_id,
        )
        return result

    async def _update_user_round_preferences(
        self,
        session: AsyncSession,
        user_id: int,
        round_id: int,
        data: RegistrationCreateDto,
    ) -> MentorshipRoundParticipantsEntity:
        """
        Updates or creates a new user round preference record based on the provided data.

        This method will either update the existing user round preference record or create a new one
        if none is found. It will map round preferences from the provided data,
        and upsert them into the participants repository.

        Args:
            session (AsyncSession): The SQLAlchemy session for handling database operations.
            user_id (int): The ID of the user whose round preferences are being updated.
            round_id (int): The ID of the mentorship round.
            data (RegistrationCreateDto): The DTO containing the user's new round preferences data.

        Returns:
            MentorshipRoundParticipantsEntity: The result of the upsert operation.

        Raises:
            ConflictError: The user has left this round (withdrawn or rejected).
        """
        entity = await self.participants_repo.get_by_user_id_and_round_id(
            session=session, user_id=user_id, round_id=round_id
        )

        if entity is not None and entity.approval_status in (
            ApprovalStatus.WITHDRAWN,
            ApprovalStatus.REJECTED,
        ):
            raise ConflictError(
                "You have left this round, so your registration for it can no "
                "longer be changed."
            )

        if not entity:
            entity = MentorshipRoundParticipantsEntity(
                user_id=user_id,
                round_id=round_id,
                approval_status=ApprovalStatus.SIGNED_UP,
            )

        round_pref = data.round_preferences
        entity.participant_role = round_pref.participant_role
        entity.max_partners = round_pref.max_partners
        entity.expected_partner_user_id = round_pref.expected_partner_ids or []
        entity.unexpected_partner_user_id = round_pref.unexpected_partner_ids or []
        entity.goal = round_pref.goal or ""
        entity.current_stage = round_pref.current_stage
        entity.time_urgency = round_pref.time_urgency
        entity.share_linkedin = round_pref.share_linkedin

        result = await self.participants_repo.upsert_participant(
            session=session, entity=entity
        )

        self.logger.info(
            "[RegistrationService] successfully saved round preferences for user_id: %s, round_id: %s",
            user_id,
            round_id,
        )

        return result

    async def _save_shared_linkedin_link(
        self, session: AsyncSession, user_id: int, data: RegistrationCreateDto
    ) -> UsersEntity | None:
        """
        Saves the LinkedIn link shared at registration to the user's profile.

        The profile is left untouched unless the user chose to share; the
        DTO has already required a linkedin.com link in that case.

        Args:
            session (AsyncSession): Active SQLAlchemy async session.
            user_id (int): The ID of the registering user.
            data (RegistrationCreateDto): The submitted registration.

        Returns:
            UsersEntity | None: The user row, or None if it does not exist.
        """
        user = await self.users_repo.get_user_by_user_id(
            session=session, user_id=user_id
        )
        if user is None or not data.round_preferences.share_linkedin:
            return user

        if user.linkedin_link != data.linkedin_link:
            user.linkedin_link = data.linkedin_link
            user.updated_timestamp = datetime.now(timezone.utc)
            user = await self.users_repo.upsert_users(session=session, entity=user)
            self.logger.info(
                "[RegistrationService] saved shared LinkedIn link to profile for user_id: %s",
                user_id,
            )
        return user

    async def get_registration_info(
        self,
        session: AsyncSession,
        user_context: UserContextDto,
        round_id: int,
        role: ParticipantRole | None = None,
    ) -> RegistrationDto:
        """
        Consolidates global and round preferences into a comprehensive registration DTO.

        This method:
        1. Validates the existence of the mentorship round.
        2. Gates a supplied role on the user's admissions, before any
            preference is read: a role they were never admitted into is
            refused outright.
        3. Retrieves both global and round-specific preferences.
        4. Combines both preference DTOs into a unified RegistrationDto.

        The gate is on the role asked about, not on the row that comes back.
        A user who is registered for this round but whose HIRED application
        has since disappeared is refused rather than handed their own row —
        omitting `role` reads that row back without the gate.

        Args:
            session (AsyncSession): Active SQLAlchemy async session.
            user_context (UserContextDto): Authenticated user context.
            round_id (int): The ID of the mentorship round.
            role (ParticipantRole | None): Which role's registration form to
                answer with. Omitted asks only "am I registered, and as
                what"; supplied additionally prefills that role's form for a
                user who has not registered yet.

        Returns:
            RegistrationDto: A DTO combining GlobalPreferenceDTO and RoundPreferenceDto.

        Raises:
            ValueError: No mentorship round with this ID exists.
            PermissionError: `role` was supplied and the user holds no HIRED
                activity application in that role.
            ConflictError: `role` was supplied and disagrees with the role
                the user's existing registration for this round settled on.
        """
        round_entity = await self.mentorship_round_repo.get_by_round_id(
            session=session, round_id=round_id
        )
        if not round_entity:
            self.logger.error(
                "[RegistrationService] user tried to retrieve non-existent mentorship round %s.",
                round_id,
            )
            raise ValueError(f"Mentorship round {round_id} not found.")

        current_user_id = user_context.user_id

        if role is not None:
            await self._assert_admitted_as(
                session=session, user_id=current_user_id, role=role
            )

        global_preferences = await self._get_skill_and_industry_preferences(
            session=session, user_id=current_user_id
        )
        (
            round_preferences,
            is_registered,
        ) = await self.participation_service.get_user_round_preferences(
            session=session,
            user_id=current_user_id,
            round_id=round_id,
            participant_role=role,
        )

        user = await self.users_repo.get_user_by_user_id(
            session=session, user_id=current_user_id
        )

        return RegistrationDto(
            global_preferences=global_preferences,
            round_preferences=round_preferences,
            round_name=round_entity.name,
            is_registered=is_registered,
            linkedin_link=user.linkedin_link if user else None,
        )

    async def _assert_admitted_as(
        self, session: AsyncSession, user_id: int, role: ParticipantRole
    ) -> None:
        """Reject a role the user was never admitted into.

        The role arrives from the client — the entry point they opened — so
        it is checked, never trusted and never substituted.

        Raises:
            PermissionError: The user has no HIRED activity application in
                this role.
        """
        admitted = await self.application_repo.get_hired_activity_application(
            session=session, user_id=user_id, mentorship_role=role
        )
        if admitted is None:
            self.logger.warning(
                "[RegistrationService] user %s requested role %s without an approved activity application.",
                user_id,
                role,
            )
            raise PermissionError(f"You have not been admitted as a {role.value}.")

    async def _get_skill_and_industry_preferences(
        self, session: AsyncSession, user_id: int
    ) -> GlobalPreferencesDto:
        """
        Retrieves the user's global skill and industry preferences.

        Args:
            session (AsyncSession): Active SQLAlchemy async session.
            user_id (int): The ID of the current user.

        Returns:
            GlobalPreferencesDto: The user's global preferences, or a default DTO if no record is found.
        """
        preference = await self.preferences_repo.get_preferences_by_user_id(
            session=session, user_id=user_id
        )
        if not preference:
            return GlobalPreferencesDto(
                specific_industry=SpecificIndustryDto(), skillsets=SkillsetsDto()
            )
        return self.mentorship_mapper.map_to_global_preferences_dto(
            preference_entity=preference
        )
