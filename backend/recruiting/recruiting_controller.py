from fastapi import APIRouter
from backend.common.fast_api_response_wrapper import api_response
from backend.utils.permission_decorators import authenticate
from backend.common.permissions import Permission
from backend.dto.user_context_dto import UserContextDto
from backend.dto.job_dto import JobCreateDto
from backend.dto.job_review_dto import (
    JobReviewDecisionDto,
    JobReviewReassignDto,
    JobSubmitDto,
)
from backend.common.api_endpoints import (
    RECRUITING_JOBS_ENDPOINT,
    RECRUITING_JOB_ENDPOINT,
    RECRUITING_JOB_SUBMIT_ENDPOINT,
    RECRUITING_JOB_REQUEST_CLOSE_ENDPOINT,
    RECRUITING_JOB_REQUEST_REOPEN_ENDPOINT,
    RECRUITING_JOB_DISCARD_PENDING_EDIT_ENDPOINT,
    RECRUITING_JOB_ACTIVITY_ENDPOINT,
    RECRUITING_APPROVERS_ENDPOINT,
    RECRUITING_REVIEWS_ENDPOINT,
    RECRUITING_REVIEW_ENDPOINT,
    RECRUITING_JOB_REVIEW_REVIEWER_ENDPOINT,
    RECRUITING_JOB_REVIEW_WITHDRAW_ENDPOINT,
    RECRUITING_INTERVIEW_POOL_ENDPOINT,
    RECRUITING_JOB_OWNERS_ENDPOINT,
    RECRUITING_ONBOARDING_CONTACTS_ENDPOINT,
)


