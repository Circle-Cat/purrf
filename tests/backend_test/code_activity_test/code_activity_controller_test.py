import unittest
from http import HTTPStatus
from unittest.mock import AsyncMock, MagicMock, patch

from backend.code_activity.code_activity_controller import (
    CodeActivityController,
    CodeStatsRequest,
)
from backend.common.permissions import Permission


def _route_permissions(route):
    free_variables = route.endpoint.__code__.co_freevars
    if "permissions" not in free_variables:
        return None
    return route.endpoint.__closure__[free_variables.index("permissions")].cell_contents


class TestCodeActivityController(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = MagicMock()
        self.service.stats = AsyncMock(return_value={"alice": {"merged": 1}})
        self.service.list_repos = AsyncMock(return_value=["purrf"])
        self.session = MagicMock()
        self.database = MagicMock()
        self.database.session.return_value.__aenter__ = AsyncMock(
            return_value=self.session
        )
        self.database.session.return_value.__aexit__ = AsyncMock(return_value=None)
        self.controller = CodeActivityController(self.service, self.database)
        patcher = patch("backend.code_activity.code_activity_controller.api_response")
        self.mock_api_response = patcher.start()
        self.mock_api_response.side_effect = (
            lambda message, data=None, status_code=HTTPStatus.OK, success=True: {
                "message": message,
                "data": data,
            }
        )
        self.addCleanup(patcher.stop)

    async def test_stats_passes_the_request_through(self):
        body = CodeStatsRequest(
            ldaps=["alice"],
            startDate="2026-11-01",
            endDate="2026-11-28",
            repos=["purrf"],
        )

        response = await self.controller.get_code_stats(body)

        self.service.stats.assert_awaited_once_with(
            self.session,
            ldaps=["alice"],
            start_date="2026-11-01",
            end_date="2026-11-28",
            repos=["purrf"],
            zone=None,
        )
        self.assertEqual(response["data"], {"alice": {"merged": 1}})

    async def test_repos(self):
        response = await self.controller.get_code_repos()

        self.service.list_repos.assert_awaited_once_with(self.session)
        self.assertEqual(response["data"], ["purrf"])

    def test_routes_need_the_activity_read_permission(self):
        routes = {
            (r.path, tuple(sorted(r.methods))): r for r in self.controller.router.routes
        }

        self.assertEqual(
            sorted(routes), [("/code/repos", ("GET",)), ("/code/stats", ("POST",))]
        )
        for route in routes.values():
            self.assertEqual(
                _route_permissions(route), [Permission.INTERNAL_ACTIVITY_READ]
            )


if __name__ == "__main__":
    unittest.main()
