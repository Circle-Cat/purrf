"""Sequences of chat events, through to what Redis counts and the bucket keeps."""

import asyncio
import json
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase, main
from unittest.mock import AsyncMock, MagicMock

from backend.common.constants import (
    GoogleChatEventType,
    MicrosoftChatMessagesChangeType,
    MicrosoftChatMessageType,
)
from backend.utils.chat_message_store import ChatMessageStore
from backend.utils.date_time_util import DateTimeUtil
from backend.utils.google_chat_message_utils import GoogleChatMessagesUtils
from backend.utils.microsoft_chat_message_util import MicrosoftChatMessageUtil
from tests.backend_test.utils_test.chat_fakes import FakeBucket, FakeRedis


def make_stores():
    bucket = FakeBucket()
    client = MagicMock()
    client.bucket.return_value = bucket
    return FakeRedis(), bucket, ChatMessageStore("b", storage_client=client)


RETRY = SimpleNamespace(execute_pipeline=lambda pipeline: pipeline.execute())


class TestGoogleChatEvents(TestCase):
    NAME = "spaces/s1/messages/m1"
    CREATED_INDEX = "google:chat:created:alice:s1"
    DELETED_INDEX = "google:chat:deleted:alice:s1"

    def setUp(self):
        self.redis, self.bucket, store = make_stores()
        self.utils = GoogleChatMessagesUtils(MagicMock(), self.redis, RETRY, store)

    def send(self, event_type, *messages):
        self.utils.store_messages(
            {"users/1": "alice"},
            [{"message": message} for message in messages],
            event_type,
        )

    def message(self, text="hello", edited_at=None):
        message = {
            "name": self.NAME,
            "sender": {"name": "users/1"},
            "createTime": "2026-12-01T10:00:00Z",
            "text": text,
            "thread": {"name": "spaces/s1/threads/t1"},
        }
        if edited_at:
            message["lastUpdateTime"] = f"2026-12-01T10:{edited_at:02d}:00Z"
        return message

    def created(self):
        self.send(GoogleChatEventType.CREATED, self.message())

    def edited(self, text, minute):
        self.send(GoogleChatEventType.UPDATED, self.message(text, minute))

    def deleted(self):
        self.send(GoogleChatEventType.DELETED, {"name": self.NAME})

    def saved(self):
        return self.bucket.read("google/s1/m1.json")

    def texts(self):
        return [text["value"] for text in self.saved()["text"]]

    def test_redis_never_holds_the_text(self):
        self.created()
        self.edited("bye", 5)
        self.deleted()

        self.assertNotIn("hello", json.dumps(self.redis.strings))
        self.assertNotIn("bye", json.dumps(self.redis.strings))
        self.assertEqual(self.texts(), ["hello", "bye"])
        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())
        self.assertEqual(self.redis.members(self.DELETED_INDEX), {"m1"})

    def test_deletion_arriving_first_still_keeps_the_text_as_deleted(self):
        self.deleted()
        self.created()

        self.assertEqual(self.texts(), ["hello"])
        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())

    def test_deletion_while_redis_failed_for_the_created_event(self):
        self.redis.failures = 1
        with self.assertRaises(RuntimeError):
            self.created()
        self.deleted()
        self.created()

        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())

    def test_deletion_while_the_created_event_is_being_saved(self):
        self.bucket.before_next_upload = self.deleted

        self.created()

        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())

    def test_deletion_while_an_edit_is_being_saved(self):
        self.created()
        self.bucket.before_next_upload = self.deleted

        self.edited("bye", 5)

        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.texts(), ["hello", "bye"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())

    def test_history_sync_of_an_edited_message_adds_nothing(self):
        self.created()
        self.edited("bye", 5)
        before = self.saved()

        self.utils.sync_batch_created_messages(
            [self.message("bye", edited_at=5)], {"1": "alice"}
        )

        self.assertEqual(self.saved(), before)
        self.assertEqual(self.redis.members(self.CREATED_INDEX), {"m1"})

    def test_older_message_keeps_its_text_in_redis_until_it_is_exported(self):
        older = json.dumps({
            "sender": "alice",
            "thread_id": "t1",
            "text": [{"value": "hello", "createTime": "2026-12-01T10:00:00Z"}],
            "is_deleted": False,
            "attachment": [],
        })
        self.redis.strings[self.NAME] = older
        self.redis.zsets[self.CREATED_INDEX] = {"m1": 1.0}

        self.created()
        self.edited("bye", 5)

        self.assertEqual(self.redis.strings[self.NAME], older)
        self.assertEqual(self.texts(), ["hello", "bye"])