class RecruitingController:
    """FastAPI routes for recruiting job postings (publishing side)."""

    def __init__(self, job_service, database):
        """
        Initialize the RecruitingController and register its routes.

        Args:
            job_service: JobService instance for posting lifecycle operations.
            database: Database access object providing async session management.
        """
        self.job_service = job_service
        self.database = database
        self.router = APIRouter(tags=["recruiting"])

        self.router.add_api_route(
            RECRUITING_JOBS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.create_job
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOBS_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                    Permission.RECRUITING_APPLICATION_READ_ALL,
                ]
            )(self.list_jobs),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.update_job
            ),
            methods=["PUT"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_REQUEST_CLOSE_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.request_close
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_REQUEST_REOPEN_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.request_reopen
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_DISCARD_PENDING_EDIT_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.discard_pending_edit
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.delete_job
            ),
            methods=["DELETE"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_SUBMIT_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.submit_job
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_APPROVERS_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                ]
            )(self.list_approvers),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_INTERVIEW_POOL_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                    Permission.RECRUITING_APPLICATION_READ_ALL,
                ]
            )(self.list_interview_pool),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_OWNERS_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                ]
            )(self.list_job_owners),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_ONBOARDING_CONTACTS_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                ]
            )(self.list_onboarding_contacts),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_REVIEWS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_APPROVE])(
                self.list_my_reviews
            ),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_REVIEW_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_APPROVE])(
                self.review_decision
            ),
            methods=["PATCH"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_REVIEW_REVIEWER_ENDPOINT,
            # JOB_WRITE, not JOB_APPROVE: the caller is the submitter, who
            # need not be an approver at all. The submitter-only rule itself
            # is enforced in the service, against the review row.
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.reassign_review
            ),
            methods=["PATCH"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_REVIEW_WITHDRAW_ENDPOINT,
            # The submitter's, like reassigning: JOB_WRITE here, and the
            # submitter-only rule in the approval flow.
            endpoint=authenticate(permissions=[Permission.RECRUITING_JOB_WRITE])(
                self.withdraw_review
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                    Permission.RECRUITING_APPLICATION_READ_ALL,
                ]
            )(self.get_job),
            methods=["GET"],
            response_model=None,
        )
        self.router.add_api_route(
            RECRUITING_JOB_ACTIVITY_ENDPOINT,
            endpoint=authenticate(
                permissions=[
                    Permission.RECRUITING_JOB_READ,
                    Permission.RECRUITING_JOB_WRITE,
                    Permission.RECRUITING_JOB_APPROVE,
                ]
            )(self.get_job_activity),
            methods=["GET"],
            response_model=None,
        )

    async def create_job(self, current_user: UserContextDto, job_data: JobCreateDto):
        """Create a DRAFT posting."""
        async with self.database.session() as session:
            result = await self.job_service.create_job(
                session, job_data, current_user.user_id
            )
        return api_response(message="Job created.", data=result)

    async def list_jobs(self, current_user: UserContextDto):
        """List postings of every status (internal view)."""
        async with self.database.session() as session:
            result = await self.job_service.list_all_jobs(session)
        return api_response(message="Jobs fetched.", data=result)

    async def update_job(
        self, current_user: UserContextDto, job_id: int, job_data: JobCreateDto
    ):
        """Update a posting (incl. form schema)."""
        async with self.database.session() as session:
            result = await self.job_service.update_job(session, job_id, job_data)
        return api_response(message="Job updated.", data=result)

    async def request_close(
        self,
        current_user: UserContextDto,
        job_id: int,
        submit_data: JobSubmitDto,
    ):
        """Request to close a PUBLISHED posting through the review gate."""
        async with self.database.session() as session:
            result = await self.job_service.request_close(
                session,
                job_id,
                submit_data.reviewer_id,
                current_user.user_id,
                submit_data.message,
            )
        return api_response(message="Close requested.", data=result)

    async def request_reopen(
        self,
        current_user: UserContextDto,
        job_id: int,
        submit_data: JobSubmitDto,
    ):
        """Request to reopen a CLOSED posting through the review gate."""
        async with self.database.session() as session:
            result = await self.job_service.request_reopen(
                session,
                job_id,
                submit_data.reviewer_id,
                current_user.user_id,
                submit_data.message,
            )
        return api_response(message="Reopen requested.", data=result)

    async def discard_pending_edit(self, current_user: UserContextDto, job_id: int):
        """Discard a posting's staged edit without changing its status."""
        async with self.database.session() as session:
            result = await self.job_service.discard_pending_edit(
                session, job_id, current_user.user_id
            )
        return api_response(message="Pending edit discarded.", data=result)

    async def delete_job(self, current_user: UserContextDto, job_id: int):
        """Delete a never-published CLOSED posting."""
        async with self.database.session() as session:
            await self.job_service.delete_job(session, job_id)
        return api_response(message="Job deleted.")

    async def submit_job(
        self,
        current_user: UserContextDto,
        job_id: int,
        submit_data: JobSubmitDto,
    ):
        """Submit a posting for review."""
        async with self.database.session() as session:
            result = await self.job_service.submit_for_review(
                session,
                job_id,
                submit_data.reviewer_id,
                current_user.user_id,
                submit_data.message,
            )
        return api_response(message="Job submitted for review.", data=result)

    async def list_approvers(self, current_user: UserContextDto):
        """List active users who may approve postings."""
        async with self.database.session() as session:
            result = await self.job_service.list_active_approvers(session)
        return api_response(message="Approvers fetched.", data=result)

    async def list_interview_pool(self, current_user: UserContextDto):
        """List users assignable as interview evaluators."""
        async with self.database.session() as session:
            result = await self.job_service.list_interview_pool(session)
        return api_response(message="Interview pool fetched.", data=result)

    async def list_job_owners(self, current_user: UserContextDto):
        """List users eligible to own a posting."""
        async with self.database.session() as session:
            result = await self.job_service.list_job_owners(session)
        return api_response(message="Job owners fetched.", data=result)

    async def list_onboarding_contacts(self, current_user: UserContextDto):
        """List who a posting can tell about a candidate reaching Offer."""
        async with self.database.session() as session:
            result = await self.job_service.list_onboarding_contacts(session)
        return api_response(message="Onboarding contacts fetched.", data=result)

    async def list_my_reviews(self, current_user: UserContextDto):
        """List the current reviewer's pending reviews."""
        async with self.database.session() as session:
            result = await self.job_service.list_reviews_for_reviewer(
                session, current_user.user_id
            )
        return api_response(message="Reviews fetched.", data=result)

    async def review_decision(
        self,
        current_user: UserContextDto,
        review_id: int,
        decision_data: JobReviewDecisionDto,
    ):
        """Approve or reject a pending review."""
        async with self.database.session() as session:
            if decision_data.decision == "approve":
                result = await self.job_service.approve(
                    session, review_id, current_user.user_id
                )
                message = "Review approved."
            else:
                result = await self.job_service.reject(
                    session, review_id, decision_data.comment, current_user.user_id
                )
                message = "Review rejected."
        return api_response(message=message, data=result)

    async def reassign_review(
        self,
        current_user: UserContextDto,
        job_id: int,
        reassign_data: JobReviewReassignDto,
    ):
        """Move a posting's open review to a different approver."""
        async with self.database.session() as session:
            result = await self.job_service.reassign_review(
                session,
                job_id,
                acting_user_id=current_user.user_id,
                reviewer_id=reassign_data.reviewer_id,
            )
        return api_response(message="Review reassigned.", data=result)

    async def withdraw_review(self, current_user: UserContextDto, job_id: int):
        """Take back a posting's open review; the posting returns to where it
        was."""
        async with self.database.session() as session:
            result = await self.job_service.withdraw_review(
                session, job_id, acting_user_id=current_user.user_id
            )
        return api_response(message="Review withdrawn.", data=result)

    async def get_job(self, current_user: UserContextDto, job_id: int):
        """Fetch one posting."""
        async with self.database.session() as session:
            result = await self.job_service.get_job(session, job_id)
        return api_response(message="Job fetched.", data=result)

    async def get_job_activity(self, current_user: UserContextDto, job_id: int):
        """Return a job posting's audit timeline, newest first."""
        async with self.database.session() as session:
            result = await self.job_service.get_job_activity(session, job_id)
        return api_response(message="Job activity fetched.", data=result)
