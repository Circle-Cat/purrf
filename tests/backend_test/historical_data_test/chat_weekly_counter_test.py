import json
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from backend.common.constants import (
    CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY,
    DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY,
    MICROSOFT_CHAT_MESSAGES_INDEX_KEY,
    MICROSOFT_CHAT_TOPICS,
    MicrosoftChatMessagesChangeType,
)
from backend.historical_data import chat_weekly_counter
from backend.historical_data.chat_weekly_counter import ChatWeeklyCounter
from backend.repository.chat_weekly_stats_repository import (
    GOOGLE_CHAT_SOURCE,
    MICROSOFT_CHAT_SOURCE,
    NO_SPACE,
    ChatWeekCounts,
)
from tests.backend_test.code_activity_test.fake_redis import FakeRedis

# A Thursday; the window then starts on Monday 2026-09-21.
TODAY = date(2026, 12, 10)
THIS_WEEK = date(2026, 12, 7)
WINDOW_START = date(2026, 9, 21)


def at(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp()


def mondays(first, last):
    return {first + timedelta(weeks=i) for i in range((last - first).days // 7 + 1)}


class ChatWeeklyCounterTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.redis = FakeRedis()
        self.repo = MagicMock()
        self.repo.replace_weeks = AsyncMock()
        # Sources already counted once, unless a test says otherwise.
        self.counted = {GOOGLE_CHAT_SOURCE, MICROSOFT_CHAT_SOURCE}
        self.latest_week = WINDOW_START - timedelta(weeks=1)
        self.repo.latest_week = AsyncMock(
            side_effect=lambda session, source: (
                self.latest_week if source in self.counted else None
            )
        )
        self.session = MagicMock()
        self.session.commit = AsyncMock()
        self.counter = ChatWeeklyCounter(
            logger=MagicMock(),
            redis_client=self.redis,
            chat_weekly_stats_repository=self.repo,
            today=lambda: TODAY,
        )

    def google(self, ldap, space, *stamps, deleted=False):
        key = (
            DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY
            if deleted
            else CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY
        )
        self.redis.zadd(
            key.format(sender_ldap=ldap, space_id=space),
            {f"{ldap}-{space}-{i}-{deleted}": s for i, s in enumerate(stamps)},
        )

    def teams(self, ldap, *stamps, deleted=False):
        status = (
            MicrosoftChatMessagesChangeType.DELETED
            if deleted
            else MicrosoftChatMessagesChangeType.CREATED
        )
        self.redis.zadd(
            MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                message_status=status.value, sender_ldap=ldap
            ),
            {f"{ldap}-{i}-{deleted}": s for i, s in enumerate(stamps)},
        )

    def written(self, source):
        """(weeks, rows as a set) of the replace_weeks call for one source."""
        calls = [
            c for c in self.repo.replace_weeks.await_args_list if c.args[1] == source
        ]
        self.assertEqual(len(calls), 1)
        _, _, weeks, rows = calls[0].args
        return weeks, set(rows)

    def test_google_messages_count_per_person_space_and_week(self):
        self.google(
            "alice",
            "AAA",
            at(2026, 12, 7),
            at(2026, 12, 9),
            at(2026, 11, 30),
        )
        self.google("alice", "BBB", at(2026, 12, 8))
        self.google("bob", "AAA", at(2026, 12, 8))

        rows = self.counter.count_messages(GOOGLE_CHAT_SOURCE)

        self.assertEqual(
            set(rows),
            {
                ChatWeekCounts("alice", "AAA", THIS_WEEK, 2),
                ChatWeekCounts("alice", "AAA", date(2026, 11, 30), 1),
                ChatWeekCounts("alice", "BBB", THIS_WEEK, 1),
                ChatWeekCounts("bob", "AAA", THIS_WEEK, 1),
            },
        )

    def test_deleted_messages_and_other_keys_are_not_counted(self):
        self.google("alice", "AAA", at(2026, 12, 8))
        self.google("alice", "AAA", at(2026, 12, 8), at(2026, 12, 9), deleted=True)
        self.teams("alice", at(2026, 12, 8))
        self.teams("alice", at(2026, 12, 8), deleted=True)
        self.redis.hset(MICROSOFT_CHAT_TOPICS, mapping={"chat-1": "Standup"})
        self.redis.set("spaces/AAA/messages/m1", "{}")

        google = self.counter.count_messages(GOOGLE_CHAT_SOURCE)
        teams = self.counter.count_messages(MICROSOFT_CHAT_SOURCE)

        self.assertEqual(google, [ChatWeekCounts("alice", "AAA", THIS_WEEK, 1)])
        self.assertEqual(teams, [ChatWeekCounts("alice", NO_SPACE, THIS_WEEK, 1)])

    def test_weeks_start_on_monday_utc(self):
        self.teams(
            "alice",
            at(2026, 12, 6, 23, 59),
            at(2026, 12, 7, 0, 0),
        )

        rows = self.counter.count_messages(MICROSOFT_CHAT_SOURCE)

        self.assertEqual(
            set(rows),
            {
                ChatWeekCounts("alice", NO_SPACE, date(2026, 11, 30), 1),
                ChatWeekCounts("alice", NO_SPACE, THIS_WEEK, 1),
            },
        )

    def test_ldaps_keep_the_case_of_their_keys(self):
        """One row per key; a lowered ldap would give two rows one key."""
        self.teams("Alice", at(2026, 12, 8))
        self.teams("alice", at(2026, 12, 8), at(2026, 12, 9))

        rows = self.counter.count_messages(MICROSOFT_CHAT_SOURCE)

        self.assertEqual(
            set(rows),
            {
                ChatWeekCounts("Alice", NO_SPACE, THIS_WEEK, 1),
                ChatWeekCounts("alice", NO_SPACE, THIS_WEEK, 2),
            },
        )

    def test_indexes_are_read_in_batches(self):
        for i in range(5):
            self.teams(f"user{i}", at(2026, 12, 8))

        with patch.object(chat_weekly_counter, "_READ_BATCH", 2):
            rows = self.counter.count_messages(MICROSOFT_CHAT_SOURCE)

        self.assertEqual({row.ldap for row in rows}, {f"user{i}" for i in range(5)})

    def test_unknown_source_is_refused(self):
        with self.assertRaises(ValueError):
            self.counter.count_messages("slack")

    async def test_first_recount_writes_every_week_up_to_the_oldest_window_week(self):
        self.counted = {MICROSOFT_CHAT_SOURCE}
        self.google(
            "alice",
            "AAA",
            at(2025, 3, 5),
            at(2026, 9, 27, 23, 59),
            at(2026, 9, 28),
            at(2026, 12, 8),
        )

        report = await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        weeks, rows = self.written(GOOGLE_CHAT_SOURCE)
        self.assertEqual(weeks, mondays(date(2025, 3, 3), WINDOW_START))
        self.assertEqual(
            rows,
            {
                ChatWeekCounts("alice", "AAA", date(2025, 3, 3), 1),
                ChatWeekCounts("alice", "AAA", WINDOW_START, 1),
            },
        )
        self.assertEqual(
            report,
            {
                GOOGLE_CHAT_SOURCE: {
                    "weeks": len(weeks),
                    "rows": 2,
                    "first_run": True,
                    "trimmed": 0,
                    "kept_with_text": 0,
                }
            },
        )
        self.session.commit.assert_awaited()

    async def test_later_recounts_write_the_oldest_window_week_only(self):
        self.google(
            "alice",
            "AAA",
            at(2025, 3, 5),
            at(2026, 9, 20, 23, 59),
            at(2026, 9, 21, 0, 0),
            at(2026, 9, 27, 23, 59),
            at(2026, 9, 28, 0, 0),
            at(2026, 12, 8),
        )

        report = await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        weeks, rows = self.written(GOOGLE_CHAT_SOURCE)
        self.assertEqual(weeks, {WINDOW_START})
        self.assertEqual(rows, {ChatWeekCounts("alice", "AAA", WINDOW_START, 2)})
        self.assertEqual(
            report,
            {
                GOOGLE_CHAT_SOURCE: {
                    "weeks": 1,
                    "rows": 1,
                    "first_run": False,
                    "trimmed": 0,
                    "kept_with_text": 0,
                }
            },
        )

    async def test_recount_writes_the_weeks_a_missed_count_left_out(self):
        # The last count ran in the week of 11-23, when 09-07 was the oldest
        # window week; nobody counted in the two weeks since.
        self.redis.set("chat:weekly:google:last_counted_week", "2026-09-07")
        self.google(
            "alice",
            "AAA",
            at(2026, 9, 13),
            at(2026, 9, 15),
            at(2026, 9, 22),
            at(2026, 9, 23),
        )

        report = await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        weeks, rows = self.written(GOOGLE_CHAT_SOURCE)
        self.assertEqual(weeks, {date(2026, 9, 14), WINDOW_START})
        self.assertEqual(
            rows,
            {
                ChatWeekCounts("alice", "AAA", date(2026, 9, 14), 1),
                ChatWeekCounts("alice", "AAA", WINDOW_START, 2),
            },
        )
        self.assertEqual(report[GOOGLE_CHAT_SOURCE]["weeks"], 2)

    async def test_second_recount_in_a_week_writes_the_oldest_week_again(self):
        self.redis.set(
            "chat:weekly:microsoft:last_counted_week", WINDOW_START.isoformat()
        )
        self.teams("alice", at(2026, 9, 15), at(2026, 9, 22))

        await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        weeks, rows = self.written(MICROSOFT_CHAT_SOURCE)
        self.assertEqual(weeks, {WINDOW_START})
        self.assertEqual(rows, {ChatWeekCounts("alice", NO_SPACE, WINDOW_START, 1)})

    async def test_recount_records_the_oldest_week_per_source(self):
        self.counted = {MICROSOFT_CHAT_SOURCE}

        await self.counter.recount(self.session)

        self.assertEqual(
            self.redis.get("chat:weekly:google:last_counted_week"), "2026-09-21"
        )
        self.assertEqual(
            self.redis.get("chat:weekly:microsoft:last_counted_week"), "2026-09-21"
        )

    async def test_failed_write_records_nothing(self):
        self.repo.replace_weeks.side_effect = RuntimeError("database unreachable")

        with self.assertRaises(RuntimeError):
            await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        self.assertIsNone(self.redis.get("chat:weekly:google:last_counted_week"))

    async def test_recount_with_nothing_in_the_week_clears_it(self):
        self.teams("alice", at(2026, 12, 8))

        await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        weeks, rows = self.written(MICROSOFT_CHAT_SOURCE)
        self.assertEqual(weeks, {WINDOW_START})
        self.assertEqual(rows, set())

    async def test_first_run_is_decided_per_source(self):
        self.counted = {GOOGLE_CHAT_SOURCE}
        self.google("alice", "AAA", at(2025, 3, 5))
        self.teams("bob", at(2025, 3, 5))

        await self.counter.recount(self.session)

        google_weeks, google = self.written(GOOGLE_CHAT_SOURCE)
        teams_weeks, teams = self.written(MICROSOFT_CHAT_SOURCE)
        self.assertEqual(google_weeks, {WINDOW_START})
        self.assertEqual(google, set())
        self.assertEqual(teams_weeks, mondays(date(2025, 3, 3), WINDOW_START))
        self.assertEqual(teams, {ChatWeekCounts("bob", NO_SPACE, date(2025, 3, 3), 1)})

    async def test_recount_of_one_source_leaves_the_other(self):
        self.google("alice", "AAA", at(2026, 9, 22))
        self.teams("bob", at(2026, 9, 22))

        await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        self.assertEqual(
            {c.args[1] for c in self.repo.replace_weeks.await_args_list},
            {GOOGLE_CHAT_SOURCE},
        )

    def google_message(self, message_id, stamp, deleted=False, **details):
        """An indexed message and its details, as the sync stores them."""
        status = "deleted" if deleted else "created"
        self.redis.zadd(f"google:chat:{status}:alice:AAA", {message_id: stamp})
        self.redis.set(
            f"spaces/AAA/messages/{message_id}",
            json.dumps({"sender": "alice", "is_deleted": deleted, **details}),
        )

    def last_counted(self, week):
        for source in ("google", "microsoft"):
            self.redis.set(f"chat:weekly:{source}:last_counted_week", week.isoformat())

    async def test_recount_trims_google_messages_sent_before_the_window(self):
        self.last_counted(WINDOW_START)
        before, opening = at(2026, 9, 20, 23, 59), at(2026, 9, 21, 0, 0)
        self.google_message("old", before)
        self.google_message("old-deleted", before, deleted=True)
        self.google_message("first", opening)
        self.google_message("first-deleted", opening, deleted=True)

        report = await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        self.assertEqual(
            self.redis.zsets,
            {
                "google:chat:created:alice:AAA": {"first": opening},
                "google:chat:deleted:alice:AAA": {"first-deleted": opening},
            },
        )
        self.assertEqual(
            {key for key in self.redis.values if key.startswith("spaces/")},
            {"spaces/AAA/messages/first", "spaces/AAA/messages/first-deleted"},
        )
        self.assertEqual(report[GOOGLE_CHAT_SOURCE]["trimmed"], 2)

    async def test_recount_trims_teams_messages_sent_before_the_window(self):
        self.last_counted(WINDOW_START)
        before, opening = at(2026, 9, 20, 23, 59), at(2026, 9, 21, 0, 0)
        self.redis.zadd("microsoft:chat:created:bob", {"1": before, "2": opening})
        self.redis.zadd("microsoft:chat:deleted:bob", {"3": before, "4": opening})
        self.redis.hset(MICROSOFT_CHAT_TOPICS, mapping={"chat-1": "Standup"})

        report = await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        self.assertEqual(
            self.redis.zsets,
            {
                "microsoft:chat:created:bob": {"2": opening},
                "microsoft:chat:deleted:bob": {"4": opening},
            },
        )
        self.assertEqual(
            self.redis.hgetall(MICROSOFT_CHAT_TOPICS), {"chat-1": "Standup"}
        )
        self.assertEqual(report[MICROSOFT_CHAT_SOURCE]["trimmed"], 2)

    async def test_messages_with_text_in_redis_are_not_trimmed(self):
        self.last_counted(WINDOW_START)
        before = at(2026, 9, 15)
        text = [{"value": "hi"}]
        self.google_message("with-text", before, text=text)
        self.google_message("slim", before)
        self.redis.zadd("microsoft:chat:deleted:bob", {"1": before, "2": before})
        self.redis.set("microsoft:messages:1", json.dumps({"text": text}))

        report = await self.counter.recount(self.session)

        self.assertEqual(
            self.redis.zsets,
            {
                "google:chat:created:alice:AAA": {"with-text": before},
                "microsoft:chat:deleted:bob": {"1": before},
            },
        )
        self.assertIsNotNone(self.redis.get("spaces/AAA/messages/with-text"))
        self.assertIsNotNone(self.redis.get("microsoft:messages:1"))
        for source in (GOOGLE_CHAT_SOURCE, MICROSOFT_CHAT_SOURCE):
            self.assertEqual(report[source]["trimmed"], 1)
            self.assertEqual(report[source]["kept_with_text"], 1)

    async def test_nothing_is_trimmed_when_the_weeks_are_not_written(self):
        self.last_counted(WINDOW_START)
        self.google_message("old", at(2026, 9, 15))
        self.session.commit.side_effect = [None, RuntimeError("commit failed")]

        with self.assertRaises(RuntimeError):
            await self.counter.recount(self.session, (GOOGLE_CHAT_SOURCE,))

        self.assertIn("google:chat:created:alice:AAA", self.redis.zsets)
        self.assertIsNotNone(self.redis.get("spaces/AAA/messages/old"))

    async def test_a_trim_goes_through_every_batch(self):
        self.last_counted(WINDOW_START)
        self.redis.zadd(
            "microsoft:chat:created:bob",
            {str(i): at(2026, 9, 15) for i in range(5)},
        )

        with patch.object(chat_weekly_counter, "_TRIM_BATCH", 2):
            await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        self.assertEqual(self.redis.zsets, {})

    async def test_weeks_this_recount_writes_are_trimmed_by_the_next(self):
        """A recount running at the same time may still have to count them."""
        self.last_counted(date(2026, 9, 7))
        stamps = {
            "counted-before": at(2026, 9, 6),
            "last-counted": at(2026, 9, 8),
            "missed": at(2026, 9, 15),
        }
        self.redis.zadd("microsoft:chat:created:bob", stamps)

        await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        self.assertEqual(
            set(self.redis.zsets["microsoft:chat:created:bob"]),
            {"last-counted", "missed"},
        )

        await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        self.assertEqual(self.redis.zsets, {})

    async def test_without_a_record_the_weeks_after_the_last_row_are_counted(self):
        self.latest_week = date(2026, 9, 7)
        stamps = [at(2026, 9, 8), at(2026, 9, 15), at(2026, 9, 22)]
        self.teams("bob", *stamps)

        report = await self.counter.recount(self.session, (MICROSOFT_CHAT_SOURCE,))

        weeks, rows = self.written(MICROSOFT_CHAT_SOURCE)
        self.assertEqual(weeks, {date(2026, 9, 14), WINDOW_START})
        self.assertEqual(
            rows,
            {
                ChatWeekCounts("bob", NO_SPACE, date(2026, 9, 14), 1),
                ChatWeekCounts("bob", NO_SPACE, WINDOW_START, 1),
            },
        )
        self.assertEqual(report[MICROSOFT_CHAT_SOURCE]["trimmed"], 0)
        self.assertEqual(len(self.redis.zsets["microsoft:chat:created:bob"]), 3)

    async def test_failed_trim_leaves_every_source_counted(self):
        self.last_counted(WINDOW_START)
        self.google_message("old", at(2026, 9, 15))
        self.redis.set("spaces/AAA/messages/old", "not json")

        with self.assertRaises(ValueError):
            await self.counter.recount(self.session)

        self.assertEqual(
            {c.args[1] for c in self.repo.replace_weeks.await_args_list},
            {GOOGLE_CHAT_SOURCE, MICROSOFT_CHAT_SOURCE},
        )

    def test_index_scanned_twice_is_counted_once(self):
        self.teams("alice", at(2026, 12, 8))
        keys = list(self.redis.zsets)

        with patch.object(self.redis, "scan_iter", return_value=keys * 2):
            rows = self.counter.count_messages(MICROSOFT_CHAT_SOURCE)

        self.assertEqual(rows, [ChatWeekCounts("alice", NO_SPACE, THIS_WEEK, 1)])


if __name__ == "__main__":
    unittest.main()
