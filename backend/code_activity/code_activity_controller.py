from fastapi import APIRouter
from pydantic import BaseModel

from backend.common.api_endpoints import CODE_REPOS_ENDPOINT, CODE_STATS_ENDPOINT
from backend.common.fast_api_response_wrapper import api_response
from backend.common.permissions import Permission
from backend.utils.permission_decorators import authenticate


class CodeStatsRequest(BaseModel):
    ldaps: list[str] | None = None
    startDate: str | None = None
    endDate: str | None = None
    repos: list[str] | None = None
    # IANA name, such as "Asia/Shanghai", the dates are taken in; UTC if None.
    timeZone: str | None = None


class CodeActivityController:
    """The Code report in Data Search: Gerrit changes and GitHub pull requests
    counted together."""

    def __init__(self, code_activity_service, database):
        """
        Args:
            code_activity_service: CodeActivityService.
            database: Database, for read-only sessions.
        """
        self.code_activity_service = code_activity_service
        self.database = database

        self.router = APIRouter(tags=["code"])
        self.router.add_api_route(
            CODE_STATS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.INTERNAL_ACTIVITY_READ])(
                self.get_code_stats
            ),
            methods=["POST"],
            response_model=None,
        )
        self.router.add_api_route(
            CODE_REPOS_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.INTERNAL_ACTIVITY_READ])(
                self.get_code_repos
            ),
            methods=["GET"],
            response_model=None,
        )

    async def get_code_stats(self, body: CodeStatsRequest):
        """Counts per ldap over a date range, optionally for some repositories."""
        async with self.database.session() as session:
            stats = await self.code_activity_service.stats(
                session,
                ldaps=body.ldaps,
                start_date=body.startDate,
                end_date=body.endDate,
                repos=body.repos,
                zone=body.timeZone,
            )
        return api_response(message="Code activity fetched.", data=stats)

    async def get_code_repos(self):
        """Every repository with any counts, for the report's filter."""
        async with self.database.session() as session:
            repos = await self.code_activity_service.list_repos(session)
        return api_response(message="Code repositories fetched.", data=repos)