class TestTeamsEvents(IsolatedAsyncioTestCase):
    CREATED_INDEX = "microsoft:chat:created:alice"
    DELETED_INDEX = "microsoft:chat:deleted:alice"

    def setUp(self):
        self.redis, self.bucket, store = make_stores()
        self.graph = AsyncMock()
        self.graph.get_ldap_by_id.return_value = "alice"
        logger = MagicMock()
        self.util = MicrosoftChatMessageUtil(
            logger,
            self.redis,
            self.graph,
            DateTimeUtil(logger),
            RETRY,
            store,
            today=lambda: date(2026, 12, 10),
        )

    def message(self, text="hello", minute=0, deleted=False):
        moment = datetime(2026, 12, 1, 10, minute, tzinfo=timezone.utc)
        return SimpleNamespace(
            id="m1",
            message_type=MicrosoftChatMessageType.Message,
            created_date_time=datetime(2026, 12, 1, 10, tzinfo=timezone.utc),
            last_modified_date_time=moment,
            deleted_date_time=moment if deleted else None,
            body=SimpleNamespace(content="" if deleted else text),
            attachments=[],
            from_=SimpleNamespace(user=SimpleNamespace(id="u1")),
        )

    async def send(self, change_type, message):
        self.graph.get_message_by_id.return_value = message
        await self.util.sync_near_real_time_message_to_redis(
            change_type.value, "chats('c1')/messages('m1')"
        )

    def saved(self):
        return self.bucket.read("teams/c1/m1.json")

    def texts(self):
        return [text["value"] for text in self.saved()["text"]]

    async def test_created_edited_deleted_and_undone(self):
        types = MicrosoftChatMessagesChangeType
        await self.send(types.CREATED, self.message())
        await self.send(types.UPDATED, self.message("bye", 5))
        await self.send(types.DELETED, self.message(minute=6, deleted=True))

        self.assertEqual(self.redis.strings, {})
        self.assertEqual(self.texts(), ["hello", "bye"])
        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())
        self.assertEqual(self.redis.members(self.DELETED_INDEX), {"m1"})

        await self.send(types.UPDATED, self.message("bye", 5))

        self.assertEqual(self.texts(), ["hello", "bye"])
        self.assertFalse(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), {"m1"})

    async def test_deletion_while_redis_failed_for_the_created_event(self):
        types = MicrosoftChatMessagesChangeType
        self.redis.failures = 1
        with self.assertRaises(RuntimeError):
            await self.send(types.CREATED, self.message())
        await self.send(types.DELETED, self.message(minute=6, deleted=True))

        self.assertEqual(self.texts(), ["hello"])
        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())

    async def test_deletion_while_the_created_event_is_being_saved(self):
        types = MicrosoftChatMessagesChangeType
        # Saving runs on a worker thread, which has no event loop of its own.
        self.bucket.before_next_upload = lambda: asyncio.run(
            self.send(types.DELETED, self.message(minute=6, deleted=True))
        )

        await self.send(types.CREATED, self.message())

        self.assertEqual(self.texts(), ["hello"])
        self.assertTrue(self.saved()["is_deleted"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), set())

    async def test_backfill_of_an_edited_message_adds_nothing(self):
        types = MicrosoftChatMessagesChangeType
        await self.send(types.CREATED, self.message())
        await self.send(types.UPDATED, self.message("bye", 5))
        before = self.saved()

        self.util.sync_history_chat_messages_to_redis(
            [self.message("bye", 5)], {"u1": "alice"}, "c1"
        )

        self.assertEqual(self.saved(), before)

    async def test_edit_after_a_reaction_on_an_older_message(self):
        types = MicrosoftChatMessagesChangeType
        stamp = "2026-12-01T10:0{}:00.000000Z"
        self.redis.zsets[self.CREATED_INDEX] = {"m1": 1.0}
        self.redis.strings["microsoft:messages:m1"] = json.dumps({
            "sender": "alice",
            "text": [
                {"value": "hello", "create_time": stamp.format(0)},
                {"value": "hello", "create_time": stamp.format(1)},
            ],
            "reply_to": None,
            "attachment": [],
        })

        await self.send(types.UPDATED, self.message("bye", 5))
        await self.send(types.DELETED, self.message(minute=6, deleted=True))

        self.assertEqual(self.texts(), ["hello", "hello", "bye"])

    async def test_changes_to_a_message_sent_before_the_window_are_ignored(self):
        types = MicrosoftChatMessagesChangeType
        changes = [
            (types.UPDATED, self.message("bye", 5)),
            (types.DELETED, self.message(minute=6, deleted=True)),
        ]
        for change_type, message in changes:
            message.created_date_time = datetime(
                2026, 9, 20, 23, 59, tzinfo=timezone.utc
            )
            with self.subTest(change_type=change_type):
                await self.send(change_type, message)

                self.assertEqual(self.bucket.objects, {})
                self.assertEqual(self.redis.zsets, {})

    async def test_message_sent_as_the_window_opens_is_stored(self):
        message = self.message()
        message.created_date_time = datetime(2026, 9, 21, tzinfo=timezone.utc)

        await self.send(MicrosoftChatMessagesChangeType.CREATED, message)

        self.assertEqual(self.texts(), ["hello"])
        self.assertEqual(self.redis.members(self.CREATED_INDEX), {"m1"})


if __name__ == "__main__":
    main()
