"""The endpoint the Linear sync CronJob calls."""

import unittest
from http import HTTPStatus
from unittest.mock import AsyncMock, MagicMock, patch

from backend.historical_data.linear_sync_controller import LinearSyncController
from backend.common.permissions import Permission


def _route_permissions(route):
    free_variables = route.endpoint.__code__.co_freevars
    if "permissions" not in free_variables:
        return None
    return route.endpoint.__closure__[free_variables.index("permissions")].cell_contents


class TestLinearSyncController(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.session = AsyncMock()
        self.database = MagicMock()
        self.database.session.return_value.__aenter__.return_value = self.session
        self.database.session.return_value.__aexit__.return_value = None
        self.service = MagicMock()
        self.service.is_configured = True
        self.service.sync = AsyncMock(return_value={"rows_written": 4})
        self.cache = MagicMock()
        self.controller = LinearSyncController(self.service, self.database, self.cache)

        patcher = patch("backend.historical_data.linear_sync_controller.api_response")
        self.mock_api_response = patcher.start()
        self.mock_api_response.side_effect = (
            lambda message, data=None, status_code=HTTPStatus.OK, success=True: {
                "message": message,
                "data": data,
                "status_code": status_code,
                "success": success,
            }
        )
        self.addCleanup(patcher.stop)

    async def test_sync_reports_what_it_did_and_clears_the_cache(self):
        response = await self.controller.sync()

        self.service.sync.assert_awaited_once_with(self.session)
        self.assertEqual(response["data"], {"rows_written": 4})
        self.cache.clear.assert_called_once()

    async def test_a_failed_sync_still_clears_the_cache(self):
        self.service.sync.side_effect = RuntimeError("Linear down")

        with self.assertRaises(RuntimeError):
            await self.controller.sync()

        self.cache.clear.assert_called_once()

    async def test_unconfigured_environment_answers_unavailable_without_syncing(self):
        self.service.is_configured = False

        response = await self.controller.sync()

        self.assertEqual(response["status_code"], HTTPStatus.SERVICE_UNAVAILABLE)
        self.assertFalse(response["success"])
        self.service.sync.assert_not_awaited()
        self.database.session.assert_not_called()

    def test_sync_is_a_post_reserved_for_the_scheduler(self):
        [route] = self.controller.router.routes

        self.assertEqual(route.path, "/linear/sync")
        self.assertEqual(route.methods, {"POST"})
        self.assertEqual(_route_permissions(route), [Permission.SYSTEM_SYNC])


if __name__ == "__main__":
    unittest.main()
