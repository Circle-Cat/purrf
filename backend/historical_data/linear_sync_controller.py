from http import HTTPStatus

from fastapi import APIRouter

from backend.common.api_endpoints import LINEAR_SYNC_ENDPOINT
from backend.common.fast_api_response_wrapper import api_response
from backend.common.permissions import Permission
from backend.utils.permission_decorators import authenticate


class LinearSyncController:
    """The endpoint the daily CronJob calls to pull finished Linear issues."""

    def __init__(self, linear_sync_service, database, activity_query_cache):
        """
        Args:
            linear_sync_service: LinearSyncService.
            database: Database, for the session the sync writes in.
            activity_query_cache: ActivityQueryCache, cleared after a sync so
                activity queries show the new counts straight away -- also when
                the sync fails, since nothing it reads could have gone stale
                otherwise.
        """
        self.linear_sync_service = linear_sync_service
        self.database = database
        self.activity_query_cache = activity_query_cache

        self.router = APIRouter(tags=["linear"])
        self.router.add_api_route(
            LINEAR_SYNC_ENDPOINT,
            endpoint=authenticate(permissions=[Permission.SYSTEM_SYNC])(self.sync),
            methods=["POST"],
            response_model=None,
        )

    async def sync(self):
        """Read finished Linear issues and recount recent weeks."""
        if not self.linear_sync_service.is_configured:
            return api_response(
                success=False,
                message="No Linear app is configured in this environment.",
                data={},
                status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            )
        try:
            async with self.database.session() as session:
                report = await self.linear_sync_service.sync(session)
        finally:
            self.activity_query_cache.clear()
        return api_response(message="Linear issues synced.", data=report)
