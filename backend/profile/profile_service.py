from sqlalchemy.ext.asyncio import AsyncSession

from backend.common.constants import ProfileField
from backend.dto.profile_dto import ProfileDto
from backend.dto.user_context_dto import UserContextDto
from backend.dto.profile_create_dto import ProfileCreateDto


class ProfileService:
    """
    Application service responsible for orchestrating profile retrieval.

    This service:
    - Decides which profile fields to load
    - Ensures user existence (create if missing)
    - Delegates all DB access to query/command services
    """

    def __init__(
        self,
        query_service,
        command_service,
        users_repository,
        github_identity_service=None,
        internal_onboarding_training_service=None,
    ):
        """
        Initialize the ProfileService with its dependencies.

        Args:
            query_service (ProfileQueryService): Service responsible for reading profile data from the database.
            command_service (ProfileCommandService): Service responsible for writing/updating profile data in the database.
            users_repository (UsersRepository): Repository handling UsersEntity.
            github_identity_service (GitHubIdentityService | None): Turns the
                GitHub profile URL into the stored id and back; None leaves the
                GitHub field out.
            internal_onboarding_training_service
                (InternalOnboardingTrainingService | None): Answers whether
                an address is in the interns group; None leaves isIntern out.
        """
        self.query_service = query_service
        self.command_service = command_service
        self.users_repository = users_repository
        self.github_identity_service = github_identity_service
        self.internal_onboarding_training_service = internal_onboarding_training_service

    async def get_profile(
        self,
        session: AsyncSession,
        user_context: UserContextDto,
        fields: set[ProfileField] | None = None,
    ) -> ProfileDto:
        """
        Retrieve a user profile. When `fields` is omitted, only the base
        user record is returned. Training, work history, education and
        whether the user is an intern are included only when explicitly
        requested in `fields`.

        Args:
            session (AsyncSession): Active DB session.
            user_context (UserContextDto): Authenticated user context.
            fields (set[ProfileField] | None): Requested profile fields.

        Returns:
            ProfileDto: Profile containing only requested fields.
        """
        fields = fields or set()

        includes = {
            "include_training": ProfileField.TRAINING in fields,
            "include_work_history": ProfileField.WORK_HISTORY in fields,
            "include_education": ProfileField.EDUCATION in fields,
        }

        profile = await self.query_service.get_profile(
            session=session,
            user_context=user_context,
            **includes,
        )
        if ProfileField.IS_INTERN in fields:
            profile = self._with_is_intern(profile)
        return await self._with_github_url(profile)

    async def update_profile(
        self,
        session: AsyncSession,
        user_context: UserContextDto,
        profile: ProfileCreateDto,
    ) -> ProfileDto:
        """
        Update the authenticated user's profile.

        This method performs a **partial update** on the user's profile.
        Only the sections present in the incoming `ProfileCreateDto` will be updated;
        omitted sections will remain unchanged. A section present but empty is a
        deletion: the stored section is replaced with nothing.

        Supported update sections:
        - user: Basic user information (name, timezone, communication preferences, etc.)
        - education: Education history (stored as JSONB)
        - work_history: Work experience history (stored as JSONB)

        Return behavior:
        - After the update is flushed to the session, the method re-queries the profile and
        returns a fully populated `ProfileDto`.

        Args:
            session (AsyncSession): Active SQLAlchemy async session.
            user_context (UserContextDto): Authenticated user context.
            profile (ProfileCreateDto): Incoming profile data containing the fields
                to be updated. Only non-null sections will be applied.

        Returns:
            ProfileDto: The updated user profile after all changes have been persisted.
        """
        users_entity = await self.users_repository.get_user_by_user_id(
            session=session, user_id=user_context.user_id
        )

        if profile.user and "github_url" in profile.user.model_fields_set:
            await self._claim_github_account(
                session, users_entity, profile.user.github_url
            )

        if profile.user:
            await self.command_service.update_users(
                session=session, latest_profile=profile, users=users_entity
            )

        # `is not None`, not truthiness: an empty list is the user clearing the
        # section, which has to reach the command service. Only an absent
        # section means "leave this alone".
        if profile.education is not None:
            await self.command_service.update_education(
                session=session, latest_profile=profile, user_id=users_entity.user_id
            )

        if profile.work_history is not None:
            await self.command_service.update_work_history(
                session=session, latest_profile=profile, user_id=users_entity.user_id
            )

        updated_profile = await self.query_service.get_profile(
            session=session,
            user_context=user_context,
            include_training=True,
            include_work_history=True,
            include_education=True,
        )

        await session.commit()

        return await self._with_github_url(updated_profile)

    async def _claim_github_account(self, session, users_entity, url: str | None):
        """Point the user at the GitHub account behind ``url``; empty releases it.

        Raises:
            ValueError: If the URL is not a GitHub profile, the account does not
                exist, GitHub is not configured here, or someone else has
                already claimed it.
        """
        if not url or not url.strip():
            users_entity.github_user_id = None
            return
        if self.github_identity_service is None:
            raise ValueError("GitHub is not configured in this environment.")
        github_user_id = await self.github_identity_service.resolve_profile_url(url)
        holder = await self.users_repository.get_user_by_github_user_id(
            session, github_user_id
        )
        if holder is not None and holder.user_id != users_entity.user_id:
            raise ValueError(
                "This GitHub account is already linked to another Purrf account."
            )
        users_entity.github_user_id = github_user_id

    def _with_is_intern(self, profile: ProfileDto) -> ProfileDto:
        """Fill in whether the user is an intern, read off their primary
        address, which for an employee is the corp account."""
        if self.internal_onboarding_training_service is not None:
            email = profile.user.primary_email if profile.user else None
            profile.is_intern = (
                self.internal_onboarding_training_service.is_intern_address(email)
            )
        return profile

    async def _with_github_url(self, profile: ProfileDto) -> ProfileDto:
        """Fill in the GitHub profile URL from the stored id."""
        if (
            self.github_identity_service is not None
            and profile.user is not None
            and profile.user.github_user_id is not None
        ):
            profile.user.github_url = await self.github_identity_service.profile_url(
                profile.user.github_user_id
            )
        return profile
