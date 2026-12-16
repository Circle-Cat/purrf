import json
from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace
from backend.common.constants import (
    MicrosoftChatMessagesChangeType,
    MICROSOFT_CHAT_MESSAGES_INDEX_KEY,
    MicrosoftChatMessageAttachmentType,
    MicrosoftChatMessageType,
)
from backend.utils.microsoft_chat_message_util import MicrosoftChatMessageUtil


class TestMicrosoftChatMessageUtil(IsolatedAsyncioTestCase):
    TEST_USER_EMAIL = "foo@example.com"
    TEST_USER_LDAP = "foo"
    TEST_USER_ID = "23157831233"
    TEST_DATATIME = datetime(2023, 1, 1, 12, 0, 0, 123456, tzinfo=timezone.utc)
    TEST_FORMATED_DATETIME = "2023-01-01T12:00:00.123456Z"
    TEST_ATTACHMENT_REFERENCE_URI = "https://example.com/file.pdf"
    TEST_ATTACHMENT_MESSAGE_REFERENCE_ID = "msg123"
    TEST_MESSAGE_ID = "msg124"
    TEST_SCORE = 123.456
    TEST_MESSAGE_CONTENT = "old content"
    TEST_MESSAGE_CREATE_TIME = "2023-01-01T00:00:00Z"
    TEST_MESSAGE = SimpleNamespace(
        id=TEST_MESSAGE_ID,
        message_type=MicrosoftChatMessageType.Message,
        created_date_time=TEST_DATATIME,
        last_modified_date_time=TEST_DATATIME,
        deleted_date_time=None,
        body=SimpleNamespace(content_type="text", content="Hello world"),
        attachments=[
            SimpleNamespace(
                content_type=MicrosoftChatMessageAttachmentType.REFERENCE_LINK.value,
                content_url=TEST_ATTACHMENT_REFERENCE_URI,
            ),
            SimpleNamespace(
                id=TEST_ATTACHMENT_MESSAGE_REFERENCE_ID,
                content_type=MicrosoftChatMessageAttachmentType.MESSAGE_REFERENCE.value,
            ),
        ],
        from_=SimpleNamespace(user=SimpleNamespace(id=TEST_USER_ID)),
    )
    TEST_DELETED_MESSAGE = SimpleNamespace(
        id=TEST_MESSAGE_ID,
        message_type=MicrosoftChatMessageType.Message,
        created_date_time=TEST_DATATIME,
        last_modified_date_time=TEST_DATATIME,
        deleted_date_time=TEST_DATATIME,
        body=None,
        attachments=None,
        from_=SimpleNamespace(user=SimpleNamespace(id=TEST_USER_ID)),
    )
    TEST_SYSTEM_MESSAGE = SimpleNamespace(
        id=TEST_MESSAGE_ID, message_type=MicrosoftChatMessageType.SystemEventMessage
    )
    TEST_SAVED_MESSAGE_DICT = {
        "sender": TEST_USER_LDAP,
        "text": [
            {"value": TEST_MESSAGE_CONTENT, "create_time": TEST_MESSAGE_CREATE_TIME}
        ],
        "reply_to": None,
        "attachment": [],
    }
    TEST_CHAT_ID = "3109285043531"
    TEST_RESOURCE = f"chats('{TEST_CHAT_ID}')/messages('{TEST_MESSAGE_ID}')"
    TEST_INVALID_INPUT_CASES = [
        {"change_type": None, "resource": None},
        {"change_type": None, "resource": ""},
        {"change_type": "", "resource": None},
        {"change_type": "", "resource": ""},
        {"change_type": "", "resource": TEST_RESOURCE},
        {"change_type": "unsupported_type", "resource": TEST_RESOURCE},
    ]
    TEST_ALL_LDAPS = {TEST_USER_ID: TEST_USER_LDAP}

    def setUp(self):
        self.mock_logger = MagicMock()
        self.mock_redis_client = MagicMock()
        self.mock_microsoft_service = AsyncMock()
        self.mock_pipeline = MagicMock()
        self.mock_redis_client.pipeline.return_value = self.mock_pipeline
        self.mock_date_time_util = MagicMock()
        self.mock_date_time_util.format_datetime_to_iso_utc_z.return_value = (
            self.TEST_FORMATED_DATETIME
        )
        self.mock_retry_utils = MagicMock()
        # No details stored, unless a test says otherwise.
        self.mock_redis_client.get.return_value = None
        self.mock_store = MagicMock()
        self.mock_store.save.side_effect = lambda records: records
        self.microsoft_chat_message_util = MicrosoftChatMessageUtil(
            logger=self.mock_logger,
            redis_client=self.mock_redis_client,
            microsoft_service=self.mock_microsoft_service,
            date_time_util=self.mock_date_time_util,
            retry_utils=self.mock_retry_utils,
            chat_message_store=self.mock_store,
            today=self.TEST_DATATIME.date,
        )

    def make_attachment(self, content_type, content_url=None, id=None):
        attachment = MagicMock()
        attachment.content_type = content_type
        attachment.content_url = content_url
        attachment.id = id
        return attachment

    def test_synchronizer_init_invalid_logger(self):
        MicrosoftChatMessageUtil(
            logger=None,
            redis_client=MagicMock(),
            microsoft_service=MagicMock(),
            date_time_util=MagicMock(),
            retry_utils=MagicMock(),
            chat_message_store=MagicMock(),
        )

    def test_process_attachments(self):
        attachments = [
            self.make_attachment(
                MicrosoftChatMessageAttachmentType.REFERENCE_LINK.value,
                content_url=self.TEST_ATTACHMENT_REFERENCE_URI,
            ),
            self.make_attachment(
                MicrosoftChatMessageAttachmentType.MESSAGE_REFERENCE.value,
                id=self.TEST_ATTACHMENT_MESSAGE_REFERENCE_ID,
            ),
            self.make_attachment("unsupported_type", id="unsupported_attachment_id"),
        ]

        processed_urls, reply_to_id = (
            self.microsoft_chat_message_util._process_attachments(
                attachments, self.TEST_MESSAGE_ID
            )
        )

        self.assertEqual(processed_urls, [self.TEST_ATTACHMENT_REFERENCE_URI])
        self.assertEqual(reply_to_id, self.TEST_ATTACHMENT_MESSAGE_REFERENCE_ID)

    def test_handle_deleted_message_calls_pipeline_correctly(self):
        self.microsoft_chat_message_util._handle_deleted_message(
            self.TEST_MESSAGE_ID,
            self.TEST_USER_LDAP,
            self.TEST_SCORE,
            self.mock_pipeline,
        )

        created_index_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=self.TEST_USER_LDAP,
        )
        deleted_index_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.DELETED.value,
            sender_ldap=self.TEST_USER_LDAP,
        )
        self.mock_pipeline.zrem.assert_called_once_with(
            created_index_key, self.TEST_MESSAGE_ID
        )
        self.mock_pipeline.zadd.assert_called_once_with(
            deleted_index_key, {self.TEST_MESSAGE_ID: self.TEST_SCORE}
        )

    def test_handle_deleted_message_input_validation(self):
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_deleted_message(
                None, self.TEST_USER_LDAP, self.TEST_SCORE, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_deleted_message(
                self.TEST_MESSAGE_ID, None, self.TEST_SCORE, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_deleted_message(
                self.TEST_MESSAGE_ID, self.TEST_USER_LDAP, None, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_deleted_message(
                self.TEST_MESSAGE_ID, self.TEST_USER_LDAP, self.TEST_SCORE, None
            )

    def test_handle_created_messages_calls_pipeline_correctly(self):
        self.microsoft_chat_message_util._handle_created_messages(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )

        index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=self.TEST_USER_LDAP,
        )
        index_score = self.TEST_DATATIME.timestamp()
        self.mock_pipeline.zadd.assert_called_once_with(
            index_redis_key, {self.TEST_MESSAGE_ID: index_score}
        )
        self.mock_pipeline.set.assert_not_called()

    def test_handle_created_messages_input_validation(self):
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_created_messages(
                None, self.TEST_USER_LDAP, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_created_messages(
                self.TEST_MESSAGE, None, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_created_messages(
                self.TEST_MESSAGE, self.TEST_USER_LDAP, None
            )

    def test_handle_update_message_of_an_edit_changes_no_index(self):
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE

        self.microsoft_chat_message_util._handle_update_message(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )

        self.mock_pipeline.zadd.assert_not_called()
        self.mock_pipeline.zrem.assert_not_called()
        self.mock_pipeline.set.assert_not_called()

    def test_handle_update_message_undo_pipeline(self):
        self.mock_redis_client.zscore.side_effect = [None, self.TEST_SCORE]

        self.microsoft_chat_message_util._handle_update_message(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )

        deleted_index_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.DELETED.value,
            sender_ldap=self.TEST_USER_LDAP,
        )
        created_index_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=self.TEST_USER_LDAP,
        )
        self.mock_redis_client.zscore.assert_any_call(
            created_index_key, self.TEST_MESSAGE_ID
        )
        self.mock_redis_client.zscore.assert_any_call(
            deleted_index_key, self.TEST_MESSAGE_ID
        )
        self.mock_pipeline.zrem.assert_called_once_with(
            deleted_index_key, self.TEST_MESSAGE_ID
        )
        self.mock_pipeline.zadd.assert_called_once_with(
            created_index_key, {self.TEST_MESSAGE_ID: self.TEST_SCORE}
        )

    def test_handle_update_message_for_an_unknown_message_stores_it_as_created(self):
        """Its "created" event was lost (e.g. dead-lettered), and a retry
        could never find it. The message is re-fetched from Graph, so it can
        be stored whole."""
        self.mock_redis_client.zscore.side_effect = [None, None]

        self.microsoft_chat_message_util._handle_update_message(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )

        created_index_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=self.TEST_USER_LDAP,
        )
        self.mock_pipeline.zadd.assert_called_once_with(
            created_index_key,
            {self.TEST_MESSAGE_ID: self.TEST_DATATIME.timestamp()},
        )
        self.mock_logger.warning.assert_called_once()

    def test_handle_update_message_for_an_unknown_deleted_message_stores_nothing(self):
        self.mock_redis_client.zscore.side_effect = [None, None]

        self.microsoft_chat_message_util._handle_update_message(
            self.TEST_DELETED_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )

        self.mock_pipeline.zadd.assert_not_called()
        self.mock_pipeline.set.assert_not_called()
        self.mock_logger.warning.assert_called_once()

    def test_handle_update_message_input_validation(self):
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_update_message(
                None, self.TEST_USER_LDAP, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_update_message(
                self.TEST_MESSAGE, None, self.mock_pipeline
            )
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util._handle_update_message(
                self.TEST_MESSAGE, self.TEST_USER_LDAP, None
            )

    async def test_sync_near_real_time_message_to_redis_invalid_inputs(self):
        for case in self.TEST_INVALID_INPUT_CASES:
            with self.subTest(
                change_type=case["change_type"], resource=case["resource"]
            ):
                with self.assertRaises(ValueError):
                    await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
                        change_type=case["change_type"], resource=case["resource"]
                    )
        with self.assertRaises(ValueError):
            await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
                MicrosoftChatMessagesChangeType.CREATED.value, "invalid-resource-format"
            )

    @patch.object(
        MicrosoftChatMessageUtil, "_handle_created_messages", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_deleted_message", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_update_message", new_callable=MagicMock
    )
    async def test_sync_near_real_time_message_to_redis_created(
        self,
        mock_handle_update,
        mock_handle_deleted,
        mock_handle_created,
    ):
        self.mock_microsoft_service.get_message_by_id.return_value = self.TEST_MESSAGE
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.CREATED.value, self.TEST_RESOURCE
        )

        self.mock_microsoft_service.get_message_by_id.assert_called_once()
        self.mock_microsoft_service.get_ldap_by_id.assert_called_once()
        mock_handle_created.assert_called_once_with(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )
        mock_handle_update.assert_not_called()
        mock_handle_deleted.assert_not_called()

    @patch.object(
        MicrosoftChatMessageUtil, "_handle_created_messages", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_deleted_message", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_update_message", new_callable=MagicMock
    )
    async def test_sync_near_real_time_message_to_redis_updated(
        self,
        mock_handle_update,
        mock_handle_deleted,
        mock_handle_created,
    ):
        self.mock_microsoft_service.get_message_by_id.return_value = self.TEST_MESSAGE
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.UPDATED.value, self.TEST_RESOURCE
        )

        self.mock_microsoft_service.get_message_by_id.assert_called_once()
        self.mock_microsoft_service.get_ldap_by_id.assert_called_once()
        mock_handle_created.assert_not_called()
        mock_handle_update.assert_called_once_with(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )
        mock_handle_deleted.assert_not_called()

    @patch.object(
        MicrosoftChatMessageUtil, "_handle_created_messages", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_deleted_message", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_update_message", new_callable=MagicMock
    )
    async def test_sync_near_real_time_message_to_redis_deleted(
        self,
        mock_handle_update,
        mock_handle_deleted,
        mock_handle_created,
    ):
        self.mock_microsoft_service.get_message_by_id.return_value = self.TEST_MESSAGE
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.DELETED.value, self.TEST_RESOURCE
        )

        self.mock_microsoft_service.get_message_by_id.assert_called_once()
        self.mock_microsoft_service.get_ldap_by_id.assert_called_once()
        mock_handle_created.assert_not_called()
        mock_handle_update.assert_not_called()
        mock_handle_deleted.assert_called_once_with(
            self.TEST_MESSAGE_ID,
            self.TEST_USER_LDAP,
            self.TEST_SCORE,
            self.mock_pipeline,
        )
        self.mock_redis_client.zscore.assert_called_once()

    @patch.object(
        MicrosoftChatMessageUtil, "_handle_created_messages", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_deleted_message", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_update_message", new_callable=MagicMock
    )
    async def test_sync_near_real_time_message_to_redis_deleted_unknown_message_is_skipped(
        self,
        mock_handle_update,
        mock_handle_deleted,
        mock_handle_created,
    ):
        """Nothing stored means nothing to delete; raising would only make
        Pub/Sub retry a message that can never succeed."""
        self.mock_microsoft_service.get_message_by_id.return_value = self.TEST_MESSAGE
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP
        self.mock_redis_client.zscore.return_value = None

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.DELETED.value, self.TEST_RESOURCE
        )

        self.mock_microsoft_service.get_message_by_id.assert_called_once()
        self.mock_microsoft_service.get_ldap_by_id.assert_called_once()
        mock_handle_created.assert_not_called()
        mock_handle_update.assert_not_called()
        mock_handle_deleted.assert_not_called()
        self.mock_retry_utils.execute_pipeline.assert_not_called()
        self.mock_logger.warning.assert_called_once()

    @patch.object(
        MicrosoftChatMessageUtil, "_handle_created_messages", new_callable=MagicMock
    )
    @patch.object(
        MicrosoftChatMessageUtil, "_handle_update_message", new_callable=MagicMock
    )
    async def test_late_notification_for_a_deleted_message_leaves_it_deleted(
        self, mock_handle_update, mock_handle_created
    ):
        """bob edits a message, then deletes it; the deletion is handled first
        and the edit, or a redelivered created, arrives after it. Graph gives
        the message as deleted, so it stays out of the created index."""
        self.mock_microsoft_service.get_message_by_id.return_value = (
            self.TEST_DELETED_MESSAGE
        )
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP
        self.mock_redis_client.zscore.return_value = None

        for change_type in (
            MicrosoftChatMessagesChangeType.UPDATED,
            MicrosoftChatMessagesChangeType.CREATED,
        ):
            with self.subTest(change_type=change_type):
                await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
                    change_type.value, self.TEST_RESOURCE
                )

                mock_handle_update.assert_not_called()
                mock_handle_created.assert_not_called()
                self.mock_pipeline.zadd.assert_not_called()
                self.mock_retry_utils.execute_pipeline.assert_not_called()

    async def test_late_notification_moves_a_message_deleted_in_teams_to_deleted(self):
        """The deletion's own notification was lost; an update arriving for the
        message, now deleted in Teams, moves it out of the created index."""
        self.mock_microsoft_service.get_message_by_id.return_value = (
            self.TEST_DELETED_MESSAGE
        )
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.UPDATED.value, self.TEST_RESOURCE
        )

        self.mock_pipeline.zrem.assert_called_once_with(
            f"microsoft:chat:created:{self.TEST_USER_LDAP}", self.TEST_MESSAGE_ID
        )
        self.mock_pipeline.zadd.assert_called_once_with(
            f"microsoft:chat:deleted:{self.TEST_USER_LDAP}",
            {self.TEST_MESSAGE_ID: self.TEST_SCORE},
        )
        self.mock_retry_utils.execute_pipeline.assert_called_once_with(
            self.mock_pipeline
        )

    async def _sync(self, change_type, message):
        self.mock_microsoft_service.get_message_by_id.return_value = message
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP
        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            change_type.value, self.TEST_RESOURCE
        )

    def _saved_record(self):
        self.mock_store.save.assert_called_once()
        (records,), _ = self.mock_store.save.call_args
        self.assertEqual(len(records), 1)
        return records[0]

    async def test_created_message_text_is_saved_with_its_chat(self):
        await self._sync(MicrosoftChatMessagesChangeType.CREATED, self.TEST_MESSAGE)

        self.assertEqual(
            self._saved_record(),
            {
                "source": "teams",
                "chat_id": self.TEST_CHAT_ID,
                "message_id": self.TEST_MESSAGE_ID,
                "sender": self.TEST_USER_LDAP,
                "sent_at": self.TEST_FORMATED_DATETIME,
                "text": [
                    {
                        "value": "Hello world",
                        "create_time": self.TEST_FORMATED_DATETIME,
                    }
                ],
                "is_deleted": None,
                "thread_id": None,
                "reply_to": self.TEST_ATTACHMENT_MESSAGE_REFERENCE_ID,
                "attachment": [self.TEST_ATTACHMENT_REFERENCE_URI],
            },
        )

    async def test_edited_message_text_is_saved(self):
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE
        edited_at = datetime(2023, 1, 2, tzinfo=timezone.utc)
        self.mock_date_time_util.format_datetime_to_iso_utc_z.side_effect = (
            lambda moment: moment.isoformat()
        )
        message = SimpleNamespace(**{
            **vars(self.TEST_MESSAGE),
            "last_modified_date_time": edited_at,
        })

        await self._sync(MicrosoftChatMessagesChangeType.UPDATED, message)

        saved = self._saved_record()
        self.assertEqual(
            saved["text"],
            [{"value": "Hello world", "create_time": edited_at.isoformat()}],
        )
        self.assertEqual(saved["sent_at"], self.TEST_DATATIME.isoformat())
        self.mock_pipeline.set.assert_not_called()

    async def test_edit_of_an_older_message_saves_the_text_redis_holds_first(self):
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE
        self.mock_redis_client.get.return_value = json.dumps(
            self.TEST_SAVED_MESSAGE_DICT
        )

        await self._sync(MicrosoftChatMessagesChangeType.UPDATED, self.TEST_MESSAGE)

        self.assertEqual(
            [text["value"] for text in self._saved_record()["text"]],
            [self.TEST_MESSAGE_CONTENT, "Hello world"],
        )

    async def test_deleted_message_is_saved_as_deleted_without_new_text(self):
        """Whether or not Graph says when it was deleted."""
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE

        for message in (self.TEST_DELETED_MESSAGE, self.TEST_MESSAGE):
            with self.subTest(deleted_date_time=message.deleted_date_time):
                self.mock_store.reset_mock()

                await self._sync(MicrosoftChatMessagesChangeType.DELETED, message)

                saved = self._saved_record()
                self.assertTrue(saved["is_deleted"])
                self.assertEqual(saved["text"], [])

    async def test_deletion_of_an_older_message_saves_the_text_redis_holds(self):
        self.mock_redis_client.zscore.return_value = self.TEST_SCORE
        self.mock_redis_client.get.return_value = json.dumps(
            self.TEST_SAVED_MESSAGE_DICT
        )

        await self._sync(
            MicrosoftChatMessagesChangeType.DELETED, self.TEST_DELETED_MESSAGE
        )

        self.assertEqual(
            self._saved_record()["text"], self.TEST_SAVED_MESSAGE_DICT["text"]
        )

    async def test_undone_deletion_is_saved_as_not_deleted(self):
        self.mock_redis_client.zscore.side_effect = [None, self.TEST_SCORE]
        self.mock_redis_client.get.return_value = json.dumps(
            self.TEST_SAVED_MESSAGE_DICT
        )

        await self._sync(MicrosoftChatMessagesChangeType.UPDATED, self.TEST_MESSAGE)

        self.assertFalse(self._saved_record()["is_deleted"])

    async def test_text_that_cannot_be_saved_leaves_redis_untouched(self):
        self.mock_store.save.side_effect = RuntimeError("GCS is down")

        with self.assertRaises(RuntimeError):
            await self._sync(MicrosoftChatMessagesChangeType.CREATED, self.TEST_MESSAGE)

        self.mock_retry_utils.execute_pipeline.assert_not_called()

    def test_history_text_is_saved_with_its_chat(self):
        self.microsoft_chat_message_util.sync_history_chat_messages_to_redis(
            [self.TEST_DELETED_MESSAGE, self.TEST_MESSAGE],
            self.TEST_ALL_LDAPS,
            self.TEST_CHAT_ID,
        )

        record = self._saved_record()
        self.assertEqual(record["chat_id"], self.TEST_CHAT_ID)
        self.assertEqual(record["text"][0]["value"], "Hello world")

    async def test_sync_near_real_time_message_to_redis_system_message_skipped(self):
        self.mock_microsoft_service.get_message_by_id.return_value = (
            self.TEST_SYSTEM_MESSAGE
        )
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.CREATED.value, self.TEST_RESOURCE
        )

        self.mock_microsoft_service.get_ldap_by_id.assert_not_called()

    async def test_sync_near_real_time_message_to_redis_external_sender_skipped(self):
        self.mock_microsoft_service.get_message_by_id.return_value = self.TEST_MESSAGE
        self.mock_microsoft_service.get_ldap_by_id.return_value = None

        await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
            MicrosoftChatMessagesChangeType.CREATED.value, self.TEST_RESOURCE
        )

        self.mock_microsoft_service.get_ldap_by_id.assert_called_once()

    async def test_sync_near_real_time_message_to_redis_redis_pipeline_failure(self):
        self.mock_microsoft_service.get_message_by_id.return_value = self.TEST_MESSAGE
        self.mock_microsoft_service.get_ldap_by_id.return_value = self.TEST_USER_LDAP
        mock_execute_pipeline = MagicMock(
            side_effect=Exception("Simulated Redis pipeline error")
        )
        self.microsoft_chat_message_util.retry_utils.execute_pipeline = (
            mock_execute_pipeline
        )

        with self.assertRaises(RuntimeError):
            await self.microsoft_chat_message_util.sync_near_real_time_message_to_redis(
                MicrosoftChatMessagesChangeType.CREATED.value, self.TEST_RESOURCE
            )

        mock_execute_pipeline.assert_called_once_with(self.mock_pipeline)

    @patch.object(MicrosoftChatMessageUtil, "_handle_created_messages")
    def test_sync_history_chat_messages_to_redis(self, mock_handle_created):
        messages = [
            self.TEST_SYSTEM_MESSAGE,  # Skipped: System message
            self.TEST_DELETED_MESSAGE,  # Skipped: Deleted message
            self.TEST_MESSAGE,  # Processed
        ]

        processed, skipped = (
            self.microsoft_chat_message_util.sync_history_chat_messages_to_redis(
                messages, self.TEST_ALL_LDAPS, self.TEST_CHAT_ID
            )
        )

        self.assertEqual(processed, 1)
        self.assertEqual(skipped, 2)
        mock_handle_created.assert_called_once_with(
            self.TEST_MESSAGE, self.TEST_USER_LDAP, self.mock_pipeline
        )
        self.microsoft_chat_message_util.retry_utils.execute_pipeline.assert_called_once_with(
            self.mock_pipeline
        )

    def test_sync_history_chat_messages_to_redis_empty_messages_raises(self):
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util.sync_history_chat_messages_to_redis(
                [], self.TEST_ALL_LDAPS, self.TEST_CHAT_ID
            )

    def test_sync_history_chat_messages_to_redis_empty_ldap_raises(self):
        with self.assertRaises(ValueError):
            self.microsoft_chat_message_util.sync_history_chat_messages_to_redis(
                [self.TEST_MESSAGE], {}, self.TEST_CHAT_ID
            )

    def test_sync_history_chat_messages_to_redis_pipeline_failure(self):
        mock_execute_pipeline = MagicMock(
            side_effect=Exception("History sync Redis error")
        )
        self.microsoft_chat_message_util.retry_utils.execute_pipeline = (
            mock_execute_pipeline
        )

        with self.assertRaises(Exception):
            self.microsoft_chat_message_util.sync_history_chat_messages_to_redis(
                [self.TEST_MESSAGE], self.TEST_ALL_LDAPS, self.TEST_CHAT_ID
            )

        mock_execute_pipeline.assert_called_once_with(self.mock_pipeline)


if __name__ == "__main__":
    main()
