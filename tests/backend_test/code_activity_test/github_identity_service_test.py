import unittest
from unittest.mock import MagicMock

from backend.code_activity.github_identity_service import (
    LOGIN_CACHE_TTL,
    NOT_CONFIGURED,
    GitHubIdentityService,
    parse_github_profile_url,
)


class TestParseGitHubProfileUrl(unittest.TestCase):
    def test_accepts_the_usual_spellings(self):
        for url in [
            "https://github.com/iqna126",
            "http://github.com/iqna126/",
            "github.com/iqna126",
            "  https://www.github.com/iqna126  ",
            "https://GitHub.com/iqna126",
        ]:
            with self.subTest(url=url):
                self.assertEqual(parse_github_profile_url(url), "iqna126")

    def test_keeps_the_usernames_case_and_hyphens(self):
        self.assertEqual(
            parse_github_profile_url("https://github.com/Yanpei-Wang"), "Yanpei-Wang"
        )

    def test_refuses_what_is_not_a_profile(self):
        for url in [
            "",
            "https://gitlab.com/iqna126",
            "https://github.com/",
            "https://github.com/Circle-Cat/purrf",
            "https://github.com/-leading-hyphen",
            "https://github.com/double--hyphen",
            "javascript:alert(1)//github.com/x",
            "https://evilgithub.com/iqna126",
            "ftp://github.com/iqna126",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                parse_github_profile_url(url)


class TestGitHubIdentityService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = MagicMock()
        self.redis = MagicMock()
        self.redis.get.return_value = None
        self.service = GitHubIdentityService(MagicMock(), self.client, self.redis)

    async def test_resolve_turns_a_url_into_the_numeric_id(self):
        self.client.get_user_id.return_value = 103280095

        self.assertEqual(
            await self.service.resolve_profile_url("github.com/iqna126"), 103280095
        )
        self.client.get_user_id.assert_called_once_with("iqna126")

    async def test_resolve_refuses_an_account_that_does_not_exist(self):
        self.client.get_user_id.return_value = None

        with self.assertRaises(ValueError):
            await self.service.resolve_profile_url("github.com/nobody-at-all")

    async def test_resolve_refuses_where_github_is_not_configured(self):
        service = GitHubIdentityService(MagicMock(), None, self.redis)

        with self.assertRaisesRegex(ValueError, NOT_CONFIGURED):
            await service.resolve_profile_url("github.com/iqna126")

    async def test_profile_url_reads_the_cache_first(self):
        self.redis.get.return_value = "iqna126"

        self.assertEqual(
            await self.service.profile_url(103280095), "https://github.com/iqna126"
        )
        self.client.get_user_login.assert_not_called()

    async def test_profile_url_asks_github_and_caches_for_a_day(self):
        self.client.get_user_login.return_value = "iqna126"

        url = await self.service.profile_url(103280095)

        self.assertEqual(url, "https://github.com/iqna126")
        self.redis.set.assert_called_once_with(
            "github:login:103280095", "iqna126", ex=LOGIN_CACHE_TTL
        )

    async def test_profile_url_is_none_when_github_fails_or_the_account_is_gone(self):
        self.client.get_user_login.side_effect = RuntimeError("down")
        self.assertIsNone(await self.service.profile_url(1))

        self.client.get_user_login.side_effect = None
        self.client.get_user_login.return_value = None
        self.assertIsNone(await self.service.profile_url(1))
        self.redis.set.assert_not_called()

    async def test_profile_url_is_none_without_an_id(self):
        self.assertIsNone(await self.service.profile_url(None))


if __name__ == "__main__":
    unittest.main()
