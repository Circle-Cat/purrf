"""Propose which Purrf user each GitHub account belongs to, by commit email.

Read-only. For every account that authored a merged pull request in the
organization, reads the author email of the commits in a few of its pull
requests and looks those addresses up among Purrf's confirmed addresses. It
writes a SQL file of UPDATEs for review; it never writes to the database.

    GITHUB_APP_ID=... GITHUB_APP_INSTALLATION_ID=... GITHUB_APP_PRIVATE_KEY="$(cat key.pem)" \\
    DATABASE_URL=... bazel run //tools:github_identity_backfill -- --out ~/github-identity.sql

Matching rules:
- GitHub's noreply addresses are ignored.
- ``@u.circlecat.org`` is read as ``@circlecat.org``: Purrf stores only the
  latter.
- Only confirmed addresses count, so nobody can claim someone else's commits by
  typing their address in.
- An account whose addresses lead to more than one user is left out.
- A user who has already claimed an account, and an account already claimed,
  are left alone; the UPDATEs only fill empty ``github_user_id``s.
"""

import argparse
import asyncio
import os
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func, select

from backend.code_activity.github_sync_service import GITHUB_ORG
from backend.common.database import Database
from backend.common.github_client import GitHubClient
from backend.common.logger import get_logger
from backend.entity.user_emails_entity import UserEmailsEntity
from backend.entity.users_entity import UsersEntity

logger = get_logger()

NOREPLY_SUFFIX = "@users.noreply.github.com"
COMPANY_DOMAIN = "@circlecat.org"
MIRROR_DOMAIN = "@u.circlecat.org"
# Pull requests read per account. Commit addresses barely change, and a few
# pull requests catch an account that once committed from a personal address.
PULLS_PER_ACCOUNT = 5


@dataclass
class Account:
    github_user_id: int
    login: str
    merged: int = 0
    pull_numbers: list[tuple[str, int]] = field(default_factory=list)
    emails: set[str] = field(default_factory=set)


def normalize_email(address: str | None) -> str | None:
    """A commit address as Purrf would store it, or None to ignore it."""
    if not address:
        return None
    address = address.strip().lower()
    if not address or address.endswith(NOREPLY_SUFFIX):
        return None
    if address.endswith(MIRROR_DOMAIN):
        address = address[: -len(MIRROR_DOMAIN)] + COMPANY_DOMAIN
    return address


def collect_accounts(client: GitHubClient) -> dict[int, Account]:
    """Every person who authored a merged pull request, with a few of them."""
    accounts: dict[int, Account] = {}
    for repo in client.list_repositories():
        for pull in client.list_pulls(GITHUB_ORG, repo, None):
            author = pull.author
            if pull.merged_at is None or author is None or author.is_bot:
                continue
            if author.id is None:
                continue
            account = accounts.setdefault(author.id, Account(author.id, author.login))
            account.merged += 1
            if len(account.pull_numbers) < PULLS_PER_ACCOUNT:
                account.pull_numbers.append((repo, pull.number))
    for account in accounts.values():
        for repo, number in account.pull_numbers:
            for commit in client.list_pull_commits(GITHUB_ORG, repo, number):
                email = normalize_email(
                    (commit.get("commit") or {}).get("author", {}).get("email")
                )
                if email:
                    account.emails.add(email)
    return accounts


async def load_purrf(session) -> tuple[dict[str, set[int]], dict[int, int]]:
    """Confirmed address -> user ids, and user id -> claimed GitHub id."""
    rows = await session.execute(
        select(func.lower(UserEmailsEntity.email), UserEmailsEntity.user_id).where(
            UserEmailsEntity.otp_confirmed.is_(True)
        )
    )
    users_by_email: dict[str, set[int]] = defaultdict(set)
    for email, user_id in rows.all():
        users_by_email[email].add(user_id)
    claimed = await session.execute(
        select(UsersEntity.user_id, UsersEntity.github_user_id).where(
            UsersEntity.github_user_id.is_not(None)
        )
    )
    return users_by_email, {uid: gid for uid, gid in claimed.all()}


def propose(
    accounts: dict[int, Account],
    users_by_email: dict[str, set[int]],
    claimed: dict[int, int],
) -> tuple[list[tuple[Account, int, str]], list[tuple[Account, str]]]:
    """Split accounts into proposed matches and the ones left for a person.

    Returns:
        Matches as (account, user id, the address that matched), and the rest as
        (account, why).
    """
    claimed_ids = set(claimed.values())
    taken_users = set(claimed)
    matches, left = [], []
    proposed_users: set[int] = set()
    for account in sorted(accounts.values(), key=lambda a: -a.merged):
        if account.github_user_id in claimed_ids:
            continue
        hits = {
            user_id: email
            for email in sorted(account.emails)
            for user_id in users_by_email.get(email, ())
        }
        if not account.emails:
            left.append((account, "no commit address other than GitHub noreply"))
        elif not hits:
            left.append((account, "no confirmed Purrf address matches"))
        elif len(hits) > 1:
            left.append((account, f"addresses match several users: {sorted(hits)}"))
        else:
            [(user_id, email)] = hits.items()
            if user_id in taken_users or user_id in proposed_users:
                left.append((account, f"user {user_id} already has a GitHub account"))
            else:
                proposed_users.add(user_id)
                matches.append((account, user_id, email))
    return matches, left


def render_sql(matches, left) -> str:
    """The reviewable SQL file."""
    lines = [
        "-- GitHub accounts matched to Purrf users by commit address.",
        "-- Review, then run in one transaction. Only empty github_user_ids are filled.",
        "BEGIN;",
    ]
    for account, user_id, email in matches:
        lines.append(
            f"-- {account.login}: {account.merged} merged, matched by {email}"
        )
        lines.append(
            f"UPDATE users SET github_user_id = {int(account.github_user_id)} "
            f"WHERE user_id = {int(user_id)} AND github_user_id IS NULL;"
        )
    lines.append("COMMIT;")
    lines.append("")
    lines.append("-- Left for a person to match:")
    for account, why in left:
        lines.append(
            f"--   {account.login} (id {account.github_user_id}, "
            f"{account.merged} merged): {why}"
        )
    return "\n".join(lines) + "\n"


async def main_async(out: str) -> None:
    client = GitHubClient(logger=logger)
    accounts = await asyncio.to_thread(collect_accounts, client)
    database = Database(echo=False)
    try:
        async with database.session() as session:
            users_by_email, claimed = await load_purrf(session)
    finally:
        await database.close()
    matches, left = propose(accounts, users_by_email, claimed)
    with open(os.path.expanduser(out), "w") as handle:
        handle.write(render_sql(matches, left))
    logger.info(
        "%d accounts: %d matched, %d left for a person. Wrote %s",
        len(accounts),
        len(matches),
        len(left),
        out,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="Where to write the SQL file.")
    args = parser.parse_args()
    asyncio.run(main_async(args.out))


if __name__ == "__main__":
    main()
