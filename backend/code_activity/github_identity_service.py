import asyncio
import re
from datetime import timedelta
from urllib.parse import urlsplit

# GitHub's own rule: 1-39 letters, digits or single hyphens, not starting or
# ending with a hyphen.
_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")
_HOSTS = {"github.com", "www.github.com"}
_HAS_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)

# Username for a numeric id, kept a day: a rename shows within a day.
LOGIN_CACHE_KEY = "github:login:{github_user_id}"
LOGIN_CACHE_TTL = timedelta(hours=24)

NOT_CONFIGURED = "GitHub is not configured in this environment."


def parse_github_profile_url(url: str) -> str:
    """The username in a GitHub profile URL.

    Accepts ``https://github.com/<name>``, with or without the scheme or
    ``www.``, and with or without a trailing slash.

    Args:
        url (str): What the person typed.

    Returns:
        str: The username.

    Raises:
        ValueError: If it is not a github.com profile URL.
    """
    candidate = (url or "").strip()
    if not _HAS_SCHEME.match(candidate):
        candidate = f"https://{candidate}"
    try:
        parts = urlsplit(candidate)
        host = (parts.hostname or "").lower()
    except ValueError:
        host = ""
        parts = None
    path = parts.path.strip("/") if parts else ""
    if (
        parts is None
        or parts.scheme.lower() not in ("http", "https")
        or host not in _HOSTS
        or not _LOGIN.match(path)
    ):
        raise ValueError(
            "Enter your GitHub profile URL, such as https://github.com/your-name."
        )
    return path


class GitHubIdentityService:
    """Turns GitHub profile URLs into the numeric ids Purrf stores, and back.

    The id is stored rather than the username because usernames can be
    renamed; the profile URL shown is worked out from the id when it is read.
    """

    def __init__(self, logger, github_client, redis_client):
        """
        Args:
            logger: Logger instance.
            github_client: GitHubClient, or None where no GitHub App is
                configured.
            redis_client: Redis client with decoded responses, for the
                username cache.
        """
        self.logger = logger
        self.github_client = github_client
        self.redis_client = redis_client

    async def resolve_profile_url(self, url: str) -> int:
        """The numeric GitHub id behind a profile URL.

        Raises:
            ValueError: If the URL is not a GitHub profile URL, no such account
                exists, or GitHub is not configured here.
        """
        login = parse_github_profile_url(url)
        if self.github_client is None:
            raise ValueError(NOT_CONFIGURED)
        github_user_id = await asyncio.to_thread(self.github_client.get_user_id, login)
        if github_user_id is None:
            raise ValueError(f"There is no GitHub account named {login}.")
        return github_user_id

    async def profile_url(self, github_user_id: int | None) -> str | None:
        """The current profile URL for a numeric id, or None.

        Read from a day-long cache, else from GitHub. A lookup that fails is
        logged and answered with None: a profile still shows without the link.
        """
        if github_user_id is None:
            return None
        key = LOGIN_CACHE_KEY.format(github_user_id=github_user_id)
        try:
            login = self.redis_client.get(key)
        except Exception as error:
            self.logger.warning("GitHub username cache unreadable: %s", error)
            login = None
        if not login:
            if self.github_client is None:
                return None
            try:
                login = await asyncio.to_thread(
                    self.github_client.get_user_login, github_user_id
                )
            except Exception as error:
                self.logger.warning(
                    "GitHub username lookup for %s failed: %s", github_user_id, error
                )
                return None
            if not login:
                return None
            try:
                self.redis_client.set(key, login, ex=LOGIN_CACHE_TTL)
            except Exception as error:
                self.logger.warning("GitHub username cache unwritable: %s", error)
        return f"https://github.com/{login}"
